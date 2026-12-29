import sys,unittest
from datetime import date
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"scripts"))
from financial_history_n101 import review,scope,source_url
CIK="0001045810";ACC="0001045810-26-000001"
def fact(tag,value,start="2025-01-01",end="2025-12-31",filed="2026-02-01",acc=ACC,form="10-K"):
    return {"tag":tag,"value":value,"unit":"USD","start":start,"end":end,"filed":filed,"accession":acc,"form":form,"sourceUrl":source_url(CIK,acc)}
def run(xs):
    return review(CIK,{str(i):x for i,x in enumerate(xs)},date(2026,12,5))[0]
class Test(unittest.TestCase):
 def test_same_filing_derived(self):
    a=run([fact("Revenues",100),fact("OperatingIncomeLoss",20),fact("NetCashProvidedByUsedInOperatingActivities",30),fact("PaymentsToAcquirePropertyPlantAndEquipment",10)])[0]
    self.assertEqual((a["revenue"],a["operatingMarginPct"],a["freeCashFlow"]),(100,20,20))
 def test_no_mixed_filing(self):
    a=run([fact("Revenues",100),fact("OperatingIncomeLoss",20,acc="0001045810-26-000002")])
    self.assertIsNone(next(x for x in a if x["revenue"]==100)["operatingMarginPct"])
 def test_no_inferred_quarter(self):
    self.assertEqual(scope(fact("Revenues",100,start="2025-01-01",end="2025-06-30",form="10-Q")),"other-duration")
    self.assertEqual(run([fact("Revenues",100,start="2025-01-01",end="2025-06-30",form="10-Q")]),[])
 def test_conflicting_revenue_and_future(self):
    x=run([fact("Revenues",100),fact("RevenueFromContractWithCustomerExcludingAssessedTax",110),fact("NetIncomeLoss",10)])
    self.assertIsNone(x[0]["revenue"]);self.assertTrue(x[0]["revenueConflict"])
    self.assertEqual(run([fact("Revenues",100,filed="2027-01-01")]),[])
 def test_diluted_eps_and_period_end(self):
    eps=dict(fact("EarningsPerShareDiluted",0),unit="USD/shares")
    row=run([eps,fact("Revenues",0),fact("Assets",10,start=None),fact("Assets",9,start=None,end="2024-12-31"),
             fact("Liabilities",2,start=None,acc="0001045810-26-000002")])[0]
    self.assertEqual((row["dilutedEps"],row["balance"]["Assets"],row["revenue"]),(0,10,0))
    self.assertIsNone(row["operatingMarginPct"])
    self.assertIsNone(row["balance"]["Liabilities"])
 def test_eps_guard(self):
    eps=dict(fact("EarningsPerShareDiluted",-0.25),unit="USD/shares")
    self.assertEqual(run([eps])[0]["dilutedEps"],-0.25)
    self.assertEqual(run([dict(eps,form="10-K/A")]),[])
    self.assertEqual(run([dict(eps,unit="USD")]),[])
    row=run([fact("Revenues",1),eps,dict(eps,value=3),fact("Assets",1,start=None),fact("Assets",2,start=None)])[0]
    self.assertIsNone(row["dilutedEps"])
    self.assertIsNone(row["balance"]["Assets"])
 def test_bad_source(self):
    x=fact("Revenues",100);x["sourceUrl"]="https://example.com"
    with self.assertRaises(ValueError):run([x])
if __name__=="__main__":unittest.main()
