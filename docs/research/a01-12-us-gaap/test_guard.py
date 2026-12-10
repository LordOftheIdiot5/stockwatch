import json, unittest
from guard import blob,load,flow,debt,pick,ttm_readiness
C='0001045810'; A='0001045810-26-000101'; CUT='2026-12-10T17:00:00Z'
Q=['2026-07-27','2026-10-25']; Y=['2026-01-26','2026-10-25']
def row(tag,value,start,end,unit='USD'):
    return dict(tag=tag,unit=unit,start=start,end=end,filed='2026-12-09',accession=A,form='10-Q',value=value,sourceUrl='https://www.sec.gov/Archives/edgar/data/1045810/000104581026000101/'+A+'-index.htm')
def fixture():
    rows=[row('Revenues',115844000000,*Q),row('OperatingIncomeLoss',77520000000,*Q),row('NetCashProvidedByUsedInOperatingActivities',122675000000,*Y),row('LongTermDebtCurrent',0,None,Q[1]),row('LongTermDebtNoncurrent',32371000000,None,Q[1])]
    return dict(cik=C,taxonomy='us-gaap',lastSuccess='2026-12-10T00:15:49Z',notice='synthetic reduced fixture from selected values',records={'|'.join([r['tag'],r['unit'],r['start'] or '',r['end'],A]):r for r in rows})
def parse(d):
    b=json.dumps(d).encode();return load(b,blob(b),C,CUT)
class Tests(unittest.TestCase):
    def test_margin(self): self.assertEqual(flow(parse(fixture()),A,*Q)['values']['marginPct'],'1938000/28961')
    def test_capex_missing(self): self.assertIsNone(flow(parse(fixture()),A,*Y)['values']['simpleFCF'])
    def test_ocf_not_quarter(self): self.assertIsNone(flow(parse(fixture()),A,*Q)['values']['ocf'])
    def test_zero_debt(self): self.assertEqual(debt(parse(fixture()),A,Q[1])['longTermDebtComponents'],32371000000)
    def test_missing_debt(self):
        d=fixture(); del d['records']['LongTermDebtCurrent|USD||'+Q[1]+'|'+A];self.assertIsNone(debt(parse(d),A,Q[1])['longTermDebtComponents'])
    def test_bad_pin(self):
        with self.assertRaises(ValueError): load(b'{}','0'*40,C,CUT)
    def test_bad_taxonomy(self):
        d=fixture();d['taxonomy']='ifrs-full'
        with self.assertRaises(ValueError): parse(d)
    def test_future_clock(self):
        d=fixture();d['lastSuccess']='2026-12-11T00:00:00Z'
        with self.assertRaises(ValueError): parse(d)
    def test_record_key(self):
        d=fixture();d['records']['bad']=d['records'].pop(next(iter(d['records'])))
        with self.assertRaises(ValueError): parse(d)
    def test_url(self):
        d=fixture();next(iter(d['records'].values()))['sourceUrl']='https://example.com/'
        with self.assertRaises(ValueError): parse(d)
    def test_duplicate_json(self):
        b=b'{"cik":1,"cik":2}'
        with self.assertRaises(ValueError): load(b,blob(b),C,CUT)
    def test_negative_ppe(self):
        d=fixture();r=row('PaymentsToAcquirePropertyPlantAndEquipment',-1,*Y);d['records']['|'.join([r['tag'],'USD',*Y,A])]=r
        with self.assertRaises(ValueError): flow(parse(d),A,*Y)
    def test_ttm_missing(self): self.assertFalse(ttm_readiness(parse(fixture()),A,'revenue',[Q]*4,[Q]*4)['directQuarterShape'])
    def test_ttm_calendar_mismatch(self): self.assertEqual(ttm_readiness(parse(fixture()),A,'revenue',[Q]*4,[])['decision'],'hold')
    def test_ttm_shape_no_authorization(self):
        d=fixture();ps=[['2025-10-27','2026-01-25'],['2026-01-26','2026-04-26'],['2026-04-27','2026-07-26'],Q]
        for a,b in ps[:-1]:
            r=row('Revenues',1,a,b);d['records']['|'.join([r['tag'],'USD',a,b,A])]=r
        r=ttm_readiness(parse(d),A,'revenue',ps,ps);self.assertTrue(r['directQuarterShape']);self.assertEqual(r['decision'],'hold');self.assertFalse(r['ttmAuthorized']);self.assertNotIn('value',r)
    def test_period_type(self):
        with self.assertRaises(ValueError): pick(parse(fixture()),A,'currentDebt',*Q)
    def test_alias_not_substitute(self):
        d=fixture();r=row('RevenueFromContractWithCustomerExcludingAssessedTax',1,*Q);d['records']['|'.join([r['tag'],'USD',*Q,A])]=r
        self.assertEqual(flow(parse(d),A,*Q)['values']['revenue'],115844000000)
    def test_filing_metadata(self):
        d=fixture();d['records']['OperatingIncomeLoss|USD|'+'|'.join(Q)+'|'+A]['filed']='2026-12-08'
        with self.assertRaises(ValueError): flow(parse(d),A,*Q)
if __name__=='__main__': unittest.main()
