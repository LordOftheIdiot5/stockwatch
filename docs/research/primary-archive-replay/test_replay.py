import copy, sqlite3, tempfile, unittest
from pathlib import Path
from archive import Archive, LocalObjects, Policies

NOW = '2026-12-10T18:00:00Z'
T1 = '2026-12-10T12:00:00Z'
T2 = '2026-12-10T13:00:00Z'
T3 = '2026-12-10T14:00:00Z'
URL = 'https://example.org/report.pdf'
POL = {'issuer': {'provider':'issuer-public','policy_id':'p1','revision':'r1','rights_basis':'synthetic test only','valid_from':'2026-01-01T00:00:00Z','review_until':'2027-01-01T00:00:00Z','retention':'indefinite_reviewed','collect':True,'retain_private':True,'derive_research':True,'redistribute_commercial':False,'urls':[URL],'media':['application/pdf'],'max_bytes':1000}}

class ReplayTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory(); self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name); self.db = self.root/'index.db'
        self.objects = LocalObjects(self.root/'objects')
        self.archive = Archive(self.objects,self.db,Policies(POL),initialize=True)
    def add(self, **kw):
        args = dict(event='e1',source='issuer',chain=[URL],media='application/pdf',raw=b'%PDF-1.7\nA',retrieved=T1,now=NOW)
        args.update(kw); return self.archive.admit(**args)
    def rows(self):
        with sqlite3.connect(self.db) as c: return c.execute('SELECT * FROM events ORDER BY observed').fetchall()
    def corrupt(self, field, value, event='e1'):
        assert field in ('source','revision','previous','observed','receipt')
        with sqlite3.connect(self.db) as c: c.execute('UPDATE events SET '+field+'=? WHERE event=?',(value,event))
    def rejected_without_mutation(self, **kw):
        before = self.rows(); files = sorted((str(p.relative_to(self.root)),p.read_bytes()) for p in self.objects.root.rglob('*') if p.is_file())
        with self.assertRaises(ValueError): self.add(**kw)
        self.assertEqual(before,self.rows())
        self.assertEqual(files,sorted((str(p.relative_to(self.root)),p.read_bytes()) for p in self.objects.root.rglob('*') if p.is_file()))
    def test_replay_same_receipt(self):
        self.assertEqual(self.add(),self.add()); self.assertEqual(len(self.rows()),1)
    def test_replay_after_newer_revision(self):
        rid=self.add(); self.add(event='e2',retrieved=T2,raw=b'B'); self.assertEqual(self.add(),rid)
    def test_replay_source_corrupt(self):
        self.add(); self.corrupt('source','other'); self.rejected_without_mutation()
    def test_replay_revision_corrupt(self):
        self.add(); self.corrupt('revision','0'*64); self.rejected_without_mutation()
    def test_replay_previous_corrupt(self):
        self.add(); self.corrupt('previous','0'*64); self.rejected_without_mutation()
    def test_replay_observed_corrupt(self):
        self.add(); self.corrupt('observed',T2); self.rejected_without_mutation()
    def test_replay_noninitial_previous_missing(self):
        self.add(); self.add(event='e2',retrieved=T2,raw=b'B'); self.corrupt('previous',None,'e2'); self.rejected_without_mutation(event='e2',retrieved=T2,raw=b'B')
    def test_replay_receipt_substitution(self):
        self.add(); rid=self.add(event='e2',retrieved=T2,raw=b'B')
        with sqlite3.connect(self.db) as c: c.execute("DELETE FROM events WHERE event='e2'")
        self.corrupt('receipt',rid); self.rejected_without_mutation()
    def test_replay_changed_document(self):
        self.add(); self.rejected_without_mutation(raw=b'B')
    def test_replay_rights_revoked(self):
        self.add(); p=copy.deepcopy(POL); p['issuer']['retain_private']=False; self.archive.policies=Policies(p); self.rejected_without_mutation()
    def test_append_head_revision_corrupt(self):
        self.add(); self.corrupt('revision','0'*64); self.rejected_without_mutation(event='e2',retrieved=T2,raw=b'B')
    def test_append_head_previous_corrupt(self):
        self.add(); self.add(event='e2',retrieved=T2,raw=b'B'); self.corrupt('previous',None,'e2'); self.rejected_without_mutation(event='e3',retrieved=T3,raw=b'C')
    def test_append_head_observed_corrupt(self):
        self.add(); self.corrupt('observed','2026-12-10T11:00:00Z'); self.rejected_without_mutation(event='e2',retrieved=T2,raw=b'B')
    def test_append_valid_chain(self):
        self.add(); self.add(event='e2',retrieved=T2,raw=b'B'); self.add(event='e3',retrieved=T3,raw=b'C'); rows=self.rows(); self.assertEqual(rows[2][4],rows[1][3]); self.assertEqual(rows[1][4],rows[0][3])
    def test_restore_negative_control(self):
        backup=self.db.read_bytes(); rid=self.add(); self.db.write_bytes(backup); self.assertEqual(self.rows(),[]); self.assertEqual(self.add(),rid) # external anchor still required

if __name__=='__main__': unittest.main(verbosity=2)
