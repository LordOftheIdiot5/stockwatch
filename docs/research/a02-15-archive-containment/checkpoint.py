"""Offline checkpoint guard for A02-14 archive. No cloud access or authorization."""
import hashlib, json, re, sqlite3, threading
from contextlib import contextmanager
from pathlib import Path
import fcntl

def canonical(x):
    return json.dumps(x, sort_keys=True, separators=(',', ':'), ensure_ascii=False, allow_nan=False).encode()
def digest(x): return hashlib.sha256(x).hexdigest()
def need(ok, message):
    if not ok: raise ValueError(message)
def hex64(x): return isinstance(x,str) and re.fullmatch('[a-f0-9]{64}',x) is not None

def checked_snapshot(archive, *, include_rows=False):
    """Read the entire index and verify every indexed receipt, object and lineage."""
    c=archive.connect()
    try:
        c.execute('BEGIN')
        need([x[1] for x in c.execute('PRAGMA table_info(events)')]==['event','source','receipt','revision','previous','observed'],'index schema')
        rows=c.execute('SELECT event,source,receipt,revision,previous,observed FROM events ORDER BY source,observed,event').fetchall()
        need(c.execute('PRAGMA quick_check').fetchall()==[('ok',)],'index integrity')
    finally: c.close()
    last={}; seen=set()
    for event,source,rid,rev,prev,observed in rows:
        need(event not in seen and hex64(rid) and hex64(rev),'index identity');seen.add(event)
        policy=archive.policies._entries.get(source)
        need(isinstance(policy,dict),'source registry missing')
        provider=policy['provider']; r=archive._receipt(rid,provider)
        need(digest(canonical(r))==rid,'noncanonical receipt')
        need((r['event'],r['sourceId'],r['revision'],r['previousRevision'],r['retrievedAtUTC'])==(event,source,rev,prev,observed),'index receipt mismatch')
        need(hex64(r['sha256']) and hex64(r['policySha256']) and r['accessScope']=='private','receipt integrity')
        need(r['objectKey']=='research-primary/v1/'+provider+'/objects/'+r['sha256'],'object identity')
        need(rev==digest(canonical([source,r['sha256']])),'revision identity')
        prior=last.get(source)
        need(prev==(prior[0] if prior else None) and (not prior or prior[1]<observed),'revision lineage')
        archive._verify(r);last[source]=(rev,observed)
    state=(digest(canonical(rows)),len(rows))
    return (state,rows) if include_rows else state

class MemoryAnchor:
    """Simulated trusted external CAS; lifetime separate from local DB restore only."""
    def __init__(self, epoch):
        need(isinstance(epoch,str) and bool(epoch),'epoch');self.epoch=epoch;self._value=None;self._lock=threading.Lock()
    def read(self):
        with self._lock: return self._value
    def initialize_empty(self, state):
        with self._lock:
            need(self._value is None and state==(digest(canonical([])),0),'bootstrap requires empty index and unused anchor')
            self._value=(self.epoch,0,state[0],state[1]);return self._value
    def advance(self, expected, state):
        with self._lock:
            need(expected is not None and self._value==expected,'anchor CAS conflict')
            need(hex64(state[0]) and state[1]==expected[3]+1,'not one append')
            self._value=(self.epoch,expected[1]+1,state[0],state[1]);return self._value

class Guard:
    """All cooperating archive clients must use the same guard and trusted lock path."""
    def __init__(self, archive, anchor): self.archive=archive;self.anchor=anchor;self.lock=Path(str(archive.db)+'.guard.lock')
    @contextmanager
    def locked(self):
        with self.lock.open('a+b') as f:
            fcntl.flock(f,fcntl.LOCK_EX)
            try: yield
            finally: fcntl.flock(f,fcntl.LOCK_UN)
    def bootstrap_empty(self):
        with self.locked(): return self.anchor.initialize_empty(checked_snapshot(self.archive))
    def checked(self):
        state=checked_snapshot(self.archive);head=self.anchor.read()
        need(head is not None and (head[2],head[3])==state,'checkpoint mismatch: quarantine')
        return head,state
    def admit(self, *, interrupt=None, **kwargs):
        with self.locked():
            head,before=self.checked();old,old_rows=checked_snapshot(self.archive,include_rows=True)
            need(old==before,'index changed before admission')
            rid=self.archive.admit(**kwargs);after,new_rows=checked_snapshot(self.archive,include_rows=True)
            if after==before:
                need(self.anchor.read()==head,'anchor changed');return rid
            by_event={r[0]:r for r in new_rows}
            need(len(new_rows)==len(old_rows)+1 and all(by_event.get(r[0])==r for r in old_rows),'non-append mutation: quarantine')
            if interrupt=='before_anchor': raise RuntimeError('local ahead: quarantine')
            new=self.anchor.advance(head,after)
            need(self.anchor.read()==new and checked_snapshot(self.archive)==after,'checkpoint readback')
            if interrupt=='after_anchor': raise RuntimeError('lost response after anchor')
            return rid
    def read(self,*args,**kwargs):
        with self.locked():
            head,state=self.checked();raw=self.archive.read(*args,**kwargs)
            need(self.anchor.read()==head and checked_snapshot(self.archive)==state,'checkpoint changed');return raw
    def verify_restore(self):
        """Only validates an externally restored exact snapshot. Never rewinds anchor."""
        with self.locked(): return self.checked()[0]
