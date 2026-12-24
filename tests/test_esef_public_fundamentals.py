import copy
import json
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
import esef_public_fundamentals as pub  # noqa: E402
from esef_bulk_fundamentals import numeric, report_url  # noqa: E402
from gleif_isin_lei import valid_lei  # noqa: E402


def lei(prefix18):
    """A checksum-valid LEI (ISO 17442, mod 97) for test data."""
    digits = "".join(str(int(c, 36)) for c in prefix18 + "00")
    return prefix18 + f"{98 - int(digits) % 97:02d}"


A, B = lei("5299001TESTAAAA001"), lei("5299001TESTBBBB002")


def profile(issuer, ids, **over):
    row = {"issuerLei": issuer, "listingIds": ids, "periodStart": "2025-01-01", "periodEnd": "2025-12-31", "currency": "NOK",
           "metrics": {"assets": "1000", "equity": "400", "netIncome": "55.5", "revenue": "900"},
           "sourceFilings": [{"sourceUrl": f"https://filings.xbrl.org/filing/{issuer}-2025-12-31-ESEF-NO-0",
                              "jsonUrl": f"https://filings.xbrl.org/{issuer}/2025-12-31/ESEF/NO/0/report.json",
                              "published": "2026-03-20", "availableDate": "2026-03-20"}],
           "publication": "private_review_only"}
    row.update(over)
    return row


STATE = {"schemaVersion": 1, "asOf": "2026-12-07", "publication": "private_review_only", "acceptedIssuers": 2,
         "profiles": [profile(A, ["ref:XOSL:AAA"]), profile(B, ["registry:XSTO:NOT-TRACKED"])]}


def run(state, tracked=frozenset({"ref:XOSL:AAA", "ref:XOSL:BBB"})):
    return pub.project(state, set(tracked), valid_lei=valid_lei, report_url=report_url, numeric=numeric)


class PublicFundamentalsTests(unittest.TestCase):
    def test_helper_makes_valid_leis(self):
        self.assertTrue(valid_lei(A) and valid_lei(B))

    def test_projects_only_tracked_companies_with_source_links(self):
        doc = run(STATE)
        self.assertEqual(doc["coverage"]["companies"], 1)
        c = doc["companies"][0]
        self.assertEqual(c["listingIds"], ["ref:XOSL:AAA"])
        self.assertEqual(c["metrics"], {"assets": "1000", "equity": "400", "netIncome": "55.5", "revenue": "900"})
        self.assertTrue(c["filings"][0]["url"].startswith("https://filings.xbrl.org/filing/"))
        self.assertFalse(c["consolidationVerified"])
        self.assertNotIn("private_review_only", json.dumps(doc))
        self.assertIn("no restrictions", doc["sourceTerms"])

    def test_rejects_malformed_private_state(self):
        bad = [("periodStart", "2025-07-01"), ("currency", "kr"), ("metrics", {"assets": "1000", "equity": "x", "netIncome": "1"}),
               ("metrics", {"assets": "1000", "netIncome": "1"}), ("sourceFilings", []),
               ("sourceFilings", [{"sourceUrl": "https://evil.example/f", "jsonUrl": "https://filings.xbrl.org/a/report.json"}])]
        for field, value in bad:
            with self.subTest(field=field):
                state = copy.deepcopy(STATE)
                state["profiles"][0][field] = value
                with self.assertRaises(ValueError):
                    run(state)
        dup = copy.deepcopy(STATE)
        dup["profiles"][1]["listingIds"] = ["ref:XOSL:AAA"]
        with self.assertRaises(ValueError):
            run(dup)

    def test_write_only_when_figures_change(self):
        with tempfile.TemporaryDirectory() as d:
            path = Path(d) / "f.json"
            doc = run(STATE)
            self.assertTrue(pub.write_if_changed(doc, path))
            again = dict(doc, generated="2099-01-01T00:00:00Z")
            self.assertFalse(pub.write_if_changed(again, path))
            changed = run({**STATE, "asOf": "2026-12-08"})
            self.assertTrue(pub.write_if_changed(changed, path))


if __name__ == "__main__":
    unittest.main()
