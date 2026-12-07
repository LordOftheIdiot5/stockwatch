import json
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
import sec_public_fundamentals as sp  # noqa: E402


def fact(tag, value, end, start=None, filed="2026-02-10", acc="0001-26-000001", form="10-K"):
    key = "|".join([tag, "USD", start or "", end, acc])
    return key, {"tag": tag, "unit": "USD", "start": start, "end": end, "filed": filed, "accession": acc, "form": form,
                 "value": value, "sourceUrl": f"https://www.sec.gov/Archives/{acc}-index.htm"}


def records(*facts):
    return dict(facts)


class SecPublicTests(unittest.TestCase):
    def test_latest_annual_year_and_balance_sheet(self):
        r = records(
            fact("NetIncomeLoss", 100, "2025-12-31", "2025-01-01"),
            fact("NetIncomeLoss", 80, "2024-12-31", "2024-01-01"),
            fact("NetIncomeLoss", 30, "2025-09-30", "2025-07-01", form="10-Q"),
            fact("Revenues", 1000, "2025-12-31", "2025-01-01"),
            fact("Assets", 5000, "2025-12-31"),
            fact("StockholdersEquity", 2000, "2025-12-31"),
            fact("Assets", 4000, "2024-12-31"),
        )
        p = sp.annual_profile(r)
        self.assertEqual((p["periodStart"], p["periodEnd"]), ("2025-01-01", "2025-12-31"))
        self.assertEqual(p["metrics"], {"revenue": "1000", "parentNetIncome": "100", "assets": "5000", "parentEquity": "2000"})
        self.assertTrue(p["filings"][0]["url"].startswith("https://www.sec.gov/"))

    def test_latest_filing_wins_and_conflicts_are_dropped(self):
        r = records(
            fact("NetIncomeLoss", 100, "2025-12-31", "2025-01-01"),
            fact("NetIncomeLoss", 105, "2025-12-31", "2025-01-01", filed="2026-05-01", acc="0001-26-000009", form="10-K/A"),
            fact("Assets", 5000, "2025-12-31"),
            fact("Revenues", 1000, "2025-12-31", "2025-01-01", acc="0001-26-000001"),
            fact("Revenues", 1001, "2025-12-31", "2025-01-01", acc="0001-26-000002"),
        )
        p = sp.annual_profile(r)
        self.assertEqual(p["metrics"]["parentNetIncome"], "105")
        self.assertNotIn("revenue", p["metrics"])  # same filing date, two values: left out
        self.assertEqual(p["filings"][0]["published"], "2026-05-01")

    def test_needs_annual_income_and_assets(self):
        self.assertIsNone(sp.annual_profile(records(fact("Assets", 1, "2025-12-31"))))
        self.assertIsNone(sp.annual_profile(records(fact("NetIncomeLoss", 1, "2025-12-31", "2025-07-01"), fact("Assets", 1, "2025-12-31"))))

    def test_build_maps_listings_and_only_tracked(self):
        with tempfile.TemporaryDirectory() as d:
            root = Path(d)
            (root / "data/sec-companyfacts").mkdir(parents=True)
            (root / "data/grid-listing-expansion-v1.json").write_text(json.dumps({"records": [{"id": "grid:XNYS:GEV"}]}))
            facts = records(fact("NetIncomeLoss", 9, "2025-12-31", "2025-01-01"), fact("Assets", 90, "2025-12-31"))
            (root / "data/sec-companyfacts/0001.json").write_text(json.dumps({"records": facts}))
            (root / "data/sec-companyfacts/0002.json").write_text(json.dumps({"records": facts}))
            (root / "data/sec-companyfacts/index.json").write_text(json.dumps({"issuers": {
                "0001": {"listingIds": ["XNYS:GEV"], "status": "ok", "path": "data/sec-companyfacts/0001.json"},
                "0002": {"listingIds": ["XNAS:NVDA"], "status": "ok", "path": "data/sec-companyfacts/0002.json"}}}))
            doc = sp.build(root)
        self.assertEqual([c["listingIds"] for c in doc["companies"]], [["grid:XNYS:GEV"]])
        self.assertEqual(doc["coverage"], {"companies": 1, "listings": 1})


if __name__ == "__main__":
    unittest.main()
