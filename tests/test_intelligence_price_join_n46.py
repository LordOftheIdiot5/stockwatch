import json
import sys
import unittest
from datetime import date
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"scripts"))
import intelligence_price_join_n46 as m

class PriceJoinTests(unittest.TestCase):
    def setUp(self):
        self.as_of=date(2026,12,1)
        self.issuers=json.loads((Path(__file__).resolve().parents[1]/"docs/research/n46-issuer-evidence-2026q3.json").read_text())
        self.issuer=self.issuers[0]
        self.p={"isin":self.issuer["isin"],"mic":"XCSE","currency":"DKK","price":350,
          "priceDate":"2026-11-30","observedAt":"2026-11-30T17:00:00+00:00","identityStatus":"exact_isin_mic",
          "reviewStatus":"approved","useScope":"private_valuation","priceType":"official_close","sourceUrl":"https://example.com/fixture"}
    def test_exact_join_and_nav(self):
        r=m.join_price(self.issuer,[self.p],self.as_of)
        self.assertEqual(r["status"],"eligible_price_matched")
        self.assertAlmostEqual(r["navComparison"]["discountPct"],(1-350/523)*100)
    def test_reject_mismatch_and_unreviewed(self):
        for change in ({"currency":"USD"},{"reviewStatus":"pending"},{"useScope":"display_only"},
                       {"priceDate":"2026-11-01"},{"price":0},{"observedAt":"2026-12-02T00:00:00Z"},
                       {"identityStatus":"ticker_only"}):
            self.assertEqual(m.join_price(self.issuer,[self.p|change],self.as_of)["status"],"no_eligible_price")
        self.assertEqual(m.join_price(self.issuer,[self.p|{"mic":"XOSL"}],self.as_of)["status"],"price_input_required")
    def test_conflicting_latest(self):
        self.assertEqual(m.join_price(self.issuer,[self.p,self.p|{"price":351}],self.as_of)["status"],"ambiguous_latest_price")
    def test_coverage_and_no_rank(self):
        rows={"records":[{"id":r["listingId"],"priceDate":"2026-12-01","fundamentalsAvailable":True} for r in self.issuers]}
        r=m.coverage_report(rows,self.issuers,[],self.as_of)
        self.assertEqual(r["universe"],2)
        self.assertEqual(r["eligiblePriceMatches"],0)
        self.assertEqual(r["fundamentalsFlagged"],2)
        self.assertTrue(all(x["status"]=="price_input_required" for x in r["results"]))
        rows["records"][0]["isin"]="wrong"
        self.assertEqual(m.coverage_report(rows,self.issuers,[],self.as_of)["results"][0]["status"],"listing_identity_conflict")

if __name__=="__main__":
    unittest.main()
