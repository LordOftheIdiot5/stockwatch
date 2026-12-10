"""Offline checkpoint protocol simulation; no network or production authority."""
import hashlib
import hmac
import json
import re
from datetime import datetime
from threading import RLock


def canonical(x):
    return json.dumps(x, sort_keys=True, separators=(',', ':'), allow_nan=False).encode()


def digest(x):
    return hashlib.sha256(canonical(x)).hexdigest()


def require(ok, reason):
    if not ok:
        raise ValueError(reason)


def token(x):
    return isinstance(x, str) and re.fullmatch(r'[A-Za-z0-9][A-Za-z0-9._-]{0,119}', x) is not None


def hexhash(x):
    return isinstance(x, str) and re.fullmatch(r'[0-9a-f]{64}', x) is not None


def snapshot(rows):
    """Same six-column row ordering as the v1 chain auditor; metadata only."""
    require(isinstance(rows, list), 'rows')
    events, receipts, heads = {}, set(), {}
    for row in rows:
        require(isinstance(row, list) and len(row) == 6, 'row shape')
        event, source, receipt, revision, previous, observed = row
        require(token(event) and token(source) and hexhash(receipt) and hexhash(revision), 'identity')
        require(previous is None or hexhash(previous), 'predecessor')
        require(isinstance(observed, str) and re.fullmatch(r'\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}Z', observed), 'timestamp')
        datetime.strptime(observed, '%Y-%m-%dT%H:%M:%SZ')
        require(event not in events and receipt not in receipts, 'duplicate')
        events[event] = row[:]
        receipts.add(receipt)
    ordered = sorted(events.values(), key=lambda r:(r[1], r[5], r[0]))
    for event, source, receipt, revision, previous, observed in ordered:
        head = heads.get(source)
        require(previous == (head[0] if head else None), 'broken chain')
        require(not head or head[1] < observed, 'nonmonotonic order')
        heads[source] = (revision, observed)
    return {'schemaVersion':1,'eventCount':len(ordered),'indexSha256':digest(ordered)}, events, heads


class Authority:
    """In-memory stand-in for independent authenticated CAS storage.
    Trusted caller must separately audit actual receipts and document bytes.
    No durability, key isolation, or remote authority is implied by this class.
    """
    def __init__(self, archive_id, key):
        require(token(archive_id) and isinstance(key, bytes) and len(key) >= 32, 'authority identity')
        self.archive_id, self._key, self._lock = archive_id, key, RLock()
        self._head = self._sign(0, None, snapshot([])[0])

    def _sign(self, seq, prior, pin):
        payload = {'archiveId':self.archive_id,'sequence':seq,'previousCheckpoint':prior,'pin':pin}
        return {'payload':payload,'mac':hmac.new(self._key,canonical(payload),hashlib.sha256).hexdigest()}

    def verify(self, envelope):
        require(isinstance(envelope, dict) and set(envelope)=={'payload','mac'}, 'envelope')
        p = envelope['payload']
        require(isinstance(p,dict) and set(p)=={'archiveId','sequence','previousCheckpoint','pin'}, 'payload')
        require(p['archiveId']==self.archive_id and type(p['sequence']) is int and p['sequence']>=0, 'archive or sequence')
        require((p['sequence']==0 and p['previousCheckpoint'] is None) or (p['sequence']>0 and hexhash(p['previousCheckpoint'])), 'checkpoint predecessor')
        pin = p['pin']
        require(isinstance(pin,dict) and set(pin)=={'schemaVersion','eventCount','indexSha256'} and type(pin['schemaVersion']) is int and pin['schemaVersion']==1 and type(pin['eventCount']) is int and pin['eventCount']>=0 and hexhash(pin['indexSha256']), 'pin')
        require(hexhash(envelope['mac']) and hmac.compare_digest(envelope['mac'], hmac.new(self._key,canonical(p),hashlib.sha256).hexdigest()), 'authentication')
        return p

    def current(self):
        with self._lock:
            return json.loads(canonical(self._head))

    def check(self, rows):
        with self._lock:
            require(snapshot(rows)[0] == self.verify(self._head)['pin'], 'local checkpoint mismatch')
            return self.current()

    def advance(self, expected, before, after):
        """Compare-and-swap; an exact retry after a lost response is idempotent."""
        with self._lock:
            p = self.verify(expected)
            old, old_events, old_heads = snapshot(before)
            new, new_events, _ = snapshot(after)
            require(old == p['pin'], 'before mismatch')
            require(len(new_events)>len(old_events) and all(new_events.get(k)==v for k,v in old_events.items()), 'not append-only')
            require(all(v[5]>old_heads[v[1]][1] for k,v in new_events.items() if k not in old_events and v[1] in old_heads), 'historical insertion')
            proposed = self._sign(p['sequence']+1,digest(expected),new)
            if proposed == self._head:
                return self.current()
            require(expected == self._head, 'stale CAS')
            self._head = proposed
            return self.current()
