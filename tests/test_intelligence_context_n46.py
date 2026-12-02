import sys
import unittest
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"scripts"))
import intelligence_context_n46 as m

class ContextTests(unittest.TestCase):
    def test_connections_do_not_infer_causality(self):
        issuer={"symbol":"DNORD","sourceUrl":"https://example.com/issuer"}
        findings=[{"id":"a","series":"usda:gulf-japan-index","date":"2026-11-25"},
                  {"id":"b","series":"gas:DE","date":"2026-11-29"}]
        r=m.research_context([issuer],findings)[0]
        self.assertEqual([x["findingId"] for x in r["relatedFindings"]],["a"])
        self.assertEqual(r["relationshipStatus"],"research_hypothesis")
        self.assertEqual(r["outcomeStatus"],"not_measured")

    def test_equipment_scenario(self):
        kwargs=dict(efficient=3.92,baseline=5.52,production=300,operating_days=365,tariff=2,
                    currency="NOK",rating_unit="kWh/100lb",cohort_source="fixture",cohort_comparable=True)
        r=m.equipment_scenario(**kwargs)
        self.assertEqual(r["annualEnergyDifferenceKWh"],1752)
        self.assertEqual(r["annualCostDifference"],3504)
        for override in ({"cohort_comparable":False},{"rating_unit":"kWh/day"},{"tariff":-1},{"cohort_source":""}):
            with self.assertRaises(ValueError):
                m.equipment_scenario(**(kwargs|override))

if __name__=="__main__":
    unittest.main()
