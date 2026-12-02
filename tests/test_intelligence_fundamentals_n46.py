import sys
import unittest
from datetime import date
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"scripts"))
import intelligence_fundamentals_n46 as m

class FundamentalsTests(unittest.TestCase):
    def setUp(self):
        self.as_of=date(2026,12,1)
        self.record={"asOf":"2026-09-30","published":"2026-10-28",
            "sourceUrl":"https://example.com/issuer","period":"Q3 2026 (three months)",
            "currency":"DKK","metrics":{"revenue":100,"operatingIncome":20,"adjustedOperatingIncome":25,"eps":2}}
        self.issuer={"listingId":"TEST.CO","symbol":"TEST","model":"shipping_nav","currency":"DKK",
            "mic":"XCSE","published":"2026-10-28","periodEnd":"2026-09-30",
            "sourceUrl":"https://example.com/issuer","facts":{"navDkkPerShare":500}}
        self.quote={"ticker":"TEST.CO","currency":"DKK","exchange":"Copenhagen","priceStatus":"reported",
            "date":"2026-12-01","priceObservedAt":"2026-12-01T10:00:00Z","close":350}

    def test_quarter_profile_does_not_annualize(self):
        p=m.fundamental_profile("TEST.CO",self.record,self.as_of,{})
        self.assertEqual(p["operatingMarginPct"],20)
        self.assertEqual(p["adjustedOperatingMarginPct"],25)
        self.assertEqual(p["adjustmentDifference"],5)
        self.assertEqual(p["quarterlyEps"],2)
        self.assertNotIn("pe",p)

    def test_publication_date_requires_same_source_period(self):
        r=dict(self.record);r.pop("published")
        p=m.fundamental_profile("TEST.CO",r,self.as_of,{"TEST.CO":self.issuer})
        self.assertEqual(p["published"],"2026-10-28")
        for changed in ({"sourceUrl":"https://example.com/other"},{"periodEnd":"2026-06-30"}):
            with self.assertRaises(ValueError):
                m.fundamental_profile("TEST.CO",r,self.as_of,{"TEST.CO":self.issuer|changed})

    def test_reject_future_and_stale(self):
        for changed in ({"published":"2026-12-02"},{"asOf":"2025-09-30"},{"metrics":{"revenue":float("nan")}},
                        {"period":"FY 2026"}):
            with self.assertRaises(ValueError):
                m.fundamental_profile("TEST.CO",self.record|changed,self.as_of,{})

    def test_indicative_not_eligible_nav(self):
        p=m.indicative_scanner_nav(self.issuer,[self.quote],self.as_of)
        self.assertEqual(p["status"],"indicative_scenario_only")
        self.assertAlmostEqual(p["scenario"]["discountPct"],30)
        for changed in ({"currency":"USD"},{"exchange":"Oslo"},{"priceStatus":"fallback"},
                        {"date":"2026-11-20"},{"priceObservedAt":"2026-12-02T00:00:00Z"}):
            self.assertEqual(m.indicative_scanner_nav(self.issuer,[self.quote|changed],self.as_of)["status"],"ineligible_scanner_reference")
        self.assertEqual(m.indicative_scanner_nav(self.issuer,[self.quote,self.quote],self.as_of)["status"],"missing_or_ambiguous_scanner_reference")

    def test_report_dedup_and_no_rank(self):
        r=m.research_report({"companies":{"TEST.CO":self.record}},{"companies":[self.quote]},[self.issuer],self.as_of)
        self.assertEqual(r["uniqueResearchListings"],1)
        self.assertEqual(r["rankedCompanies"],0)

if __name__=="__main__":
    unittest.main()
