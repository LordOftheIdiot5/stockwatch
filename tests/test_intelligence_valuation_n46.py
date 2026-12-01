import json
import sys
import unittest
from datetime import date
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"scripts"))
from intelligence_valuation_n46 import evaluate_issuer

class ValuationTests(unittest.TestCase):
    def setUp(self):
        path=Path(__file__).resolve().parents[1]/"docs/research/n46-issuer-evidence-2026q3.json"
        self.records=json.loads(path.read_text(encoding="utf-8"))
        self.as_of=date(2026,12,1)

    def test_shipping_disclosed_gains(self):
        r=evaluate_issuer(self.records[0],self.as_of)
        self.assertEqual(r["guidanceExDisclosedVesselGainsUsdM"],[121,171])
        self.assertAlmostEqual(r["vesselGainsShareOfGuidanceMidpointPct"],79/225*100)
        self.assertEqual(r["valuationStatus"],"price_input_required")

    def test_energy_cashflow_proxy(self):
        r=evaluate_issuer(self.records[1],self.as_of)
        self.assertEqual(r["cashFlowLessTotalCapexUsdBn"],4.32)
        self.assertEqual(r["publication"],"private_review_only")

    def test_future_stale_and_unverified(self):
        for d in (date(2026,10,1),date(2027,4,1)):
            with self.assertRaises(ValueError):
                evaluate_issuer(self.records[0],d)
        with self.assertRaises(ValueError):
            evaluate_issuer(self.records[0]|{"evidenceStatus":"unconfirmed"},self.as_of)

if __name__=="__main__":
    unittest.main()
