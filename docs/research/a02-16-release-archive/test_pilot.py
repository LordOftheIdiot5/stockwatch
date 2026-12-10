import json, tempfile, unittest
from pathlib import Path
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
from pilot import Authority,Pilot,check_signed
class Archive(unittest.TestCase):
 def setUp(self):
  self.t=tempfile.TemporaryDirectory(); self.addCleanup(self.t.cleanup); self.root=Path(self.t.name); self.key=Ed25519PrivateKey.generate(); self.a=Authority(self.root/'anchor.sqlite',self.key,'fixture'); self.p=Pilot(self.root/'archive',self.a,self.key.public_key(),'fixture',{'s':{'revision':'r1','collection':True,'privateRetention':True,'commercialRedistribution':False}}); self.addCleanup(self.a.db.close); self.addCleanup(self.p.db.close)
 def add(self,op='one',raw=b'original',**kw): return self.p.admit('s',op,raw,'r1',**kw)
 def test_admit_retrieve(self): self.add(); self.assertEqual(self.p.retrieve('one'),b'original'); self.assertEqual(self.p.scrub(),1)
 def test_repeat_operation(self): self.assertEqual(self.add(),self.add()); self.assertEqual(self.p.scrub(),1)
 def test_same_content_new_receipt(self): a=self.add(); b=self.add('two'); self.assertEqual(a['body']['revision'],b['body']['revision']); self.assertEqual(len(list(self.p.objects.iterdir())),1); self.assertEqual(self.p.scrub(),2)
 def test_changed_content_revision(self): a=self.add(); b=self.add('two',b'changed'); self.assertNotEqual(a['body']['revision'],b['body']['revision']); self.assertEqual(b['body']['priorRevision'],a['body']['revision']); self.assertEqual(self.p.retrieve('one'),b'original')
 def test_replay_conflict(self): self.add(); self.assertRaises(ValueError,self.add,'one',b'changed')
 def test_rights_hold(self): self.assertRaises(ValueError,self.p.admit,'unknown','x',b'x','r1'); self.assertRaises(ValueError,self.p.admit,'s','x',b'x','wrong')
 def test_pending_recovery(self): self.assertRaises(RuntimeError,self.add,crash='pending'); self.assertIsNone(self.a.head()); self.assertEqual(self.p.retrieve('one'),b'original'); self.assertEqual(self.p.scrub(),1)
 def test_anchor_recovery(self): self.assertRaises(RuntimeError,self.add,crash='anchor'); self.assertIsNotNone(self.a.head()); self.assertEqual(self.p.retrieve('one'),b'original'); self.assertEqual(self.p.scrub(),1)
 def test_index_rollback(self): self.add(); self.add('two',b'changed'); self.p.db.execute('DELETE FROM entries WHERE seq=2'); self.assertRaises(ValueError,self.p.sync)
 def test_old_row_deletion_detected_on_scrub(self): self.add(); self.add('two',b'changed'); self.p.db.execute('DELETE FROM entries WHERE seq=1'); self.assertEqual(self.p.sync()[0],2); self.assertRaises(ValueError,self.p.scrub)
 def test_corrupt_object(self): r=self.add(); (self.p.objects/r['body']['sha256']).write_bytes(b'bad'); self.assertRaises(ValueError,self.p.retrieve,'one')
 def test_bad_signature(self): r=self.add(); r['signature']='00'*64; self.assertRaises(ValueError,check_signed,r,self.key.public_key())
 def test_anchor_cas(self): r=self.add(); b=dict(r['body'],op='other'); self.assertRaises(ValueError,self.a.append,b)
 def test_revoke(self): self.add(); self.p.policies['s']['privateRetention']=False; self.assertRaises(ValueError,self.p.retrieve,'one')
 def test_negative_control_both_stores_rollback(self): self.add(); self.p.db.execute('DELETE FROM entries'); self.a.db.execute('DELETE FROM events'); self.assertEqual(self.p.sync(),(0,'0'*64))
