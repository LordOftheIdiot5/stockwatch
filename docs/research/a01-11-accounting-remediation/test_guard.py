import copy
import unittest
from guard import review,digest

class Guard(unittest.TestCase):
    def setUp(self):
        self.f=dict(dataset='synthetic',issuer='I',lineage='L',perimeter='P',standard='IFRS',currency='EUR',scope='consolidated',operations='continuing',actuality='actual',concept='revenue',unit='EUR',start='2024-01-01',end='2024-12-31',periodType='annual',calendar='calendar-year',filing='F',filed='2026-03-01',authorized='2026-02-28',acquired='2026-03-01',vintage='V',basis='as_reported',eventIds=[],precision='exact',scale='1',value='100',shareClass='ordinary',epsKind=None,continuingControl=None)
        a=self.f; b=a|dict(start='2025-01-01',end='2025-12-31')
        self.facts=[a,b,a|dict(concept='operating_profit'),b|dict(concept='operating_profit')]
        self.c=dict(dataset='synthetic',issuer='I',lineage='L',perimeter='P',status='reviewed-complete',start='2024-01-01',end='2026-02-28',reviewed='2026-03-01',events=[])
        self.mode='annual'; self.cutoff='2026-03-02'
    def check(self,expected='matched',pin=None):
        before=copy.deepcopy((self.facts,self.c))
        r=review(self.facts,self.c,digest(self.c) if pin is None else pin,self.cutoff,self.mode)
        self.assertEqual(r['reason'],expected); self.assertEqual(r['decision'],'synthetic_review_candidate' if expected=='matched' else 'hold')
        self.assertEqual(before,(self.facts,self.c))
        for k in ('productionAuthorized','adjustmentAuthorized','valuationAuthorized'): self.assertIs(r[k],False)
    def eps(self,diluted=False):
        k='diluted' if diluted else 'basic'; self.mode=k+'_eps'
        n=self.f|dict(concept='diluted_profit_attributable' if diluted else 'ordinary_profit_attributable',epsKind=k,continuingControl='10' if diluted else None)
        self.facts=[n,n|dict(concept='weighted_average_'+k+'_shares',unit='shares')]
    def ttm(self):
        self.mode='ttm_flows'; self.facts=[self.f|dict(periodType='quarter',start=a,end=b) for a,b in [('2025-01-01','2025-03-31'),('2025-04-01','2025-06-30'),('2025-07-01','2025-09-30'),('2025-10-01','2025-12-31')]]
    def test_annual(self): self.check()
    def test_actual_dataset(self): self.facts[0]['dataset']='actual'; self.check('closed_synthetic_schema')
    def test_extra_metadata(self): self.facts[0]['actualSource']='real'; self.check('closed_synthetic_schema')
    def test_pro_forma(self): self.facts[1]['actuality']='pro-forma'; self.check('reporting_basis')
    def test_standard(self): self.facts[1]['standard']='US GAAP'; self.check('reporting_basis')
    def test_currency(self): self.facts[1]['currency']='ZZZ'; self.check('reporting_basis')
    def test_operations(self): self.facts[1]['operations']='total'; self.check('incompatible_reporting_basis')
    def test_scope(self): self.facts[1]['scope']='standalone'; self.check('reporting_basis')
    def test_perimeter(self): self.facts[1]['perimeter']='Q'; self.check('incompatible_reporting_basis')
    def test_restatement(self): self.facts[1]['basis']='issuer_represented'; self.check('incompatible_reporting_basis')
    def test_event_basis(self): self.facts[1]['eventIds']=['x']; self.check('incompatible_reporting_basis')
    def test_unverified_event_basis(self):
        for f in self.facts: f['eventIds']=['x']
        self.check('unverified_event_basis')
    def test_nonmonetary(self):
        for f in self.facts: f['unit']='shares'
        self.check('flow_unit_or_basis')
    def test_pin(self): self.check('coverage_pin','0'*64)
    def test_partial(self): self.c['status']='partial'; self.check('coverage_pin')
    def test_stale(self): self.c['reviewed']='2026-02-28'; self.check('coverage_window')
    def test_missing_post_period_coverage(self): self.c['end']='2025-12-31'; self.check('coverage_window')
    def test_future_acquisition(self): self.facts[1]['acquired']='2026-03-03'; self.check('chronology')
    def test_annual_event(self): self.c['events']=[dict(id='x',type='acquisition',status='effective',effective='2025-07-01',known='2025-07-01')]; self.check('event_requires_separate_review')
    def test_pending(self): self.c['events']=[dict(id='x',type='split',status='proposed',effective=None,known='2026-01-01')]; self.check('unresolved_event')
    def test_eps(self): self.eps(); self.check()
    def test_post_period_eps(self): self.eps(); self.c['events']=[dict(id='x',type='split',status='effective',effective='2026-02-01',known='2026-01-15')]; self.check('event_requires_separate_review')
    def test_eps_wrong_denominator(self): self.eps(); self.facts[1]['concept']='issued_shares'; self.check('eps_denominator_or_concept')
    def test_eps_filing(self): self.eps(); self.facts[1]['filing']='G'; self.check('eps_period_or_basis')
    def test_eps_zero(self): self.eps(); self.facts[1]['value']='0'; self.check('eps_denominator_or_concept')
    def test_diluted_control(self): self.eps(True); self.facts[0]['continuingControl']=self.facts[1]['continuingControl']='-10'; self.check('dilution_control')
    def test_diluted_instruments(self): self.eps(True); self.check('dilution_instruments_required')
    def test_ttm(self): self.ttm(); self.check()
    def test_ttm_gap(self): self.ttm(); self.facts[1]['start']='2025-04-02'; self.check('ttm_period_or_concept')
    def test_ttm_ytd(self): self.ttm(); self.facts[1]['periodType']='YTD'; self.check('ttm_period_or_concept')
    def test_ttm_vintage(self): self.ttm(); self.facts[1]['vintage']='W'; self.check('filing_vintage')
    def test_ttm_perimeter(self): self.ttm(); self.facts[1]['lineage']='Q'; self.check('incompatible_reporting_basis')
