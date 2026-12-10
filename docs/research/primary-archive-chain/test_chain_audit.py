import json
import sqlite3
import tempfile
import unittest
from contextlib import closing
from pathlib import Path
from chain_audit import audit, canonical, sha

class ChainTests(unittest.TestCase):
    def setUp(self):
        t=tempfile.TemporaryDirectory(); self.addCleanup(t.cleanup)
        self.root=Path(t.name); self.db=self.root/'index.db'; self.providers={'a':'p','b':'p'}
        self.base=self.root/'research-primary/v1/p'
        (self.base/'objects').mkdir(parents=True); (self.base/'receipts').mkdir()
        with closing(sqlite3.connect(self.db)) as c, c:
            c.execute('CREATE TABLE events(event TEXT PRIMARY KEY,source TEXT,receipt TEXT UNIQUE,revision TEXT,previous TEXT,observed TEXT)')
        self.add('e1','a',1,b'A'); self.add('e2','a',2,b'B'); self.add('e3','a',3,b'C')
        self.pin=self.run_audit()['checkpoint']
    def sql(self,q,args=()):
        with closing(sqlite3.connect(self.db)) as c, c: return c.execute(q,args).fetchall()
    def add(self,event,source,hour,data):
        old=self.sql('SELECT revision FROM events WHERE source=? ORDER BY observed DESC LIMIT 1',(source,))
        content=sha(data); rev=sha(canonical([source,content])); key='research-primary/v1/p/objects/'+content
        rec={'event':event,'sourceId':source,'revision':rev,'previousRevision':old[0][0] if old else None,'retrievedAtUTC':f'2026-12-10T{hour:02}:00:00Z','sha256':content,'objectKey':key,'byteLength':len(data),'accessScope':'private'}
        raw=canonical(rec); rid=sha(raw); (self.root/key).write_bytes(data); (self.base/'receipts'/(rid+'.json')).write_bytes(raw)
        self.sql('INSERT INTO events VALUES(?,?,?,?,?,?)',(event,source,rid,rev,rec['previousRevision'],rec['retrievedAtUTC']))
    def run_audit(self,expected=None): return audit(self.db,self.root,self.providers,expected=expected)
    def test_valid(self): self.assertEqual(self.run_audit(self.pin)['checkpoint']['eventCount'],3)
    def test_old_revision_corrupt(self):
        self.sql("UPDATE events SET revision=? WHERE event='e1'",('0'*64,)); self.assertRaises(ValueError,self.run_audit)
    def test_old_time_reordered(self):
        self.sql("UPDATE events SET observed='2026-12-10T04:00:00Z' WHERE event='e1'"); self.assertRaises(ValueError,self.run_audit)
    def test_interior_deleted(self):
        self.sql("DELETE FROM events WHERE event='e2'"); self.assertRaises(ValueError,self.run_audit)
    def test_source_reassigned(self):
        self.sql("UPDATE events SET source='b' WHERE event='e2'"); self.assertRaises(ValueError,self.run_audit)
    def test_old_document_corrupt(self):
        (self.base/'objects'/sha(b'A')).write_bytes(b'X'); self.assertRaises(ValueError,self.run_audit)
    def test_old_receipt_corrupt(self):
        rid=self.sql("SELECT receipt FROM events WHERE event='e1'")[0][0]; (self.base/'receipts'/(rid+'.json')).write_bytes(b'{}'); self.assertRaises(ValueError,self.run_audit)
    def test_tail_deleted_external_pin(self):
        self.sql("DELETE FROM events WHERE event='e3'"); self.assertRaises(ValueError,self.run_audit,self.pin)
    def test_tail_deleted_without_pin_negative_control(self):
        self.sql("DELETE FROM events WHERE event='e3'"); self.assertEqual(self.run_audit()['checkpoint']['eventCount'],2)
    def test_same_revision_interior_deleted_external_pin(self):
        self.add('e4','a',4,b'C'); self.add('e5','a',5,b'C'); pin=self.run_audit()['checkpoint']; self.sql("DELETE FROM events WHERE event='e4'"); self.assertRaises(ValueError,self.run_audit,pin)
    def test_same_revision_interior_deleted_without_pin_negative_control(self):
        self.add('e4','a',4,b'C'); self.add('e5','a',5,b'C'); self.sql("DELETE FROM events WHERE event='e4'"); self.assertEqual(self.run_audit()['checkpoint']['eventCount'],4)
    def test_multiple_sources(self):
        self.add('e4','b',1,b'A'); x=self.run_audit(); self.assertEqual((x['sources'],x['uniqueObjects']),(2,3))
    def test_unknown_provider(self):
        self.providers={}; self.assertRaises(ValueError,self.run_audit)
    def test_no_authority_claim(self):
        x=self.run_audit(self.pin); self.assertTrue(x['expectedCheckpointMatched']); self.assertFalse(x['independentAuthorityVerified']); self.assertFalse(x['productionAuthorized'])
    def test_read_only(self):
        before=self.db.read_bytes(); self.run_audit(self.pin); self.assertEqual(self.db.read_bytes(),before)
    def test_bad_pin(self):
        self.assertRaises(ValueError,self.run_audit,{**self.pin,'eventCount':True})

if __name__=='__main__': unittest.main(verbosity=2)
