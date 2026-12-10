import unittest, tempfile, sqlite3, copy, json
from pathlib import Path
from archive import Archive, LocalObjects, Policies, sha, canonical
from containment import hold, held_bytes, patch, git_blob

NOW='2026-12-10T18:00:00Z'; T1='2026-12-10T12:00:00Z'; T2='2026-12-10T13:00:00Z'; URL='https://example.org/report.pdf'
POL={'issuer':{'provider':'issuer-public','policy_id':'p1','revision':'r1','rights_basis':'synthetic operator test only','valid_from':'2026-01-01T00:00:00Z','review_until':'2027-01-01T00:00:00Z','retention':'indefinite_reviewed','collect':True,'retain_private':True,'derive_research':True,'redistribute_commercial':False,'urls':[URL],'media':['application/pdf'],'max_bytes':1000}}
class ArchiveTests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory(); self.addCleanup(self.tmp.cleanup); self.root=Path(self.tmp.name); self.objects=LocalObjects(self.root/'objects'); self.db=self.root/'index.db'; self.archive=Archive(self.objects,self.db,Policies(POL),initialize=True)
    def add(self, **kw):
        args=dict(event='e1',source='issuer',chain=[URL],media='application/pdf',raw=b'%PDF-1.7\nA',retrieved=T1,now=NOW);args.update(kw);return self.archive.admit(**args)
    def rows(self):
        with sqlite3.connect(self.db) as c: return c.execute('SELECT * FROM events ORDER BY observed').fetchall()
    def policy(self, **kw):
        p=copy.deepcopy(POL);p['issuer'].update(kw);self.archive.policies=Policies(p)
    def test_duplicate_event(self):
        self.assertEqual(self.add(),self.add());self.assertEqual(len(self.rows()),1)
    def test_repeated_bytes_new_receipt(self):
        a=self.add();b=self.add(event='e2',retrieved=T2);self.assertNotEqual(a,b);r=self.rows();self.assertEqual(r[0][3],r[1][3]);self.assertEqual(r[1][4],r[0][3]);self.assertEqual(len(list(self.objects.root.glob('**/objects/*'))),1)
    def test_changed_document(self):
        self.add();self.add(event='e2',retrieved=T2,raw=b'%PDF-1.7\nB');r=self.rows();self.assertNotEqual(r[0][3],r[1][3]);self.assertEqual(r[1][4],r[0][3]);self.assertEqual(self.archive.read('e1','issuer',NOW),b'%PDF-1.7\nA')
    def test_conflicting_replay(self):
        self.add();self.assertRaises(ValueError,self.add,raw=b'different');self.assertEqual(len(self.rows()),1)
    def test_conflicting_clock(self):
        self.add();self.assertRaises(ValueError,self.add,event='e2')
    def test_future_retrieval(self): self.assertRaises(ValueError,self.add,retrieved='2026-12-11T00:00:00Z')
    def test_collection_denied(self):
        self.policy(collect=False);self.assertRaises(ValueError,self.add);self.assertEqual(self.rows(),[])
    def test_retention_denied(self):
        self.policy(retain_private=False);self.assertRaises(ValueError,self.add)
    def test_finite_retention_held(self):
        self.policy(retention='limited');self.assertRaises(ValueError,self.add)
    def test_expired_policy(self):
        self.policy(review_until=T2);self.assertRaises(ValueError,self.add)
    def test_redirect_denied(self): self.assertRaises(ValueError,self.add,chain=[URL,'https://evil.example/a'])
    def test_media_denied(self): self.assertRaises(ValueError,self.add,media='text/html')
    def test_size_denied(self): self.assertRaises(ValueError,self.add,raw=b'x'*1001)
    def test_unknown_source(self): self.assertRaises(ValueError,self.add,source='unknown')
    def test_derived_rights_separate(self):
        self.add();self.policy(derive_research=False);self.assertRaises(ValueError,self.archive.read,'e1','issuer',NOW,action='derive_research');self.assertTrue(self.archive.read('e1','issuer',NOW))
    def test_redistribution_separate(self):
        self.add();self.assertTrue(self.archive.read('e1','issuer',NOW,action='derive_research'));self.assertRaises(ValueError,self.archive.read,'e1','issuer',NOW,action='redistribute_commercial')
    def test_corrupted_object(self):
        self.add();p=next(self.objects.root.glob('**/objects/*'));p.write_bytes(b'bad');self.assertRaises(ValueError,self.archive.read,'e1','issuer',NOW);self.assertRaises(ValueError,self.add)
    def test_corrupted_receipt(self):
        self.add();p=next(self.objects.root.glob('**/receipts/*'));p.write_bytes(b'bad');self.assertRaises(ValueError,self.archive.read,'e1','issuer',NOW)
    def test_index_mismatch(self):
        self.add();
        with sqlite3.connect(self.db) as c: c.execute("UPDATE events SET revision='wrong'")
        self.assertRaises(ValueError,self.archive.read,'e1','issuer',NOW)
    def test_recover_interrupted_object(self): self.recover('object')
    def test_recover_interrupted_receipt(self): self.recover('receipt')
    def test_recover_interrupted_index(self): self.recover('index')
    def recover(self,phase):
        self.assertRaises(RuntimeError,self.add,fail_at=phase);self.assertEqual(self.rows(),[]);self.add();self.assertEqual(len(self.rows()),1);self.assertTrue(self.archive.read('e1','issuer',NOW))
    def test_lost_response(self):
        self.assertRaises(RuntimeError,self.add,fail_at='response');self.assertEqual(len(self.rows()),1);self.assertEqual(self.add(),self.rows()[0][2])
    def test_missing_db_no_auto_rebuild(self):
        self.db.unlink();self.assertRaises(ValueError,Archive,self.objects,self.db,Policies(POL));self.assertFalse(self.db.exists())
    def test_rollback_negative_control(self):
        backup=self.db.read_bytes();self.add();self.db.write_bytes(backup);self.assertEqual(self.rows(),[]);self.add();self.assertEqual(len(self.rows()),1) # local restore reopens event; external anchor required

class ContainmentTests(unittest.TestCase):
    def fixture(self): return {'schemaVersion':1,'dataset':'esef-annual-fundamentals','asOf':'2026-12-09','companies':[{'metrics':{'assets':'123'},'source':'secret'}],'coverage':{'companies':1},'otherLeak':'secret'}
    def test_global_hold(self):
        a=self.fixture();b=hold(a);self.assertEqual(b['companies'],[]);self.assertEqual(b['coverage']['companies'],0);self.assertNotIn('123',json.dumps(b));self.assertNotIn('secret',json.dumps(b));self.assertTrue(a['companies'])
    def test_hold_idempotent(self): self.assertEqual(hold(hold(self.fixture())),hold(self.fixture()))
    def test_malformed_envelope(self): self.assertRaises(ValueError,hold,{'companies':[]})
    def test_bad_clock(self):
        a=self.fixture();a['asOf']='2026-02-30';self.assertRaises(ValueError,hold,a)
    def test_empty_state(self): self.assertEqual(json.loads(held_bytes(json.dumps(self.fixture()).encode()))['companies'],[])
    def test_patch_rejects_changed_source(self): self.assertRaises(ValueError,patch,'scripts/esef_public_fundamentals.py',b'bad')
    def test_no_implicit_approval(self):
        a=self.fixture();a['companies'][0]['consolidationVerified']=True;a['publicationAuthorized']=True;self.assertEqual(hold(a)['companies'],[])
if __name__=='__main__': unittest.main(verbosity=2)
