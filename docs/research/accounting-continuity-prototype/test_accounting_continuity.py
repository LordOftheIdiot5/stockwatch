import copy
import unittest
from accounting_continuity import review_pair


class Continuity(unittest.TestCase):
    def setUp(self):
        self.old = dict(dataset='synthetic', issuer='issuer:1', lineage='L1', perimeter='P1', concept='Revenue', unit='USD', standard='IFRS', basis='reported', calendar='calendar-year', vintage='filing:1', periodType='annual', start='2024-01-01', end='2024-12-31', filed='2026-03-01')
        self.new = self.old | dict(start='2025-01-01', end='2025-12-31')
        self.coverage = dict(dataset='synthetic', issuer='issuer:1', status='reviewed-complete', **{'from':'2024-01-01','through':'2025-12-31','reviewed':'2026-03-01','events':[]})
        self.cutoff = '2026-03-02'

    def check(self, reason='matched'):
        before = copy.deepcopy((self.old, self.new, self.coverage))
        result = review_pair(self.old, self.new, self.coverage, self.cutoff)
        self.assertEqual(result['reason'], reason)
        self.assertEqual(result['decision'], 'synthetic_review_candidate' if reason == 'matched' else 'hold')
        for key in ('comparableProductionAuthorized','adjustmentAuthorized','valuationAuthorized'):
            self.assertIs(result[key], False)
        self.assertEqual(before, (self.old, self.new, self.coverage))

    def test_match(self): self.check()
    def test_live_rejected(self): self.new['dataset']='live'; self.check('non_synthetic')
    def test_reverse_acquisition(self): self.new['lineage']='L2'; self.check('identity_or_basis_changed')
    def test_perimeter(self): self.new['perimeter']='P2'; self.check('identity_or_basis_changed')
    def test_currency(self): self.new['unit']='EUR'; self.check('identity_or_basis_changed')
    def test_vintage(self): self.new['vintage']='filing:2'; self.check('identity_or_basis_changed')
    def test_eps_basis(self): self.old['concept']=self.new['concept']='EPS'; self.new['basis']='adjusted'; self.check('unsupported_basis_or_period')
    def test_missing_lineage(self): del self.new['lineage']; self.check('missing_identity_or_basis')
    def test_future_filing(self): self.new['filed']='2026-04-01'; self.check('invalid_period_or_cutoff')
    def test_overlap(self): self.new['start']='2024-12-31'; self.check('noncontiguous_periods')
    def test_gap(self): self.new['start']='2025-01-02'; self.check('noncontiguous_periods')
    def test_ytd(self): self.new['periodType']='YTD'; self.check('unsupported_basis_or_period')
    def test_unknown_coverage(self): self.coverage['status']='partial'; self.check('unverified_coverage')
    def test_short_coverage(self): self.coverage['from']='2024-02-01'; self.check('unverified_coverage_interval')
    def test_wrong_issuer_coverage(self): self.coverage['issuer']='issuer:2'; self.check('unverified_coverage')
    def test_event(self): self.coverage['events']=[dict(id='rights',known='2025-06-01',date='2025-06-03',status='effective')]; self.check('event_requires_separate_continuity_review')
    def test_proposal(self): self.coverage['events']=[dict(id='split',known='2025-06-01',date=None,status='proposed')]; self.check('unresolved_event')
    def test_future_event_knowledge(self): self.coverage['events']=[dict(id='split',known='2026-04-01',date='2025-06-03',status='effective')]; self.check('event_after_cutoff')
    def test_duplicate_event(self):
        e=dict(id='old',known='2023-06-01',date='2023-06-03',status='effective')
        self.coverage['events']=[e,e]; self.check('invalid_event_identity')
    def test_old_event(self): self.coverage['events']=[dict(id='old',known='2023-06-01',date='2023-06-03',status='effective')]; self.check()
    def test_malformed_date(self): self.new['filed']='2026-02-30'; self.check('malformed_input')
    def test_non_list(self): self.coverage['events']={}; self.check('invalid_events')
    def test_future_review(self): self.coverage['reviewed']='2026-04-01'; self.check('unverified_coverage_interval')
    def test_null(self): self.new=None; self.check('non_synthetic')
