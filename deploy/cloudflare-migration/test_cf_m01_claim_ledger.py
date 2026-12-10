import concurrent.futures
import sqlite3
import tempfile
import unittest
from pathlib import Path
from cf_m01_claim_ledger import review_claim, initialize_review_ledger


class Claims(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.path = Path(self.tmp.name) / 'claims.db'
        initialize_review_ledger(self.path)
        self.args = dict(repository_id=1345480681, workflow_id=341638522,
                         run_id=42, attempt=1, consumer='production-health',
                         head_sha='a'*40, evidence_sha256='b'*64)

    def claim(self, **changes):
        r = review_claim(self.path, **(self.args | changes))
        self.assertIs(r['authorizesExecution'], False)
        return r['decision']

    def test_persistent_duplicate(self):
        self.assertEqual(self.claim(), 'new_review_claim')
        self.assertEqual(self.claim(), 'duplicate_review_claim')

    def test_changed_evidence(self):
        self.claim()
        self.assertEqual(self.claim(evidence_sha256='c'*64), 'conflicting_claim_hold')
        self.assertEqual(self.claim(), 'duplicate_review_claim')

    def test_rerun(self):
        self.claim()
        self.assertEqual(self.claim(attempt=2), 'conflicting_claim_hold')

    def test_stale_attempt(self):
        self.claim(attempt=2)
        self.assertEqual(self.claim(), 'conflicting_claim_hold')

    def test_changed_head(self):
        self.claim()
        self.assertEqual(self.claim(head_sha='d'*40), 'conflicting_claim_hold')

    def test_different_run(self):
        self.claim()
        self.assertEqual(self.claim(run_id=43), 'new_review_claim')

    def test_wrong_repository(self):
        self.assertEqual(self.claim(repository_id=1), 'invalid_identity')
        self.assertEqual(self.claim(), 'new_review_claim')

    def test_wrong_workflow(self):
        self.assertEqual(self.claim(workflow_id=341635782), 'invalid_identity')

    def test_unknown_consumer(self):
        self.assertEqual(self.claim(consumer='unknown'), 'invalid_identity')

    def test_invalid_numbers(self):
        for n in (True, 0, -1, 2**53, '42'):
            with self.subTest(n=n):
                self.assertEqual(self.claim(run_id=n), 'invalid_identity')

    def test_invalid_digests(self):
        for patch in ({'head_sha':'0'*40}, {'head_sha':'A'*40},
                      {'evidence_sha256':'0'*64}, {'evidence_sha256':'b'*63}):
            with self.subTest(patch=patch):
                self.assertEqual(self.claim(**patch), 'invalid_identity')

    def test_concurrent_duplicate(self):
        with concurrent.futures.ThreadPoolExecutor(max_workers=8) as pool:
            decisions = list(pool.map(lambda _: self.claim(), range(16)))
        self.assertEqual(decisions.count('new_review_claim'), 1)
        self.assertEqual(decisions.count('duplicate_review_claim'), 15)

    def test_concurrent_conflict(self):
        with concurrent.futures.ThreadPoolExecutor(max_workers=2) as pool:
            results = list(pool.map(lambda a: self.claim(attempt=a), (1, 2)))
        self.assertCountEqual(results, ['new_review_claim', 'conflicting_claim_hold'])

    def test_corrupt_database(self):
        self.path.write_bytes(b'not sqlite')
        self.assertEqual(self.claim(), 'ledger_unavailable_hold')

    def test_unavailable_path(self):
        self.path = self.path / 'absent' / 'claims.db'
        self.assertEqual(self.claim(), 'ledger_unavailable_hold')

    def test_deleted_ledger_is_not_recreated(self):
        self.claim()
        self.path.unlink()
        self.assertEqual(self.claim(), 'ledger_unavailable_hold')
        self.assertFalse(self.path.exists())

    def test_existing_ledger_cannot_be_reinitialized(self):
        self.claim()
        with self.assertRaises(FileExistsError):
            initialize_review_ledger(self.path)
        self.assertEqual(self.claim(), 'duplicate_review_claim')

    def test_interrupted_transaction_rolled_back(self):
        self.claim()
        with sqlite3.connect(self.path) as db:
            db.execute('BEGIN IMMEDIATE')
            db.execute('UPDATE review_claims SET attempt=7')
            db.rollback()
        self.assertEqual(self.claim(), 'duplicate_review_claim')


if __name__ == '__main__':
    unittest.main()
