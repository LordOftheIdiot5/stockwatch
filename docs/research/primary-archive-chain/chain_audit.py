"""Offline read-only audit of the primary archive v1 SQLite index.
Expected checkpoint must come from a separately authenticated authority.
No storage writes, cloud calls or checkpoint provisioning.
"""
import hashlib
import json
import re
import sqlite3
from contextlib import closing
from datetime import datetime
from pathlib import Path


def sha(raw):
    return hashlib.sha256(raw).hexdigest()


def canonical(value):
    return json.dumps(value, sort_keys=True, separators=(',', ':'), ensure_ascii=False, allow_nan=False).encode()


def require(ok, reason):
    if not ok:
        raise ValueError(reason)


def token(value):
    return isinstance(value, str) and re.fullmatch(r'[A-Za-z0-9][A-Za-z0-9._-]{0,119}', value) is not None


def digest(value):
    return isinstance(value, str) and re.fullmatch(r'[0-9a-f]{64}', value) is not None


def stamp(value):
    require(isinstance(value, str) and re.fullmatch(r'\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}Z', value), 'timestamp shape')
    return datetime.strptime(value, '%Y-%m-%dT%H:%M:%SZ')


def audit(db, root, providers, *, expected=None):
    """Verify all indexed receipts and document bytes; compare optional external pin.

    providers is a trusted source-ID to provider-ID mapping. A matching expected
    checkpoint is not proof of independent authority: the caller must establish that.
    This is a point-in-time offline audit, not an admission transaction or lock.
    """
    require(isinstance(providers, dict) and all(token(k) and token(v) for k, v in providers.items()), 'provider map')
    root = Path(root).resolve(strict=True)
    db = Path(db).resolve(strict=True)
    with closing(sqlite3.connect(db.as_uri() + '?mode=ro', uri=True)) as con:
        con.execute('BEGIN')
        rows = con.execute('SELECT event,source,receipt,revision,previous,observed FROM events ORDER BY source,observed,event').fetchall()
    heads, events, receipts, checked_objects = {}, set(), set(), set()
    for event, source, rid, revision, previous, observed in rows:
        require(token(event) and source in providers and digest(rid) and digest(revision), 'index identity')
        require(event not in events and rid not in receipts, 'duplicate identity')
        events.add(event); receipts.add(rid)
        base = 'research-primary/v1/' + providers[source]
        raw = (root / base / 'receipts' / (rid + '.json')).read_bytes()
        require(sha(raw) == rid, 'receipt digest')
        rec = json.loads(raw)
        require(isinstance(rec, dict) and canonical(rec) == raw, 'receipt encoding')
        require(tuple(rec.get(k) for k in ('event','sourceId','revision','previousRevision','retrievedAtUTC')) == (event,source,revision,previous,observed), 'index receipt mismatch')
        require('previousRevision' in rec and rec.get('accessScope') == 'private', 'receipt scope')
        when = stamp(observed)
        old = heads.get(source)
        require(previous == (old[0] if old else None), 'broken predecessor')
        require(not old or old[1] < when, 'nonmonotonic order')
        content = rec.get('sha256')
        require(digest(content) and revision == sha(canonical([source,content])), 'revision digest')
        key = base + '/objects/' + content
        require(rec.get('objectKey') == key and type(rec.get('byteLength')) is int and rec['byteLength'] > 0, 'object identity')
        if key not in checked_objects:
            doc = (root / key).read_bytes()
            require(len(doc) == rec['byteLength'] and sha(doc) == content, 'document digest')
            checked_objects.add(key)
        else:
            require((root / key).stat().st_size == rec['byteLength'], 'document length')
        heads[source] = (revision,when)
    checkpoint = {'schemaVersion':1,'eventCount':len(rows),'indexSha256':sha(canonical(rows))}
    if expected is not None:
        require(isinstance(expected, dict) and set(expected)==set(checkpoint) and type(expected['schemaVersion']) is int and type(expected['eventCount']) is int and expected == checkpoint, 'checkpoint mismatch')
    return {'checkpoint':checkpoint,'sources':len(heads),'uniqueObjects':len(checked_objects),'expectedCheckpointMatched':expected is not None,'independentAuthorityVerified':False,'productionAuthorized':False}
