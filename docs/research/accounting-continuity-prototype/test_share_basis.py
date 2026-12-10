import copy
import unittest
from share_basis import review_eps, review_outstanding


class Basis(unittest.TestCase):
    def setUp(self):
        common = dict(dataset='synthetic', issuer='I', lineage='L', perimeter='P', shareClass='ordinary-A', start='2025-01-01', end='2025-12-31', filing='F', filed='2026-03-01', basis='as_reported', epsKind='basic', adjustmentRequested=False, precision='exact', scale='1')
        self.n = common | dict(concept='ordinary_profit_attributable', unit='EUR', value='150')
        self.d = common | dict(concept='weighted_average_basic_shares', unit='shares', value='100')
        self.s = dict(dataset='synthetic', issuer='I', shareClass='ordinary-A', filing='F', asOf='2025-12-31', filed='2026-03-01', precision='exact', unit='shares', scale='1', issued=120, treasury=10)
        self.cutoff = '2026-03-02'

    def check(self, reason='matched', **kwargs):
        before = copy.deepcopy((self.n, self.d))
        r = review_eps(self.n, self.d, self.cutoff)
        self.assertEqual(r['reason'], reason)
        self.assertEqual(r['decision'], 'synthetic_review_candidate' if reason=='matched' else 'hold')
        for k in ('productionAuthorized','adjustmentAuthorized','valuationAuthorized'):
            self.assertIs(r[k], False)
        self.assertEqual(before, (self.n,self.d))
        if reason!='matched': self.assertNotIn('quotient',r)
        for k,v in kwargs.items(): self.assertEqual(r[k],v)

    def test_basic(self): self.check(quotient={'numerator':'3','denominator':'2','unit':'EUR/share'})
    def test_fractional(self): self.d['value']='2.5'; self.n['value']='1'; self.check(quotient={'numerator':'2','denominator':'5','unit':'EUR/share'})
    def test_loss_basic(self): self.n['value']='-150'; self.check(quotient={'numerator':'-3','denominator':'2','unit':'EUR/share'})
    def test_zero_profit(self): self.n['value']='0'; self.check(quotient={'numerator':'0','denominator':'1','unit':'EUR/share'})
    def test_issued_not_weighted(self): self.d['concept']='issued_shares'; self.check('wrong_numerator_or_denominator')
    def test_outstanding_not_weighted(self): self.d['concept']='outstanding_shares'; self.check('wrong_numerator_or_denominator')
    def test_treasury_not_weighted(self): self.d['concept']='treasury_shares'; self.check('wrong_numerator_or_denominator')
    def test_group_profit_not_attributable(self): self.n['concept']='group_profit'; self.check('wrong_numerator_or_denominator')
    def test_wrong_class(self): self.d['shareClass']='ordinary-B'; self.check('identity_or_basis_mismatch')
    def test_wrong_lineage(self): self.d['lineage']='L2'; self.check('identity_or_basis_mismatch')
    def test_wrong_filing(self): self.d['filing']='F2'; self.check('identity_or_basis_mismatch')
    def test_wrong_period(self): self.d['start']='2025-02-01'; self.check('identity_or_basis_mismatch')
    def test_future_filing(self): self.n['filed']=self.d['filed']='2026-03-03'; self.check('invalid_period_or_cutoff')
    def test_rounded(self): self.d['precision']='rounded'; self.check('rounded_or_scaled_fact')
    def test_scaled(self): self.d['scale']='1000000'; self.check('rounded_or_scaled_fact')
    def test_adjustment(self): self.n['adjustmentRequested']=True; self.check('adjustment_not_permitted')
    def test_represented(self): self.n['basis']=self.d['basis']='issuer_represented'; self.check()
    def test_basis_mismatch(self): self.d['basis']='issuer_represented'; self.check('identity_or_basis_mismatch')
    def test_wrong_units(self): self.d['unit']='EUR'; self.check('wrong_unit')
    def test_nonpositive(self): self.d['value']='0'; self.check('nonpositive_denominator')
    def test_float(self): self.n['value']=1.2; self.check('malformed_input')
    def test_live(self): self.n['dataset']='actual'; self.check('non_synthetic')
    def test_diluted(self):
        self.n['epsKind']=self.d['epsKind']='diluted'; self.n['concept']='diluted_profit_attributable'; self.d['concept']='weighted_average_diluted_shares'; self.check()
    def test_diluted_loss(self):
        self.n['epsKind']=self.d['epsKind']='diluted'; self.n['concept']='diluted_profit_attributable'; self.d['concept']='weighted_average_diluted_shares'; self.n['value']='-1'; self.check('loss_dilution_requires_review')
    def test_outstanding(self):
        r=review_outstanding(self.s,self.cutoff); self.assertEqual(r['outstanding'],110); self.assertIs(r['eligibleAsEpsDenominator'],False); self.assertIs(r['valuationAuthorized'],False)
    def test_treasury_release(self):
        self.s['treasury']=0; self.assertEqual(review_outstanding(self.s,self.cutoff)['outstanding'],120)
    def test_invalid_treasury(self):
        self.s['treasury']=121; self.assertEqual(review_outstanding(self.s,self.cutoff)['reason'],'invalid_share_counts')
    def test_missing_treasury(self):
        del self.s['treasury']; self.assertEqual(review_outstanding(self.s,self.cutoff)['reason'],'malformed_input')
    def test_boolean_shares(self):
        self.s['issued']=True; self.assertEqual(review_outstanding(self.s,self.cutoff)['reason'],'invalid_share_counts')
    def test_outstanding_future(self):
        self.s['filed']='2026-03-03'; self.assertEqual(review_outstanding(self.s,self.cutoff)['reason'],'invalid_period_or_cutoff')
