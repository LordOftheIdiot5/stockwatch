import unittest
from datetime import datetime,timezone
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
from pilot import canonical,digest
from preflight import evaluate,LIMITS
class Preflight(unittest.TestCase):
 def setUp(self):
  self.pk=Ed25519PrivateKey.generate(); self.tk=Ed25519PrivateKey.generate(); self.now=datetime(2026,12,10,12,tzinfo=timezone.utc); self.p=dict(account='fixture',source='s',revision='v1',revoked=False,validFrom='2026-12-01T00:00:00Z',expires='2026-12-31T00:00:00Z',rights=dict(collection=True,privateRetention=True,derivedResearch=False,commercialRedistribution=False),hosts=['example.invalid'],mediaTypes=['text/plain'],maxBytes=1000); self.s=dict(account='fixture',scope='entire_cloudflare_account',plan='workers_paid',cycleStart='2026-12-01T00:00:00Z',cycleEnd='2027-01-01T00:00:00Z',asOf='2026-12-10T11:55:00Z',meters={k:0 for k in LIMITS}); self.r=dict(source='s',policyRevision='v1',url='https://example.invalid/doc',mediaType='text/plain',byteLength=10); self.active={k:0 for k in LIMITS}; self.proposal=self.active.copy()
 def sign(self,v,k): return dict(body=v,digest=digest(canonical(v)),signature=k.sign(canonical(v)).hex())
 def run_eval(self): return evaluate(self.sign(self.p,self.pk),self.sign(self.s,self.tk),self.r,self.active,self.proposal,policy_key=self.pk.public_key(),telemetry_key=self.tk.public_key(),account='fixture',now=self.now)
 def test_candidate_not_authorization(self):
  r=self.run_eval(); self.assertEqual(r['decision'],'offline_candidate'); self.assertFalse(r['executionAuthorized']); self.assertFalse(r['commercialRedistributionPolicy']); self.assertFalse(r['retentionAuthorized'])
 def test_rights(self): self.p['rights']['privateRetention']=False; self.assertRaises(ValueError,self.run_eval)
 def test_revoked(self): self.p['revoked']=True; self.assertRaises(ValueError,self.run_eval)
 def test_expired(self): self.p['expires']='2026-12-09T00:00:00Z'; self.assertRaises(ValueError,self.run_eval)
 def test_host(self): self.r['url']='https://example.invalid.evil.invalid/x'; self.assertRaises(ValueError,self.run_eval)
 def test_stale(self): self.s['asOf']='2026-12-10T11:00:00Z'; self.assertRaises(ValueError,self.run_eval)
 def test_scope(self): self.s['scope']='single_worker'; self.assertRaises(ValueError,self.run_eval)
 def test_missing_meter(self): self.s['meters'].pop('r2_class_a'); self.assertRaises(ValueError,self.run_eval)
 def test_budget(self): self.active['r2_class_a']=600000; self.assertEqual(self.run_eval()['decision'],'hold_budget')
 def test_invalid_signature(self):
  self.assertRaises(ValueError,evaluate,self.sign(self.p,self.tk),self.sign(self.s,self.tk),self.r,self.active,self.proposal,policy_key=self.pk.public_key(),telemetry_key=self.tk.public_key(),account='fixture',now=self.now)
