"""Exact A02-14 source with local objects and SQLite; simulated anchor only."""
import hashlib, tempfile, unittest, sys
from pathlib import Path
from contextlib import closing
from checkpoint import Guard, MemoryAnchor
BASE=Path(__file__).resolve().parent
sys.path.insert(0,str(BASE))
from archive import Archive, LocalObjects, Policies
URL='https://example.org/primary.pdf'; NOW='2026-12-10T18:00:00Z'
POL={'issuer':{'provider':'issuer-public','policy_id':'p1','revision':'r1','rights_basis':'synthetic test only','valid_from':'2026-01-01T00:00:00Z','review_until':'2027-01-01T00:00:00Z','retention':'indefinite_reviewed','collect':True,'retain_private':True,'derive_research':True,'redistribute_commercial':False,'urls':[URL],'media':['application/pdf'],'max_bytes':1000}}
class ExactArchive(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        raw=(BASE/'archive.py').read_bytes();assert hashlib.sha1(b'blob '+str(len(raw)).encode()+b'\0'+raw).hexdigest()=='9bd4429b881a32a3c1b913ffdde2925d53fb1abc'
    def setUp(self):
        t=tempfile.TemporaryDirectory();self.addCleanup(t.cleanup);root=Path(t.name);self.db=root/'archive.db';self.a=Archive(LocalObjects(root/'objects'),self.db,Policies(POL),initialize=True);self.anchor=MemoryAnchor('test-epoch');self.g=Guard(self.a,self.anchor);self.g.bootstrap_empty()
    def add(self,**kw):
        args=dict(event='e1',source='issuer',chain=[URL],media='application/pdf',raw=b'%PDF-1.7 test',retrieved='2026-12-10T12:00:00Z',now=NOW);args.update(kw);return self.g.admit(**args)
    def test_exact_adapter_replay_revision_and_rights(self):
        r=self.add();self.assertEqual(self.add(),r);self.add(event='e2',raw=b'%PDF-1.7 revised',retrieved='2026-12-10T13:00:00Z');self.assertEqual(self.anchor.read()[1],2);self.assertEqual(self.g.read('e1','issuer',NOW),b'%PDF-1.7 test');self.assertRaises(ValueError,self.g.read,'e1','issuer',NOW,action='redistribute_commercial')
    def test_exact_adapter_interrupted_writes(self):
        for stage in ['object','receipt','index']:
            self.assertRaises(RuntimeError,self.add,fail_at=stage);self.assertEqual(self.anchor.read()[1],0);self.g.verify_restore()
        self.add();self.assertEqual(self.anchor.read()[1],1)
    def test_exact_adapter_lost_response_before_anchor(self):
        old=self.db.read_bytes();self.assertRaises(RuntimeError,self.add,fail_at='response');self.assertRaises(ValueError,self.add);self.db.write_bytes(old);self.g.verify_restore();self.add();self.assertEqual(self.anchor.read()[1],1)
    def test_exact_adapter_rollback_and_recover_exact(self):
        old=self.db.read_bytes();self.add();good=self.db.read_bytes();self.db.write_bytes(old);self.assertRaises(ValueError,self.add);self.db.write_bytes(good);self.g.verify_restore();self.add();self.assertEqual(self.anchor.read()[1],1)
    def test_exact_adapter_tampered_index(self):
        self.add()
        with closing(self.a.connect()) as c:c.execute("UPDATE events SET source='different'")
        self.assertRaises(ValueError,self.g.read,'e1','issuer',NOW)
if __name__=='__main__':unittest.main()
