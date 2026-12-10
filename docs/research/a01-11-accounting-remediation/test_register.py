import json
import os
from pathlib import Path
import tempfile
import unittest
from register import build,PINS,blob

ROOT=Path(os.environ['NORDL_BENCHMARK_ROOT'])
INTAKE=Path(__file__).with_name('intake.tsv').read_bytes()

class Register(unittest.TestCase):
    @classmethod
    def setUpClass(cls): cls.r=build(ROOT,INTAKE)
    def test_cohorts(self):
        rows=self.r['rows']; self.assertEqual(len({r['listingId'] for r in rows}),521)
        self.assertEqual(sum(r['cohort']=='original' for r in rows),500)
        self.assertEqual(sum(r['cohort']=='expansion' for r in rows),21)
    def test_evidence_counts(self):
        rows=self.r['rows']; self.assertEqual(sum(r['evidenceStatus']=='partial_event_evidence' for r in rows),34)
        self.assertEqual(sum(r['cohort']=='original' and r['evidenceStatus']=='partial_event_evidence' for r in rows),24)
        self.assertEqual(len(self.r['events']),31)
    def test_no_complete(self): self.assertTrue(all(r['completeInterval'] is None and r['checkedSourceWindow'] is None for r in self.r['rows']))
    def test_authority(self): self.assertTrue(all(v is False for v in self.r['authorization'].values())); self.assertTrue(all(e[k] is False for e in self.r['events'] for k in self.r['authorization']))
    def test_overlay(self):
        row=next(r for r in self.r['rows'] if r['listingId']=='registry:XOSL:BBG00Z5NB325'); self.assertEqual((row['registryMic'],row['reviewedOverlayMic'],row['overlayIsin']),('XOSL','MERK','NO0010927288'))
    def test_approved_not_effective(self):
        es=[e for e in self.r['events'] if e['listingId'].startswith('grid:XZAG:')]; self.assertEqual(len(es),3); self.assertTrue(all(e['status']=='approved_implementation_pending' and e['postIsin'] is None and e['milestone']=='approval' for e in es))
    def test_bad_input_blob(self):
        with tempfile.TemporaryDirectory() as t:
            for p in PINS:
                out=Path(t)/p; out.parent.mkdir(parents=True,exist_ok=True); out.write_bytes((ROOT/p).read_bytes())
            p=Path(t)/next(iter(PINS)); p.write_bytes(p.read_bytes()+b' ')
            with self.assertRaisesRegex(ValueError,'blob mismatch'): build(t,INTAKE)
    def test_unknown_listing(self):
        with self.assertRaisesRegex(ValueError,'intake row'): build(ROOT,INTAKE.replace(b'registry:XSTO:BBG00F5R5G37',b'unknown',1))
    def test_duplicate_event(self):
        with self.assertRaisesRegex(ValueError,'intake row'): build(ROOT,INTAKE+INTAKE.splitlines(keepends=True)[1])
    def test_reproducible(self): self.assertEqual(self.r,build(ROOT,INTAKE)); self.assertEqual(self.r['intakeGitBlob'],blob(INTAKE))
