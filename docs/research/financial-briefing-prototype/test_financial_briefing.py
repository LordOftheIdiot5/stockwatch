import hashlib
from pathlib import Path
import unittest
from financial_briefing import build, render, STAGE, DAY, SEC_PIN, BRREG_PIN

ROOT = Path(__file__).resolve().parents[3]
SEC = (ROOT / 'data/sec-companyfacts/index.json').read_bytes()
BRREG = (ROOT / 'docs/research/snapshots/brreg-2026-12-09-index.json').read_bytes()


class Briefing(unittest.TestCase):
    def test_pins(self):
        self.assertEqual(hashlib.sha256(SEC).hexdigest(), SEC_PIN)
        self.assertEqual(hashlib.sha256(BRREG).hexdigest(), BRREG_PIN)
    def test_actual_counts(self):
        r = build(SEC, BRREG, DAY)
        self.assertEqual(r['status'], 'review_candidate')
        self.assertEqual(r['stage'], STAGE)
        s, b = r['sources']['SEC'], r['sources']['BRREG']
        self.assertEqual((s['issuers'], s['listingReferences'], s['retainedObservations']), (56,56,33341))
        self.assertEqual((b['issuers'], b['accounts'], b['observations'], b['missing']), (25,150,1041,9))
    def test_source_dates(self):
        r = build(SEC, BRREG, DAY)
        self.assertEqual(r['sources']['SEC']['lastAttempt'], '2026-12-10T00:15:49Z')
        self.assertEqual(r['sources']['BRREG']['retrievedDate'], '2026-12-09')
    def test_no_cross_source_union(self): self.assertIsNone(build(SEC, BRREG, DAY)['combinedIssuerCount'])
    def test_no_change_inferred(self):
        r = build(SEC, BRREG, DAY)
        self.assertIsNone(r['dailyChange']); self.assertIsNone(r['weeklyChange'])
    def test_no_financial_inference(self):
        r = build(SEC, BRREG, DAY)
        self.assertIsNone(r['valuation']); self.assertIsNone(r['organicGrowth'])
    def test_authority(self):
        r = build(SEC, BRREG, DAY)
        self.assertIs(r['productionAuthorized'], False); self.assertIs(r['publicationAuthorized'], False)
    def test_mutated_sec(self):
        r = build(SEC+b' ', BRREG, DAY)
        self.assertEqual(r['status'], 'hold'); self.assertEqual(r['sources']['SEC'], {'status':'unavailable'})
        self.assertEqual(r['sources']['BRREG']['observations'],1041)
    def test_mutated_brreg(self):
        r = build(SEC, BRREG+b' ', DAY)
        self.assertEqual(r['status'], 'hold'); self.assertEqual(r['sources']['BRREG'], {'status':'unavailable'})
        self.assertEqual(r['sources']['SEC']['retainedObservations'],33341)
    def test_missing_inputs(self):
        r = build(None, None, DAY)
        self.assertEqual(r['status'],'hold'); self.assertEqual(r['sources'], {k:{'status':'unavailable'} for k in ('SEC','BRREG')})
    def test_not_historical_replay(self):
        r=build(SEC,BRREG,'2026-12-09'); self.assertEqual(r['reason'],'unsupported_review_date'); self.assertEqual(r['sources'],{})
    def test_not_future_report(self): self.assertEqual(build(SEC,BRREG,'2026-12-11')['reason'],'unsupported_review_date')
    def test_repeat_deterministic(self):
        self.assertEqual(build(SEC,BRREG,DAY),build(SEC,BRREG,DAY)); self.assertEqual(render(SEC,BRREG,DAY),render(SEC,BRREG,DAY))
    def test_render_scope(self):
        html=render(SEC,BRREG,DAY)
        for s in ('33341','1041','Not approved for publication','weekly changes unavailable'):
            self.assertIn(s,html)
    def test_render_withholds_invalid(self):
        html=render(SEC+b' ',BRREG,DAY); self.assertNotIn('33341',html); self.assertIn('counts withheld',html)
    def test_render_escape(self): self.assertNotIn('<script>',render(SEC,BRREG,'<script>'))


if __name__ == '__main__': unittest.main()
