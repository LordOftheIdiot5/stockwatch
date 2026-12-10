import tempfile, unittest, sqlite3, copy
from pathlib import Path
from checkpoint import Guard, MemoryAnchor, digest, canonical

# Narrow A02-14 protocol simulator: actual SQLite rows and receipt/object bytes.
class Policies:
    _entries={'issuer':{'provider':'p'}}
class Archive:
    def __init__(self,db):
        self.db=db;self.policies=Policies();self.receipts={};self.objects={}
        with self.connect() as c:c.execute('CREATE TABLE events(event TEXT PRIMARY KEY, source TEXT, receipt TEXT, revision TEXT, previous TEXT, observed TEXT)')
    def connect(self): return sqlite3.connect(self.db)
    def _receipt(self,rid,provider):
        raw=self.receipts[rid]
        if digest(raw)!=rid:raise ValueError('receipt checksum')
        import json
        return json.loads(raw)
    def _verify(self,r):
        raw=self.objects[r['objectKey']]
        if digest(raw)!=r['sha256'] or len(raw)!=r['byteLength']:raise ValueError('object checksum')
        return raw
    def admit(self,event,raw,retrieved,fail=False):
        source='issuer';h=digest(raw);rev=digest(canonical([source,h]));key='research-primary/v1/p/objects/'+h
        with self.connect() as c:
            old=c.execute('SELECT receipt FROM events WHERE event=?',(event,)).fetchone()
            if old:
                r=self._receipt(old[0],'p')
                if r['sha256']!=h or r['retrievedAtUTC']!=retrieved:raise ValueError('conflicting replay')
                return old[0]
            prev=c.execute('SELECT revision FROM events ORDER BY observed DESC LIMIT 1').fetchone()
            r={'event':event,'sourceId':source,'revision':rev,'previousRevision':prev[0] if prev else None,'retrievedAtUTC':retrieved,'sha256':h,'policySha256':'a'*64,'accessScope':'private','objectKey':key,'byteLength':len(raw)}
            rr=canonical(r);rid=digest(rr);self.receipts[rid]=rr;self.objects[key]=raw
            c.execute('INSERT INTO events VALUES(?,?,?,?,?,?)',(event,source,rid,rev,r['previousRevision'],retrieved))
            if fail:raise RuntimeError('simulated precommit failure')
            return rid
    def read(self,event):
        with self.connect() as c: row=c.execute('SELECT receipt FROM events WHERE event=?',(event,)).fetchone()
        return self._verify(self._receipt(row[0],'p'))

class GuardTests(unittest.TestCase):
    def setUp(self):
        t=tempfile.TemporaryDirectory();self.addCleanup(t.cleanup);self.db=Path(t.name)/'index.db';self.a=Archive(self.db);self.anchor=MemoryAnchor('epoch-1');self.g=Guard(self.a,self.anchor);self.g.bootstrap_empty()
    def add(self,**kw):
        args={'event':'e1','raw':b'document','retrieved':'2026-12-10T12:00:00Z'};args.update(kw);return self.g.admit(**args)
    def test_replay_idempotent(self):
        a=self.add();self.assertEqual(a,self.add());self.assertEqual(self.anchor.read()[1],1);self.assertEqual(self.g.read('e1'),b'document')
    def test_conflicting_event(self):
        self.add();self.assertRaises(ValueError,self.add,raw=b'changed');self.assertEqual(self.anchor.read()[1],1)
    def test_revision_append(self):
        self.add();self.add(event='e2',raw=b'new',retrieved='2026-12-10T13:00:00Z');self.assertEqual(self.anchor.read()[1],2);self.assertEqual(self.g.read('e1'),b'document')
    def test_index_rollback(self):
        old=self.db.read_bytes();self.add();self.db.write_bytes(old);self.assertRaises(ValueError,self.add);self.assertRaises(ValueError,self.g.verify_restore)
    def test_index_metadata_tamper(self):
        self.add()
        with self.a.connect() as c:c.execute("UPDATE events SET observed='2027-01-01'")
        self.assertRaises(ValueError,self.add)
    def test_receipt_tamper(self):
        rid=self.add();self.a.receipts[rid]=b'bad';self.assertRaises(ValueError,self.g.read,'e1')
    def test_object_tamper(self):
        self.add();k=next(iter(self.a.objects));self.a.objects[k]=b'bad';self.assertRaises(ValueError,self.g.read,'e1')
    def test_precommit_interrupt(self):
        self.assertRaises(RuntimeError,self.add,fail=True);self.assertEqual(self.anchor.read()[1],0);self.add();self.assertEqual(self.anchor.read()[1],1)
    def test_local_ahead_quarantined_then_restore(self):
        prior=self.db.read_bytes();self.assertRaises(RuntimeError,self.add,interrupt='before_anchor');self.assertRaises(ValueError,self.add);self.db.write_bytes(prior);self.g.verify_restore();self.add();self.assertEqual(self.anchor.read()[1],1)
    def test_lost_response_after_checkpoint(self):
        self.assertRaises(RuntimeError,self.add,interrupt='after_anchor');self.add();self.assertEqual(self.anchor.read()[1],1)
    def test_no_rebootstrap(self):
        self.add();self.assertRaises(ValueError,self.g.bootstrap_empty);self.assertRaises(ValueError,Guard(self.a,MemoryAnchor('new')).bootstrap_empty)
    def test_stale_cas(self):
        old=self.anchor.read();self.add();self.assertRaises(ValueError,self.anchor.advance,old,('a'*64,1))
    def test_missing_anchor_blocks(self):
        self.assertRaises(ValueError,Guard(self.a,MemoryAnchor('new')).admit,event='e1',raw=b'a',retrieved='2026-12-10T12:00:00Z')
    def test_valid_rewrite_with_append_quarantined(self):
        self.add();real=self.a.admit
        def rewrite(**kw):
            with self.a.connect() as c:c.execute('DELETE FROM events')
            real(event='replacement',raw=b'rewritten',retrieved='2026-12-10T12:00:00Z')
            return real(**kw)
        self.a.admit=rewrite
        self.assertRaisesRegex(ValueError,'non-append mutation',self.add,event='e2',retrieved='2026-12-10T13:00:00Z')
        self.assertEqual(self.anchor.read()[1],1);self.assertRaises(ValueError,self.g.verify_restore)
    def test_schema_tamper(self):
        with self.a.connect() as c:c.execute('ALTER TABLE events ADD COLUMN extra TEXT')
        self.assertRaisesRegex(ValueError,'index schema',self.add)
if __name__=='__main__':unittest.main()
