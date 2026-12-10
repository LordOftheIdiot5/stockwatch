import copy
import unittest
from annual_comparison import review_performance


class Annual(unittest.TestCase):
    def setUp(self):
        common = dict(dataset='synthetic', issuer='I', lineage='L', perimeter='P', unit='EUR', standard='IFRS', basis='reported', calendar='calendar-year', vintage='V', periodType='annual', filed='2026-03-01', filing='F', scope='consolidated', precision='exact', scale='1')
        self.a = common | dict(start='2024-01-01', end='2024-12-31', concept='revenue', value='100')
        self.b = self.a | dict(start='2025-01-01', end='2025-12-31', value='160')
        self.c = self.a | dict(concept='operating_profit', value='10')
        self.d = self.b | dict(concept='operating_profit', value='24')
        self.coverage = dict(dataset='synthetic', issuer='I', status='reviewed-complete', events=[], **{'from':'2024-01-01','through':'2025-12-31','reviewed':'2026-03-01'})
        self.cutoff = '2026-03-02'

    def check(self, reason='matched'):
        args = (self.a,self.b,self.c,self.d,self.coverage,self.cutoff)
        before = copy.deepcopy(args)
        r = review_performance(*args)
        self.assertEqual(r['reason'], reason)
        self.assertEqual(r['decision'], 'synthetic_review_candidate' if reason=='matched' else 'hold')
        self.assertIsNone(r['organicGrowth'])
        for k in ('productionAuthorized','adjustmentAuthorized','valuationAuthorized'):
            self.assertIs(r[k],False)
        self.assertEqual(args,before)
        if reason != 'matched': self.assertNotIn('reportedRevenueGrowthPercent',r)
        return r

    def test_growth(self): self.assertEqual(self.check()['reportedRevenueGrowthPercent'],dict(numerator='60',denominator='1'))
    def test_margin(self): self.assertEqual(self.check()['operatingMarginChangeBasisPoints'],dict(numerator='500',denominator='1'))
    def test_loss(self):
        self.d['value']='-8'; self.assertEqual(self.check()['newOperatingMarginPercent'],dict(numerator='-5',denominator='1'))
    def test_fraction(self):
        self.a['value']='3'; self.b['value']='4'; self.assertEqual(self.check()['reportedRevenueGrowthPercent'],dict(numerator='100',denominator='3'))
    def test_live(self): self.b['dataset']='actual'; self.check('non_synthetic')
    def test_acquisition(self): self.b['perimeter']='Q'; self.check('identity_or_basis_changed')
    def test_reverse_acquisition(self): self.b['lineage']='Q'; self.check('identity_or_basis_changed')
    def test_event(self):
        self.coverage['events']=[dict(id='acq',known='2025-05-01',date='2025-05-01',status='effective')]; self.check('event_requires_separate_continuity_review')
    def test_partial(self): self.coverage['status']='partial'; self.check('unverified_coverage')
    def test_unit(self): self.c['unit']=self.d['unit']='NOK'; self.check('cross_fact_identity_mismatch')
    def test_wrong_profit(self): self.c['concept']=self.d['concept']='net_income'; self.check('wrong_concept')
    def test_different_filing(self): self.b['filing']=self.d['filing']='G'; self.check('different_filing')
    def test_cross_fact_filing(self): self.d['filing']='G'; self.check('cross_fact_identity_mismatch')
    def test_scope(self):
        for f in (self.a,self.b,self.c,self.d): f['scope']='standalone'
        self.check('unsupported_scope_or_precision')
    def test_rounded(self): self.d['precision']='rounded'; self.check('unsupported_scope_or_precision')
    def test_scale(self): self.d['scale']='1000000'; self.check('unsupported_scope_or_precision')
    def test_zero_revenue(self): self.a['value']='0'; self.check('nonpositive_revenue')
    def test_negative_revenue(self): self.b['value']='-5'; self.check('nonpositive_revenue')
    def test_float(self): self.b['value']=1.1; self.check('malformed_input')
    def test_future(self): self.b['filed']='2026-03-03'; self.check('invalid_period_or_cutoff')
    def test_period_gap(self): self.b['start']='2025-01-02'; self.check('noncontiguous_periods')
    def test_basis_mismatch(self): self.b['basis']='issuer-represented'; self.check('identity_or_basis_changed')
    def test_no_organic_inference(self): self.assertIsNone(self.check()['organicGrowth'])
    def test_missing_filing(self): del self.a['filing']; self.check('cross_fact_identity_mismatch')
