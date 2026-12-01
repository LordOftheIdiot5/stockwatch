import json
import sys
import tempfile
import unittest
from datetime import date, timedelta
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
import intelligence_n46 as m


class PilotTests(unittest.TestCase):
    as_of = date(2026, 12, 1)

    def test_conflicting_duplicates_and_future(self):
        for rows in ([{"date":"2026-11-30","value":1},{"date":"2026-11-30","value":2}],
                     [{"date":"2026-12-02","value":1}],
                     [{"date":"2026-11-30","value":True}]):
            with self.assertRaises(ValueError):
                m.history(rows, self.as_of)

    def freight(self):
        start = date(2025, 11, 26)
        rows = [{"date":(start+timedelta(days=7*i)).isoformat(),"value":100+i/10}
                for i in range(53)]
        rows[-1]["value"] = 135
        return {"source":{"status":"ok"}, "series":[{"key":"sample",
            "frequency":"weekly","unit":"index, 2017 = 100",
            "sourceUrl":"https://example.com","period":rows[-1]["date"],
            "value":135,"history":rows}]}

    def test_freight_annual_and_strict_record(self):
        out = m.weekly_freight(self.freight(), self.as_of)
        self.assertEqual({f["kind"] for f in out}, {"52_week_change","sample_high"})
        annual = next(f for f in out if f["kind"]=="52_week_change")
        self.assertEqual(annual["baselineDate"],"2025-11-26")
        self.assertAlmostEqual(annual["changePct"],35)
        self.assertEqual(annual["publication"],"private_review_only")

    def test_freight_stale_and_wrong_unit(self):
        self.assertEqual(m.weekly_freight(self.freight(),date(2027,1,1)),[])
        d=self.freight()
        d["series"][0]["unit"]="USD"
        with self.assertRaises(ValueError):
            m.weekly_freight(d,self.as_of)

    def test_no_record_on_tie(self):
        d=self.freight()
        d["series"][0]["history"][-2]["value"]=135
        self.assertNotIn("sample_high", {x["kind"] for x in m.weekly_freight(d,self.as_of)})

    def test_spreads_matched_only(self):
        start=date(2026,11,18)
        rows=[{"date":(start+timedelta(days=i)).isoformat(),"scanDate":(start+timedelta(days=i)).isoformat(),"value":1.02}
              for i in range(10)]
        rows[-1]["value"]=.99
        d={"sessionPairs":{"A/B":rows},"pairs":{"legacy":[{"date":"2026-12-01","value":2}]}}
        out=m.share_spreads(d,self.as_of)
        self.assertEqual({x["kind"] for x in out},{"parity_cross","sample_low"})
        self.assertTrue(all(x["series"]=="A/B" for x in out))

    def test_nav_and_stress(self):
        inputs=dict(price=353.2,nav=523,price_date="2026-11-30",nav_date="2026-09-30",
                    currency="DKK",nav_currency="DKK",as_of=self.as_of,
                    price_source="synthetic price fixture",nav_source="synthetic NAV fixture")
        r=m.nav_scenario(**inputs)
        self.assertAlmostEqual(r["discountPct"],32.46654,places=4)
        self.assertAlmostEqual(r["scenarioChangePct"],48.07474,places=4)
        self.assertLess(m.nav_scenario(**inputs,nav_factor=.6,multiple=.8)["scenarioChangePct"],0)
        for override in ({"nav_currency":"USD"},{"nav":0},{"price_date":"2026-12-02"},
                         {"price_source":""},{"price_date":"2026-11-01"},{"nav_factor":float("nan")}):
            with self.assertRaises(ValueError):
                m.nav_scenario(**(inputs | override))

    def test_scan_missing_datasets_not_zero_signals(self):
        with tempfile.TemporaryDirectory() as tmp:
            p=Path(tmp)
            (p/"shipping-open.json").write_text(json.dumps(self.freight()),encoding="utf-8")
            report=m.scan(p,self.as_of)
        self.assertEqual(report["coverage"]["spread-observations.json"]["status"],"unavailable_or_invalid")
        self.assertEqual(report["coverage"]["shipping-open.json"]["status"],"evaluated")
        self.assertEqual(len(report["findings"]),2)


if __name__=="__main__":
    unittest.main()
