import unittest,sys
from pathlib import Path
from datetime import datetime,timezone
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"scripts"))
from price_freshness import comparison_date,price_quality,coverage,current_alerts,completed_market_baseline
class PriceFreshnessTests(unittest.TestCase):
 def test_completed_session_and_weekend(self):
  self.assertEqual(comparison_date(datetime(2026,11,16,21,tzinfo=timezone.utc)),"2026-11-13")
  self.assertEqual(comparison_date(datetime(2026,11,16,22,tzinfo=timezone.utc)),"2026-11-16")
  self.assertEqual(comparison_date(datetime(2026,11,15,23,tzinfo=timezone.utc)),"2026-11-13")
 def test_health_and_alerts(self):
  now=datetime(2026,11,17,1,tzinfo=timezone.utc)
  row={"ticker":"X","date":"2026-11-13","close":10,"changePct":0,"volume":100}
  alert={"kind":"price","fresh":True,"ticker":"X","key":"px:X:2026-11-13"}
  news={"kind":"news","fresh":True}
  s={"companies":[row],"alerts":[alert,news]}
  h=coverage(s,{"tickers":[{"ticker":"X"},{"ticker":"Y"}]},{},now)
  self.assertEqual(h["equities"]["older"],1)
  self.assertEqual(h["equities"]["unavailable"],1)
  self.assertEqual(h["status"],"degraded")
  self.assertEqual(current_alerts(s,now),[news])
  good={**row,"date":"2026-11-16"}
  self.assertEqual(price_quality(good,"2026-11-16"),"comparable")
  self.assertEqual(price_quality({**good,"volume":0},"2026-11-16"),"no_volume")
  s["companies"]=[{**good,"ticker":str(i)} for i in range(10)]
  a={**alert,"ticker":"0","key":"px:0:2026-11-16"}
  s["alerts"]=[a,news]
  self.assertEqual(current_alerts(s,now),[a,news])

 def test_baseline_excludes_stale_and_zero_volume(self):
  now=datetime(2026,11,17,1,tzinfo=timezone.utc)
  row={"close":10,"changePct":4,"date":"2026-11-16","volume":100}
  old={**row,"changePct":-99,"date":"2026-11-13"}
  zero={**row,"changePct":99,"volume":0}
  self.assertEqual(completed_market_baseline([row]*9+[old,zero],now),(None,9))
  self.assertEqual(completed_market_baseline([row]*10+[old]*200+[zero],now),(4,10))


class VenueReviewTests(unittest.TestCase):
    def setUp(self):
        self.at = datetime(2026, 12, 30, 19, 10, tzinfo=timezone.utc)
        self.closed = dict(ticker="X", exchange="Oslo", date="2026-12-30",
                           priceStatus="reported", close=5, volume=60, changePct=1,
                           currency="NOK", sessionComplete=True)
        self.open = dict(self.closed, ticker="Y", exchange="NYSE", currency="USD",
                         sessionComplete=False, priorComparisonDate="2026-12-29",
                         previous=dict(date="2026-12-29", close=4))

    def review(self, rows, tickers=None, **extra):
        from price_freshness import review_venue_coverage
        snap = dict(companies=rows, generated=self.at.isoformat(), **extra)
        watch = dict(tickers=[dict(ticker=k) for k in (tickers or [r["ticker"] for r in rows])])
        later = self.at.replace(hour=23)
        original = coverage(snap, watch, {}, later)
        result = review_venue_coverage(snap, watch, {}, later)
        self.assertEqual(result["comparison"], original)
        self.assertEqual(sum(result["venueCounts"].values()), original["total"])
        self.assertFalse(result["publicPublication"])
        return result

    def test_local_prior_without_changing_shared_session_or_gate(self):
        r = self.review([self.closed, dict(self.closed, ticker="Z"), self.open])
        self.assertEqual(r["venueCounts"], {"completed": 2, "prior_verified": 1})
        self.assertEqual(r["covered"], 3)
        self.assertEqual(r["comparison"]["equities"]["comparable"], 2)
        self.assertEqual(r["comparison"]["status"], "degraded")
        self.assertEqual(r["rows"][-1]["sessionDate"], "2026-12-29")
        self.assertEqual(r["rows"][-1]["comparison"], "unconfirmed")

    def test_reject_contradictory_or_ineligible_prior(self):
        for change in [dict(date="2026-12-28"), dict(close=0), dict(currency="NOK"),
                       dict(sessionComplete=False), dict(volume=0), dict(priceStatus="retained"),
                       dict(comparisonEligible=False), dict(ticker="Z"), dict(exchange="LSE")]:
            with self.subTest(change=change):
                prior = dict(self.open["previous"], **change)
                self.assertEqual(self.review([dict(self.open, previous=prior)])["covered"], 0)
        for change in [dict(volume=0), dict(comparisonEligible=False), dict(priorComparisonDate=None),
                       dict(priceStatus="retained"), dict(exchange="unknown"), dict(previous=None)]:
            self.assertEqual(self.review([dict(self.open, **change)])["covered"], 0)

    def test_attrition_and_duplicates(self):
        rows = [dict(self.closed, ticker=k, **change) for k, change in [
            ("A", dict(priceStatus="retained")), ("B", dict(volume=0)),
            ("C", dict(date="2026-12-29")), ("D", dict(exchange="unknown"))]]
        self.assertEqual(self.review(rows, list("ABCDE"))["venueCounts"],
                         dict(retained=1, no_volume=1, older=1, unknown_venue=1, unavailable=1))
        with self.assertRaises(ValueError):
            self.review([self.closed, self.closed], ["X"])
        with self.assertRaises(ValueError):
            self.review([self.closed], ["X", "X"])

    def test_early_close_and_legacy_replay(self):
        self.at = self.at.replace(hour=15)
        frankfurt = dict(self.closed, exchange="Frankfurt")
        self.assertEqual(self.review([frankfurt])["covered"], 1)
        historical = self.review([frankfurt], priceDiagnostics={})
        self.assertEqual(historical["covered"], 0)
        self.assertEqual(historical["rows"][0]["sessionDate"], "2026-12-29")

    def test_explicit_negative_status_beats_numeric_price(self):
        for status in ("unavailable", "unknown", None, "retained"):
            with self.subTest(status=status):
                self.assertEqual(self.review([dict(self.closed, priceStatus=status)])["covered"], 0)
                previous = dict(self.open["previous"], priceStatus=status)
                self.assertEqual(self.review([dict(self.open, previous=previous)])["covered"], 0)
        legacy = self.closed.copy()
        del legacy["priceStatus"]
        self.assertEqual(self.review([legacy])["covered"], 1)
