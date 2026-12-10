import hashlib
import os
from pathlib import Path
import unittest
from evidence_coverage import review_coverage, PACKET_SHA256

PACKET = Path(os.environ['NORDL_CONTINUITY_PACKET']).read_bytes()


class Coverage(unittest.TestCase):
    def review(self, listing='registry:XSTO:BBG000DQ7TV2', mic='XSTO', start='2026-01-01', end='2026-12-10', cutoff='2026-12-10', packet=PACKET):
        result = review_coverage(packet, listing, mic, start, end, cutoff)
        self.assertEqual(result['decision'], 'hold')
        for k in ('coverageComplete', 'comparableProductionAuthorized', 'adjustmentAuthorized', 'valuationAuthorized'):
            self.assertIs(result[k], False)
        return result

    def test_exact_packet(self): self.assertEqual(hashlib.sha256(PACKET).hexdigest(), PACKET_SHA256)
    def test_nobia_separate_milestones(self):
        self.assertEqual([e['milestone'] for e in self.review()['events']], ['exRights', 'firstAdjustedSession'])
    def test_nobia_restatement(self): self.assertIn('reported_eps_restatement_do_not_reapply', self.review()['notes'])
    def test_sleep_closing_not_admission(self):
        r = self.review('registry:XSTO:BBG0118K5KK1')
        self.assertEqual([(e['milestone'], e['date']) for e in r['events']], [('closingDate', '2026-11-20')])
        self.assertIn('rename_proposal_date_label_disputed', r['notes'])
    def test_sleep_lineage(self): self.assertIn('accounting_acquirer_lineage_review_required', self.review('registry:XSTO:BBG0118K5KK1')['notes'])
    def test_bong_unverified_identity(self): self.assertIn('ordinary_identity_not_fully_verified', self.review('registry:XSTO:BBG000BQG7Y9')['notes'])
    def test_caven_separate_milestones(self):
        r = self.review('registry:XOSL:BBG01N74YYH2', 'XOSL')
        self.assertEqual([e['milestone'] for e in r['events']], ['registrationDate', 'issueDate'])
        self.assertIn('rounded_weighted_share_count_not_exact_denominator', r['notes'])
        self.assertIn('reporting_and_listing_currency_differ', r['notes'])
    def test_unknown_listing(self): self.assertEqual(self.review('unknown')['reason'], 'no_exact_listing_evidence')
    def test_symbol_not_identity(self): self.assertEqual(self.review('NOBI')['reason'], 'no_exact_listing_evidence')
    def test_wrong_venue(self): self.assertEqual(self.review(mic='XOSL')['reason'], 'no_exact_listing_evidence')
    def test_before_review(self): self.assertEqual(self.review(end='2026-12-09', cutoff='2026-12-09')['reason'], 'packet_not_available_at_cutoff')
    def test_future_period(self): self.assertEqual(self.review(end='2026-12-11')['reason'], 'invalid_review_interval')
    def test_mutated_bytes(self): self.assertEqual(self.review(packet=PACKET+b' ')['reason'], 'packet_identity_mismatch')
    def test_incorrect_date(self): self.assertEqual(self.review(start='2026-02-30')['reason'], 'invalid_input')
    def test_outside_interval_not_clearance(self):
        r = self.review(start='2026-04-01', end='2026-04-30')
        self.assertEqual([e['relation'] for e in r['events']], ['before', 'after'])
        self.assertEqual(r['reason'], 'partial_evidence_requires_review')
    def test_sources_preserved(self): self.assertEqual([len(e['sources']) for e in self.review()['events']], [5, 3])
