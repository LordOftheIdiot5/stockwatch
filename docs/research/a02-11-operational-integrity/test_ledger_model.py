import concurrent.futures
import dataclasses
import os
import pathlib
import shutil
import sqlite3
import subprocess
import sys
import tempfile
import unittest
from ledger_model import initialize, review, identity


class Ledger(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root=pathlib.Path(self.tmp.name)
        self.store=str(self.root/'store.db')
        self.anchor=str(self.root/'anchor.db')
        self.p=initialize(self.store,self.anchor,'e'*64)
        self.args=dict(run=1,attempt=1,receipt='a'*64,effect='b'*64)

    def step(self, op, want, pins=None, **kw):
        r=review(pins or self.p,op,**(self.args|kw))
        self.assertIs(r['authorizesExecution'],False)
        self.assertEqual(r['decision'],want,r)
        return r

    def claimed(self):
        self.step('observe','observed_review')
        return self.step('claim','claimed_review')['fence']

    def test_normal_and_replay(self):
        f=self.claimed()
        self.step('begin','simulated_intent_recorded',fence=f)
        self.step('settle','reconciled_verified',fence=f,outcome='verified')
        self.step('claim','logical_effect_already_recorded_hold')
        self.step('begin','stale_or_consumed_fence_hold',fence=f)

    def test_rollback_same_inode(self):
        self.step('observe','observed_review')
        before=pathlib.Path(self.store).read_bytes()
        self.step('claim','claimed_review')
        pathlib.Path(self.store).write_bytes(before)
        self.step('claim','checkpoint_mismatch_hold')

    def test_alternate_store(self):
        self.claimed()
        other=str(self.root/'other.db')
        shutil.copyfile(self.store,other)
        self.step('claim','store_identity_hold',pins=dataclasses.replace(self.p,store=other))

    def test_replaced_store_inode(self):
        self.claimed()
        other=self.root/'other.db'
        shutil.copyfile(self.store,other)
        os.replace(other,self.store)
        self.step('claim','store_identity_hold')

    def test_wrong_epoch(self):
        self.step('observe','checkpoint_mismatch_hold',pins=dataclasses.replace(self.p,epoch='f'*64))

    def test_cross_run_dedup(self):
        self.claimed()
        self.step('observe','observed_review',run=2)
        self.step('claim','logical_effect_already_recorded_hold',run=2)

    def test_new_effect_allowed(self):
        self.claimed()
        self.step('observe','observed_review',run=2)
        self.step('claim','claimed_review',run=2,effect='c'*64)

    def test_supersession_pending(self):
        f=self.claimed()
        self.step('observe','observed_review',attempt=2,receipt='c'*64)
        self.step('begin','stale_or_conflicting_attempt_hold',fence=f)
        r=self.step('claim','logical_effect_already_recorded_hold',attempt=2,receipt='c'*64)
        self.assertEqual(r['state'],'revoked')

    def test_supersession_inflight(self):
        f=self.claimed()
        self.step('begin','simulated_intent_recorded',fence=f)
        self.step('observe','observed_review',attempt=2,receipt='c'*64)
        r=self.step('claim','logical_effect_already_recorded_hold',attempt=2,receipt='c'*64)
        self.assertEqual(r['state'],'unknown')
        self.step('settle','reconciled_verified',fence=f,outcome='verified')

    def test_conflicting_receipt_poison(self):
        f=self.claimed()
        self.step('observe','conflicting_receipt_hold',receipt='c'*64)
        self.step('begin','stale_or_conflicting_attempt_hold',fence=f)
        self.step('claim','stale_or_conflicting_attempt_hold',receipt='c'*64)

    def test_stale_observation(self):
        self.step('observe','observed_review',attempt=2)
        self.step('observe','stale_attempt_hold')

    def test_wrong_fence(self):
        f=self.claimed()
        self.step('begin','stale_or_consumed_fence_hold',fence=f+1)

    def test_concurrent_claims(self):
        self.step('observe','observed_review')
        with concurrent.futures.ThreadPoolExecutor(max_workers=8) as pool:
            results=list(pool.map(lambda _:review(self.p,'claim',**self.args),range(16)))
        self.assertEqual(sum(r['decision']=='claimed_review' for r in results),1)
        self.assertEqual(sum(r['decision']=='logical_effect_already_recorded_hold' for r in results),15)
        self.assertTrue(all(r['authorizesExecution'] is False for r in results))

    def test_concurrent_begin(self):
        f=self.claimed()
        with concurrent.futures.ThreadPoolExecutor(max_workers=8) as pool:
            results=list(pool.map(lambda _:review(self.p,'begin',fence=f,**self.args),range(8)))
        self.assertEqual(sum(r['decision']=='simulated_intent_recorded' for r in results),1)
        self.assertEqual(sum(r['decision']=='stale_or_consumed_fence_hold' for r in results),7)

    def child(self, code):
        return subprocess.run([sys.executable,'-B','-c',code],cwd=pathlib.Path(__file__).parent).returncode

    def test_process_exit_before_commit(self):
        self.step('observe','observed_review')
        self.assertEqual(self.child(f'import sqlite3,os; d=sqlite3.connect({self.store!r}); d.execute("BEGIN IMMEDIATE"); d.execute("UPDATE meta SET seq=999"); os._exit(19)'),19)
        self.step('claim','claimed_review')

    def test_process_exit_after_store_commit_before_anchor(self):
        self.step('observe','observed_review')
        code=f'import ledger_model as l,os; from ledger_model import Pins; l._after_store_commit=lambda:os._exit(19); l.review({self.p!r},"claim",**{self.args!r})'
        self.assertEqual(self.child(code),19)
        self.step('claim','checkpoint_mismatch_hold')

    def test_lost_response_after_anchored_commit(self):
        self.step('observe','observed_review')
        code=f'from ledger_model import Pins,review; import os; r=review({self.p!r},"claim",**{self.args!r}); assert r["decision"]=="claimed_review"; os._exit(19)'
        self.assertEqual(self.child(code),19)
        self.step('claim','logical_effect_already_recorded_hold')

    def test_ambiguous_simulated_effect(self):
        f=self.claimed()
        self.step('begin','simulated_intent_recorded',fence=f)
        self.step('settle','reconciled_unknown',fence=f,outcome='unknown')
        self.step('claim','logical_effect_already_recorded_hold')
        self.step('begin','stale_or_consumed_fence_hold',fence=f)
        self.step('settle','reconciled_verified',fence=f,outcome='verified')

    def test_missing_store_not_recreated(self):
        os.unlink(self.store)
        self.step('observe','store_unavailable_or_unknown_hold')
        self.assertFalse(os.path.exists(self.store))

    def test_invalid_request(self):
        self.step('observe','invalid_request_hold',run=True)
        self.step('claim','invalid_request_hold',effect='bad')

    def test_anchor_rollback_alone(self):
        before=pathlib.Path(self.anchor).read_bytes()
        self.claimed()
        pathlib.Path(self.anchor).write_bytes(before)
        self.step('claim','checkpoint_mismatch_hold')

    def test_both_rollback_demonstrates_external_anchor_requirement(self):
        self.step('observe','observed_review')
        s=pathlib.Path(self.store).read_bytes(); a=pathlib.Path(self.anchor).read_bytes()
        self.step('claim','claimed_review')
        pathlib.Path(self.store).write_bytes(s); pathlib.Path(self.anchor).write_bytes(a)
        self.step('claim','claimed_review')  # Expected limitation, not accepted production protection.


if __name__=='__main__':
    unittest.main()
