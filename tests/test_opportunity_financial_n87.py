import sys,json,unittest,copy
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/"scripts"))
from opportunity_financial_n87 import trailing
ROWS=json.loads((ROOT/"data/opportunity-financial-inputs-n87.json").read_text())["companies"]
class Test(unittest.TestCase):
 def test_koncar(self):
    r=trailing(ROWS[0]);self.assertEqual(r["trailingProfitMillions"],192.331)
    self.assertEqual(r["retrospectiveRoundedMarketCapToTrailingProfit"],14.56)
    self.assertEqual(r["historicalKnownFrom"],"2026-10-29")
    self.assertIsNone(r["currentPE"])
 def test_rs(self):
    r=trailing(ROWS[1]);self.assertEqual(r["trailingProfitMillions"],51.7)
    self.assertEqual(r["trailingReportedFCFMillions"],54.4)
    self.assertIsNone(r["currentPE"])
 def test_period_mismatch(self):
    r=copy.deepcopy(ROWS[0]);r["prior"]["end"]="2025-06-30"
    with self.assertRaises(ValueError):trailing(r)
 def test_wrong_scope(self):
    r=copy.deepcopy(ROWS[0]);r["metric"]="reported_profit_after_tax"
    self.assertNotIn("retrospectiveRoundedMarketCapToTrailingProfit",trailing(r))
 def test_wrong_currency(self):
    r=copy.deepcopy(ROWS[0]);r["historicalMarketCap"]["currency"]="CHF"
    self.assertNotIn("retrospectiveRoundedMarketCapToTrailingProfit",trailing(r))
if __name__=="__main__":unittest.main()
