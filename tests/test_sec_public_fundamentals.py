import json
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
import sec_public_fundamentals as sp  # noqa: E402


CIK = "0001045810"
STAMP = "2026-03-01T00:00:00Z"
START, END = "2025-01-01", "2025-12-31"
AMEND = CIK + "-26-000009"


def fact(tag, value, end, start=None, filed="2026-02-10", acc=CIK + "-26-000001", form="10-K"):
    key = "|".join([tag, "USD", start or "", end, acc])
    return key, {"tag": tag, "unit": "USD", "start": start, "end": end, "filed": filed, "accession": acc, "form": form,
                 "value": value, "sourceUrl": f"https://www.sec.gov/Archives/edgar/data/1045810/{acc.replace('-', '')}/{acc}-index.htm"}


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

    def test_partial_amendment_never_borrows_original_balance(self):
        r = records(fact("NetIncomeLoss", 9, END, START), fact("Assets", 90, END),
                    fact("NetIncomeLoss", 11, END, START, filed="2026-03-01", acc=AMEND, form="10-K/A"))
        self.assertIsNone(sp.annual_profile(r))
        r.update(records(fact("Assets", 0, END, filed="2026-03-01", acc=AMEND, form="10-K/A")))
        p = sp.annual_profile(r)
        self.assertEqual(p["metrics"], {"assets": "0", "parentNetIncome": "11"})
        self.assertEqual(p["filings"][0]["accession"], AMEND)

    def test_conflict_and_ambiguous_revision(self):
        r = records(fact("NetIncomeLoss", 9, END, START), fact("Assets", 90, END))
        r["duplicate"] = fact("Assets", 91, END)[1]
        self.assertIsNone(sp.annual_profile(r))
        r["duplicate"] = fact("Assets", 91, END, acc=AMEND)[1]
        self.assertIsNone(sp.annual_profile(r))

    def test_invalid_facts(self):
        for change in ({"filed": "bad"}, {"filed": "2025-11-02"}, {"value": True},
                       {"unit": "EUR"}, {"value": float("inf")}, {"form": "10-Q"},
                       {"sourceUrl": "https://example.org"}, {"end": "2025-12-30"}):
            with self.subTest(change=change):
                r = records(fact("NetIncomeLoss", 9, END, START))
                r["assets"] = dict(fact("Assets", 90, END)[1], **change)
                self.assertIsNone(sp.annual_profile(r))

    def test_needs_annual_income_and_assets(self):
        self.assertIsNone(sp.annual_profile(records(fact("Assets", 1, END))))
        self.assertIsNone(sp.annual_profile(records(fact("NetIncomeLoss", 1, END, "2025-07-01"), fact("Assets", 1, END))))

    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        (self.root / "data/sec-companyfacts").mkdir(parents=True)
        self.company = {"id": "NVDA", "kind": "listed", "listingIds": ["NVDA"], "members": ["listing:XNAS:NVDA"]}
        self.directory = [self.company]
        self.doc = {"cik": CIK, "taxonomy": "us-gaap", "lastSuccess": STAMP, "records":
                    records(fact("NetIncomeLoss", 9, END, START), fact("Assets", 90, END))}
        self.meta = {"listingIds": ["XNAS:NVDA"], "status": "ok", "path": f"data/sec-companyfacts/{CIK}.json",
                     "lastSuccess": STAMP, "records": 2}
        self.index = {CIK: self.meta}

    def run_build(self, version=1):
        for name, obj in (("company-directory-v1", {"companies": self.directory}),
                          ("sec-companyfacts/index", {"schemaVersion": version, "issuers": self.index}),
                          (f"sec-companyfacts/{CIK}", self.doc)):
            (self.root / f"data/{name}.json").write_text(json.dumps(obj), encoding="utf-8")
        audit = {}
        doc = sp.build(self.root, audit=audit)
        self.assertEqual(set(audit), set(self.index))
        return [c["listingIds"] for c in doc["companies"]]

    def test_exact_or_single_explicit_member_only(self):
        self.assertEqual(self.run_build(), [["NVDA"]])
        self.company["listingIds"].append("NVDA.B")
        self.assertEqual(self.run_build(), [])
        self.company.update(id="grid:XNYS:GEV", listingIds=["grid:XNYS:GEV"], members=[])
        self.meta["listingIds"] = ["XNYS:GEV"]
        self.assertEqual(self.run_build(), [])
        self.company.update(id="grid:XNAS:POWL", listingIds=["grid:XNAS:POWL"])
        self.meta["listingIds"] = ["grid:XNAS:POWL"]
        self.assertEqual(self.run_build(), [["grid:XNAS:POWL"]])

    def test_duplicate_claims(self):
        self.directory.append(dict(self.company, id="wrong", listingIds=["B"]))
        self.assertEqual(self.run_build(), [])
        self.directory.pop()
        self.index["0000000002"] = dict(self.meta, listingIds=["NVDA"])
        self.assertEqual(self.run_build(), [])

    def test_reject_unsupported_index_and_malformed_listing(self):
        for version in (None, True, 2):
            with self.assertRaises(ValueError):
                self.run_build(version)
        self.company.update(listingIds="B", members=[])
        self.meta["listingIds"] = ["B"]
        self.assertEqual(self.run_build(), [])

    def test_source_metadata(self):
        for field, value in [("records", 30), ("path", "data/sec-companyfacts/../index.json"),
                             ("lastSuccess", "2026-03-02T00:00:00Z"), ("status", "stale")]:
            old = self.meta[field]
            self.meta[field] = value
            self.assertEqual(self.run_build(), [])
            self.meta[field] = old
        self.doc["cik"] = "0000000002"
        self.assertEqual(self.run_build(), [])
        self.doc["cik"] = CIK
        for row in self.doc["records"].values():
            row["sourceUrl"] = row["sourceUrl"].replace("/1045810/", "/2/")
        self.assertEqual(self.run_build(), [])

    def test_capture_before_filing(self):
        self.doc["lastSuccess"] = self.meta["lastSuccess"] = "2026-01-10T00:00:00Z"
        self.assertEqual(self.run_build(), [])


    def test_stored_sec_index_exact_issuer_reconciliation(self):
        import sec_companyfacts as facts
        source = ROOT / "data/sec-companyfacts"
        raw = json.loads((source / "index.json").read_text(encoding="utf-8"))
        expected = {"0001045810": "NVDA", "0000080420": "grid:XNAS:POWL", "0000764065": "grid:XNYS:CLF",
                    "0001551182": "grid:XNYS:ETN", "0001996810": "grid:XNYS:GEV", "0000048898": "grid:XNYS:HUBB",
                    "0001050915": "grid:XNYS:PWR", "0001674101": "grid:XNYS:VRT"}
        with tempfile.TemporaryDirectory() as folder:
            root=Path(folder)
            target=root/"data/sec-companyfacts"
            target.mkdir(parents=True)
            (root/"data/company-directory-v1.json").write_bytes((ROOT/"data/company-directory-v1.json").read_bytes())
            for cik in expected:
                path=cik+".json"
                (target/path).write_bytes((source/path).read_bytes())
            index=facts.with_grid_identity(ROOT, raw)
            (target/"index.json").write_text(json.dumps(index),encoding="utf-8")
            audit={}
            result=sp.build(root,audit=audit)
            self.assertEqual({item["issuerCik"]:item["listingIds"] for item in result["companies"]},
                             {cik:[lid] for cik,lid in expected.items()})
            self.assertEqual(set(audit),set(raw["issuers"]))
            self.assertEqual({cik for cik,reason in audit.items() if reason=="no_unique_directory_match"},
                             set(raw["issuers"])-set(expected))
            self.assertEqual(len(audit)-len(expected),48)

if __name__ == "__main__":
    unittest.main()
