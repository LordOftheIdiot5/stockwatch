import copy, unittest
from integrity import reconcile

def fixture():
    ctx=dict(entity='test-LEI',concept='ifrs:Revenue',currency='DKK',period='2025-01-01/2026-01-01',scope='consolidated',basis='actual',dimensions={})
    return [dict(lexical='11965',scale=3,sign='+',decimals=-3,context=copy.deepcopy(ctx)),dict(value='11965000',decimals=-3,context=copy.deepcopy(ctx)),dict(value='11965000',context=copy.deepcopy(ctx)),dict(display='11965',displayScale=3,context=copy.deepcopy(ctx))]

class TestIntegrity(unittest.TestCase):
    def check(self,change,reason):
        args=fixture(); change(args); self.assertEqual(reconcile(*args)['reason'],reason)
    def test_valid(self): self.check(lambda a:None,'amounts_consistent_context_attestation_pending')
    def test_wrong_ix_scale(self): self.check(lambda a:a[0].update(scale=6),'normalization_mismatch')
    def test_duplicate_normalization_scale(self): self.check(lambda a:a[1].update(value='11965000000'),'normalization_mismatch')
    def test_duplicate_retention_scale(self): self.check(lambda a:a[2].update(value='11965000000'),'retention_mismatch')
    def test_wrong_upstream_scale(self):
        def change(a):
            a[0]['scale']=6; a[1]['value']=a[2]['value']='11965000000'
        self.check(change,'statement_mismatch_or_rounding_boundary')
    def test_currency(self): self.check(lambda a:a[1]['context'].update(currency='EUR'),'incompatible_context')
    def test_missing_unit(self): self.check(lambda a:a[1]['context'].pop('currency'),'malformed_or_missing_evidence')
    def test_parent_scope(self): self.check(lambda a:a[2]['context'].update(scope='parent'),'incompatible_context')
    def test_continuing_scope(self): self.check(lambda a:a[2]['context'].update(scope='continuing'),'incompatible_context')
    def test_period(self): self.check(lambda a:a[2]['context'].update(period='2024-01-01/2025-01-01'),'incompatible_context')
    def test_dimensions(self): self.check(lambda a:a[2]['context'].update(dimensions={'segment':'X'}),'incompatible_context')
    def test_restated(self): self.check(lambda a:a[2]['context'].update(basis='restated'),'incompatible_context')
    def test_concept(self): self.check(lambda a:a[2]['context'].update(concept='ifrs:RevenueFromContractsWithCustomers'),'incompatible_context')
    def test_decimals_not_scale(self): self.check(lambda a:a[1].update(decimals=-6),'precision_mismatch')
    def test_missing_decimals(self): self.check(lambda a:a[1].pop('decimals'),'malformed_or_missing_evidence')
    def test_bad_numeric(self): self.check(lambda a:a[2].update(value='NaN'),'malformed_or_missing_evidence')
    def test_bad_sign(self): self.check(lambda a:a[0].update(sign='?'),'malformed_or_missing_evidence')
    def test_rounding_boundary(self): self.check(lambda a:a[3].update(display='11964.5'),'statement_mismatch_or_rounding_boundary')
    def test_rounded_display(self):
        self.check(lambda a:a[3].update(display='12',displayScale=6),'amounts_consistent_context_attestation_pending')
    def test_no_authorization(self):
        r=reconcile(*fixture()); self.assertEqual(r['decision'],'hold'); self.assertFalse(r['correctionAuthorized']); self.assertFalse(r['productionAuthorized']); self.assertFalse(r['valuationAuthorized'])
if __name__=='__main__': unittest.main()
