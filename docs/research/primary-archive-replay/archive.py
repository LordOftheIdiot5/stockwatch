"""Offline N04 primary-document admission prototype. No cloud SDK or network."""
import hashlib, json, re, sqlite3, os, tempfile
from pathlib import Path
from datetime import datetime, timezone
from urllib.parse import urlsplit


def sha(raw): return hashlib.sha256(raw).hexdigest()
def canonical(obj): return json.dumps(obj, sort_keys=True, separators=(',', ':'), ensure_ascii=False, allow_nan=False).encode()
def require(ok, message):
    if not ok: raise ValueError(message)
def stamp(s):
    require(isinstance(s, str) and re.fullmatch(r'\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}Z', s), 'UTC timestamp')
    return datetime.strptime(s, '%Y-%m-%dT%H:%M:%SZ').replace(tzinfo=timezone.utc)
def token(s): return isinstance(s, str) and bool(re.fullmatch(r'[A-Za-z0-9][A-Za-z0-9._-]{0,119}', s))
def digest(s): return isinstance(s, str) and bool(re.fullmatch(r'[a-f0-9]{64}', s))
def url(s):
    u = urlsplit(s)
    return u.scheme == 'https' and bool(u.hostname) and not u.username and not u.password and not u.fragment and u.port in (None, 443)

ACTIONS = ('collect', 'retain_private', 'derive_research', 'redistribute_commercial')
class Policies:
    """Caller must authenticate the operator registry and trusted clock independently."""
    def __init__(self, entries):
        self._entries = json.loads(canonical(entries))
    def admit(self, source, chain, media, size, now, *actions):
        p = self._entries.get(source)
        require(isinstance(p, dict) and token(source) and token(p.get('provider')) and token(p.get('policy_id')) and token(p.get('revision')), 'unreviewed source')
        require(isinstance(p.get('rights_basis'), str) and bool(p['rights_basis'].strip()), 'missing rights basis')
        require(stamp(p['valid_from']) <= stamp(now) < stamp(p['review_until']), 'policy not current')
        require(p.get('retention') == 'indefinite_reviewed', 'retention requires separate review')
        require(all(type(p.get(a)) is bool for a in ACTIONS) and all(a in ACTIONS and p[a] for a in actions), 'rights denied')
        require(isinstance(chain, list) and 1 <= len(chain) <= 6 and all(isinstance(u,str) and url(u) and u in p['urls'] for u in chain), 'URL or redirect denied')
        require(media in p['media'] and type(size) is int and 0 < size <= p['max_bytes'], 'media or size denied')
        return p

class LocalObjects:
    """Conditional-create + byte readback; no delete API. Local trusted directory only."""
    def __init__(self, root): self.root = Path(root).resolve(); self.root.mkdir(parents=True, exist_ok=True)
    def path(self, key):
        require(all(token(p) for p in key.split('/')), 'unsafe key')
        return self.root / key
    def get(self, key): return self.path(key).read_bytes()
    def put(self, key, raw):
        p = self.path(key); p.parent.mkdir(parents=True, exist_ok=True)
        fd, temp = tempfile.mkstemp(dir=p.parent)
        try:
            with os.fdopen(fd, 'wb') as out: out.write(raw); out.flush(); os.fsync(out.fileno())
            try: os.link(temp, p)
            except FileExistsError: pass
            if self.get(key) != raw: raise ValueError('object readback conflict or corruption')
            dfd = os.open(p.parent, os.O_RDONLY)
            try: os.fsync(dfd)
            finally: os.close(dfd)
        finally: os.unlink(temp)

class Archive:
    """Separate receipt/object and atomic SQLite index. Not an R2/D1 implementation."""
    def __init__(self, objects, db, policies, *, initialize=False):
        self.objects, self.db, self.policies = objects, Path(db), policies
        if initialize:
            require(not self.db.exists(), 'index exists')
            with sqlite3.connect(self.db) as c:
                c.executescript('''CREATE TABLE events (event TEXT PRIMARY KEY, source TEXT NOT NULL, receipt TEXT NOT NULL UNIQUE, revision TEXT NOT NULL, previous TEXT, observed TEXT NOT NULL); CREATE INDEX source_order ON events(source, observed);''')
                c.commit()
        require(self.db.is_file(), 'missing index; recovery required')
    def connect(self):
        c = sqlite3.connect(self.db.resolve().as_uri()+'?mode=rw', uri=True, isolation_level=None, timeout=10)
        c.execute('PRAGMA synchronous=FULL'); return c
    def preflight(self, source, chain, media, size, now):
        self.policies.admit(source, chain, media, size, now, 'collect', 'retain_private')
    def admit(self, *, event, source, chain, media, raw, retrieved, now, fail_at=None):
        require(token(event) and isinstance(raw, bytes) and stamp(retrieved) <= stamp(now), 'retrieval metadata')
        p = self.policies.admit(source, chain, media, len(raw), now, 'collect', 'retain_private')
        require(stamp(p['valid_from']) <= stamp(retrieved) < stamp(p['review_until']), 'retrieval outside policy')
        base = 'research-primary/v1/'+p['provider']; content = sha(raw); key = base+'/objects/'+content
        rev = sha(canonical([source, content])); logical = {'event':event,'sourceId':source,'urlChain':chain,'mediaType':media,'retrievedAtUTC':retrieved,'byteLength':len(raw),'sha256':content,'objectKey':key,'policyId':p['policy_id'],'policyRevision':p['revision'],'policySha256':sha(canonical(p)),'accessScope':'private','revision':rev}
        c = self.connect()
        try:
            c.execute('BEGIN IMMEDIATE')
            old = c.execute('SELECT event,source,receipt,revision,previous,observed FROM events WHERE event=?',(event,)).fetchone()
            if old:
                prior = self._indexed_receipt(old, p['provider']); require(all(prior.get(k)==v for k,v in logical.items()), 'conflicting replay')
                self._verify(prior); c.commit(); return old[2]
            latest = c.execute('SELECT event,source,receipt,revision,previous,observed FROM events WHERE source=? ORDER BY observed DESC LIMIT 1',(source,)).fetchone()
            if latest:
                self._verify(self._indexed_receipt(latest, p['provider']))
            require(not latest or latest[5] < retrieved, 'out-of-order or simultaneous retrieval')
            receipt = {**logical,'previousRevision':latest[3] if latest else None}
            receipt_raw = canonical(receipt); rid = sha(receipt_raw)
            self.objects.put(key,raw)
            if fail_at=='object': raise RuntimeError('simulated interrupt after object')
            self.objects.put(base+'/receipts/'+rid+'.json',receipt_raw)
            if fail_at=='receipt': raise RuntimeError('simulated interrupt after receipt')
            self._verify(receipt)
            c.execute('INSERT INTO events VALUES (?,?,?,?,?,?)',(event,source,rid,rev,receipt['previousRevision'],retrieved))
            if fail_at=='index': raise RuntimeError('simulated interrupt before commit')
            c.commit()
            if fail_at=='response': raise RuntimeError('simulated lost response')
            return rid
        finally: c.close()
    def _indexed_receipt(self, row, provider):
        event, source, rid, revision, previous, observed = row
        receipt = self._receipt(rid, provider)
        require((receipt['event'],receipt['sourceId'],receipt['revision'],receipt['previousRevision'],receipt['retrievedAtUTC'])==(event,source,revision,previous,observed), 'index receipt mismatch')
        return receipt
    def _receipt(self, rid, provider):
        require(digest(rid) and token(provider), 'receipt key')
        raw = self.objects.get('research-primary/v1/'+provider+'/receipts/'+rid+'.json')
        require(sha(raw)==rid, 'receipt checksum'); return json.loads(raw)
    def _verify(self, r):
        raw = self.objects.get(r['objectKey']); require(len(raw)==r['byteLength'] and sha(raw)==r['sha256'], 'document checksum'); return raw
    def read(self, event, source, now, *, action='retain_private'):
        require(action in ('retain_private','derive_research','redistribute_commercial'), 'unsupported action')
        p = self.policies._entries.get(source); require(isinstance(p,dict), 'source denied')
        c = self.connect()
        try: row = c.execute('SELECT receipt,revision,previous,observed FROM events WHERE event=? AND source=?',(event,source)).fetchone()
        finally: c.close()
        require(row is not None, 'event not indexed')
        r = self._receipt(row[0],p['provider']); require((r['event'],r['sourceId'],r['revision'],r['previousRevision'],r['retrievedAtUTC'])==(event,source,*row[1:]), 'index receipt mismatch')
        self.policies.admit(source,r['urlChain'],r['mediaType'],r['byteLength'],now,'retain_private',action)
        # Raw redistribution needs independent commercial grant; derived research grant alone is not sufficient.
        return self._verify(r)
