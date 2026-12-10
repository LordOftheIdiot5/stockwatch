import copy
import unittest
from checkpoint import Authority, digest, snapshot

KEY = b'x'*32

def row(n, source='a', prior=None, hour=None, revision=None):
    return ['e'+str(n),source,digest(['receipt',n]),revision or digest(['revision',n]),prior,f'2026-12-10T{hour if hour is not None else n:02}:00:00Z']

class CheckpointTests(unittest.TestCase):
    def setUp(self):
        self.a = Authority('nordl-test',KEY)
        self.gen = self.a.current()
        self.r1 = row(1)
        self.r2 = row(2,prior=self.r1[3])
        self.rows = [self.r1,self.r2]
        self.one = self.a.advance(self.gen,[],[self.r1])
        self.two = self.a.advance(self.one,[self.r1],self.rows)
    def test_current_match(self): self.assertEqual(self.a.check(self.rows),self.two)
    def test_local_restore(self): self.assertRaises(ValueError,self.a.check,[self.r1])
    def test_missing_tail(self): self.assertRaises(ValueError,self.a.check,[])
    def test_stale_cas(self): self.assertRaises(ValueError,self.a.advance,self.gen,[],[row(3)])
    def test_lost_response(self): self.assertEqual(self.a.advance(self.one,[self.r1],self.rows),self.two)
    def test_before_mismatch(self): self.assertRaises(ValueError,self.a.advance,self.two,[self.r1],self.rows+[row(3,'b')])
    def test_rewrite(self): self.assertRaises(ValueError,self.a.advance,self.two,self.rows,[row(3,'b'),row(4,'b',prior=digest(['revision',3])),row(5,'c')])
    def test_historical_insertion(self):
        # Same-content insertion could preserve predecessor linkage.
        extra=row(3,prior=self.r1[3],hour=1,revision=self.r1[3]); extra[5]='2026-12-10T01:30:00Z'
        snapshot(self.rows+[extra])
        with self.assertRaisesRegex(ValueError,'historical insertion'): self.a.advance(self.two,self.rows,self.rows+[extra])
    def test_cross_archive(self): self.assertRaises(ValueError,Authority('other',KEY).verify,self.two)
    def test_wrong_key(self): self.assertRaises(ValueError,Authority('nordl-test',b'y'*32).verify,self.two)
    def test_bad_mac(self):
        p=copy.deepcopy(self.two); p['mac']='0'*64; self.assertRaises(ValueError,self.a.verify,p)
    def test_payload_tamper(self):
        p=copy.deepcopy(self.two); p['payload']['pin']['eventCount']=99; self.assertRaises(ValueError,self.a.verify,p)
    def test_noop(self): self.assertRaises(ValueError,self.a.advance,self.two,self.rows,self.rows)
    def test_multiple_sources(self):
        extra=row(3,'b',hour=1); x=self.a.advance(self.two,self.rows,self.rows+[extra]); self.assertEqual(x['payload']['sequence'],3)
    def test_determinism(self): self.assertEqual(snapshot(self.rows)[0],snapshot(self.rows[::-1])[0])
    def test_interrupted_local_commit(self):
        extra=row(3,prior=self.r2[3]); after=self.rows+[extra]
        self.assertRaises(ValueError,self.a.check,after)
        new=self.a.advance(self.two,self.rows,after); self.assertEqual(self.a.check(after),new)
    def test_authority_restore_negative_control(self):
        # Both restore domains rolled back: no independent state remains.
        restored=Authority('nordl-test',KEY); restored.advance(restored.current(),[],[self.r1]); self.assertEqual(restored.check([self.r1]),self.one)
    def test_duplicate_event(self): self.assertRaises(ValueError,snapshot,self.rows+[self.r1])

if __name__=='__main__': unittest.main(verbosity=2)
