"""Offline fixture archive. Separate SQLite authority models, but does not prove, administrative independence."""
import hashlib, json, os, sqlite3, tempfile
from pathlib import Path
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
from cryptography.exceptions import InvalidSignature

def canonical(v): return json.dumps(v,sort_keys=True,separators=(',',':'),allow_nan=False).encode()
def digest(b): return hashlib.sha256(b).hexdigest()
ZERO='0'*64

def check_signed(record, public):
    try:
        body=record['body']; public.verify(bytes.fromhex(record['signature']),canonical(body))
        if record['digest']!=digest(canonical(body)): raise ValueError('digest')
        return body
    except (InvalidSignature,KeyError,TypeError,ValueError) as e: raise ValueError('invalid checkpoint') from e

class Authority:
    """Synthetic signer; in deployment this service/key and DB must be independent of archive operators."""
    def __init__(self,path,key,namespace):
        self.key=key; self.namespace=namespace; self.db=sqlite3.connect(path,isolation_level=None)
        self.db.execute('CREATE TABLE IF NOT EXISTS events(seq INTEGER PRIMARY KEY, op TEXT UNIQUE, source TEXT, record TEXT NOT NULL)')
        self.db.execute('CREATE INDEX IF NOT EXISTS source_seq ON events(source,seq DESC)')
    def head(self):
        r=self.db.execute('SELECT record FROM events ORDER BY seq DESC LIMIT 1').fetchone()
        return json.loads(r[0]) if r else None
    def get(self,op):
        r=self.db.execute('SELECT record FROM events WHERE op=?',(op,)).fetchone()
        return json.loads(r[0]) if r else None
    def source_head(self,source):
        r=self.db.execute('SELECT record FROM events WHERE source=? ORDER BY seq DESC LIMIT 1',(source,)).fetchone()
        return json.loads(r[0]) if r else None
    def append(self,body):
        self.db.execute('BEGIN IMMEDIATE')
        try:
            old=self.get(body['op']); tip=self.head(); last=self.source_head(body['source'])
            if old:
                if old['body']!=body: raise ValueError('conflicting replay')
                self.db.commit(); return old
            if body['namespace']!=self.namespace or body['seq']!=(tip['body']['seq']+1 if tip else 1) or body['prev']!=(tip['digest'] if tip else ZERO): raise ValueError('CAS failed')
            if body['priorRevision']!=(last['body']['revision'] if last else ZERO): raise ValueError('source CAS failed')
            raw=canonical(body); rec={'body':body,'digest':digest(raw),'signature':self.key.sign(raw).hex()}
            self.db.execute('INSERT INTO events VALUES(?,?,?,?)',(body['seq'],body['op'],body['source'],canonical(rec).decode()))
            self.db.commit(); return rec
        except BaseException:
            self.db.rollback(); raise

class Pilot:
    def __init__(self,root,authority,public,namespace,policies):
        self.root=Path(root); self.root.mkdir(exist_ok=True); self.objects=self.root/'objects'; self.objects.mkdir(exist_ok=True)
        self.authority=authority; self.public=public; self.namespace=namespace; self.policies=policies
        self.db=sqlite3.connect(self.root/'index.sqlite',isolation_level=None)
        self.db.execute('CREATE TABLE IF NOT EXISTS entries(seq INTEGER PRIMARY KEY, op TEXT UNIQUE, body TEXT NOT NULL, record TEXT)')
    def policy(self,source,policy):
        p=self.policies.get(source)
        if not p or p['revision']!=policy or p.get('collection') is not True or p.get('privateRetention') is not True: raise ValueError('rights held')
        return p
    def bytes_for(self,b):
        raw=(self.objects/b['sha256']).read_bytes()
        if len(raw)!=b['length'] or digest(raw)!=b['sha256']: raise ValueError('object verification failed')
        return raw
    def signed(self,rec):
        b=check_signed(rec,self.public)
        if b['namespace']!=self.namespace: raise ValueError('wrong namespace')
        return b
    def sync(self):
        tip=self.authority.head(); local=self.db.execute('SELECT seq,body,record FROM entries ORDER BY seq DESC LIMIT 1').fetchone()
        if local and local[2] is None:
            b=json.loads(local[1]); self.policy(b['source'],b['policy']); self.bytes_for(b)
            rec=self.authority.get(b['op'])
            if rec is None: rec=self.authority.append(b)
            if self.signed(rec)!=b: raise ValueError('pending conflict')
            self.db.execute('UPDATE entries SET record=? WHERE seq=? AND record IS NULL',(canonical(rec).decode(),local[0])); tip=self.authority.head()
            local=self.db.execute('SELECT seq,body,record FROM entries ORDER BY seq DESC LIMIT 1').fetchone()
        if tip is None and local is None: return 0,ZERO
        if tip is None or local is None: raise ValueError('anchor/index mismatch')
        b=self.signed(tip); localrec=json.loads(local[2])
        if self.signed(localrec)!=b or localrec!=tip or json.loads(local[1])!=b or local[0]!=b['seq']: raise ValueError('rollback or divergence')
        return b['seq'],tip['digest']
    def put(self,raw):
        sha=digest(raw); target=self.objects/sha
        with tempfile.NamedTemporaryFile(dir=self.objects,delete=False) as f:
            f.write(raw); f.flush(); os.fsync(f.fileno()); tmp=f.name
        try:
            try: os.link(tmp,target)
            except FileExistsError: pass
            if target.read_bytes()!=raw: raise ValueError('object collision/corruption')
            fd=os.open(self.objects,os.O_DIRECTORY)
            try: os.fsync(fd)
            finally: os.close(fd)
        finally: os.unlink(tmp)
        return sha
    def admit(self,source,op,raw,policy,crash=None):
        # One cooperating index writer; no remote resources or real usage grants.
        self.policy(source,policy)
        if type(raw) is not bytes or not 0<len(raw)<=1048576 or not source or not op: raise ValueError('fixture input')
        self.db.execute('BEGIN IMMEDIATE')
        try:
            seq,prev=self.sync(); old=self.authority.get(op)
            if old:
                b=self.signed(old)
                if (b['source'],b['sha256'],b['policy'])!=(source,digest(raw),policy): raise ValueError('conflicting replay')
                self.bytes_for(b); self.db.commit(); return old
            sha=self.put(raw)
            last=self.authority.source_head(source); prior=self.signed(last)['revision'] if last else ZERO
            rev=prior if last and last['body']['sha256']==sha else digest(canonical([source,prior,sha]))
            b=dict(namespace=self.namespace,seq=seq+1,prev=prev,source=source,op=op,sha256=sha,length=len(raw),policy=policy,priorRevision=prior,revision=rev)
            self.db.execute('INSERT INTO entries VALUES(?,?,?,NULL)',(seq+1,op,canonical(b).decode())); self.db.commit()
        except BaseException:
            self.db.rollback(); raise
        if crash=='pending': raise RuntimeError('fixture interruption after pending commit')
        rec=self.authority.append(b)
        if crash=='anchor': raise RuntimeError('fixture interruption after anchor commit')
        self.sync(); return rec
    def retrieve(self,op):
        self.sync(); row=self.db.execute('SELECT body,record FROM entries WHERE op=?',(op,)).fetchone()
        if not row or not row[1]: raise ValueError('missing index row')
        rec=json.loads(row[1]); b=self.signed(rec)
        if rec!=self.authority.get(op) or json.loads(row[0])!=b: raise ValueError('receipt mismatch')
        self.policy(b['source'],b['policy']); return self.bytes_for(b)
    def scrub(self):
        seq,tip=self.sync(); prev=ZERO; count=0
        for n,op,body,record in self.db.execute('SELECT * FROM entries ORDER BY seq'):
            rec=json.loads(record); b=self.signed(rec)
            if n!=count+1 or b['seq']!=n or b['prev']!=prev or json.loads(body)!=b or rec!=self.authority.get(op): raise ValueError('history mismatch')
            self.bytes_for(b); prev=rec['digest']; count+=1
        if count!=seq or prev!=tip: raise ValueError('missing history')
        return count
