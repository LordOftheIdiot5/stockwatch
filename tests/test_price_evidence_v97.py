"""V97a: price availability cannot masquerade as completed-session confirmation."""
import sys
import unittest
from datetime import datetime, timezone
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
from price_evidence import build, age_bucket

NOW = datetime(2026,11,21,2,tzinfo=timezone.utc)

class PriceEvidenceTests(unittest.TestCase):
    def test_price5_replay_uses_original_scan_calendar(self):
        import price_freshness as freshness
        at = datetime(2026, 12, 28, 9, tzinfo=timezone.utc)
        row = dict(ticker="A", exchange="Prague", date="2026-12-23",
                   close=100, changePct=1, volume=30, priceStatus="reported")
        for version, expected in (("cash-dec2026-v1", "25"), ("cash-dec2026-jan2027-v2", "25"),
                                  ("cash-dec2026-jan2027-v3", "23")):
            snap = dict(venueCalendar=version, companies=[row])
            out = build(snap, {"tickers": [{"ticker": "A"}]}, at)
            self.assertEqual(out["comparisonDate"], "2026-12-" + expected)
        self.assertEqual(freshness.CALENDAR_VERSION, "cash-dec2026-jan2027-v3")

    def test_retained_same_date_remains_unconfirmed(self):
        rows = [
          {"ticker":"A","exchange":"Oslo","close":100,"changePct":2,"volume":50,"date":"2026-11-20","priceStatus":"retained"},
          {"ticker":"B","exchange":"Oslo","close":101,"changePct":1,"volume":50,"date":"2026-11-20","priceStatus":"reported"},
          {"ticker":"C","exchange":"Oslo","close":102,"changePct":0,"volume":0,"date":"2026-11-20","priceStatus":"reported"},
          {"ticker":"D","exchange":"Paris","close":90,"changePct":1,"volume":20,"date":"2026-11-19","priceStatus":"reported"}]
        watchlist={"tickers":[{"ticker":x,"exchange":"Oslo","mic":"XOSL" if x=="A" else None} for x in ("A","B","C")]+[{"ticker":"D","exchange":"Paris"},{"ticker":"E","exchange":"Paris"}]}
        snapshot={"companies":rows,"priceDiagnostics":{"byExchange":{"Oslo":{"provider_older_session":1,"reported":2},"Paris":{"provider_older_session":0}}}}
        result=build(snapshot,watchlist,NOW)
        self.assertEqual((result["tracked"],result["priced"],result["micProvided"],result["micMissing"]),(5,4,1,4))
        self.assertEqual(result["comparisonDate"],"2026-11-20")
        oslo=result["byExchange"][0]
        self.assertEqual(oslo["quality"],{"comparable":1,"unconfirmed":1,"older":0,"no_volume":1,"unavailable":0})
        self.assertEqual((oslo["retainedTargetDate"],oslo["providerOlderSession"]),(1,1))
        self.assertEqual(result["ageCalendarDays"]["targetDate"],3)
        paris=result["byExchange"][1]
        self.assertEqual((paris["quality"]["older"],paris["quality"]["unavailable"]),(1,1))
    def test_no_provider_diagnostic_is_unknown_not_zero(self):
        r=build({"companies":[]},{"tickers":[{"ticker":"MISS","exchange":"Other"}]},NOW)
        self.assertIsNone(r["byExchange"][0]["providerOlderSession"])
        self.assertEqual(r["byExchange"][0]["quality"]["unavailable"],1)
        self.assertEqual(r["ageCalendarDays"]["unknownOrFuture"],0)
    def test_age_is_calendar_day_distance_not_http_age(self):
        self.assertEqual(age_bucket({"date":"2026-11-20"},"2026-11-20"),"targetDate")
        self.assertEqual(age_bucket({"date":"2026-11-18"},"2026-11-20"),"twoToThreeDays")
        self.assertEqual(age_bucket({"date":"2026-11-21"},"2026-11-20"),"unknownOrFuture")
        self.assertEqual(age_bucket({"date":"bad"},"2026-11-20"),"unknownOrFuture")

    def test_calendar_at_scan_is_used_for_quality_and_text(self):
        import price_freshness as freshness
        at = datetime(2026, 12, 28, 18, tzinfo=timezone.utc)
        cases = [({"priceDiagnostics": {}}, "28", "without holiday"),
                 ({"venueCalendar": "cash-dec2026-v1"}, "28", "December 2026")]
        if hasattr(freshness, "snapshot_calendar"):
            cases.extend([({"venueCalendar": "cash-dec2026-jan2027-v2"}, "24", "January 2027"),
                          ({}, "24", "January 2027")])
        for settings, day, label in cases:
            with self.subTest(settings=settings):
                row = {"ticker": "A", "exchange": "LSE", "close": 100, "volume": 30,
                       "date": "2026-12-" + day, "changePct": 1, "priceStatus": "reported"}
                out = build(dict(settings, companies=[row]), {"tickers": [{"ticker": "A"}]}, at)
                self.assertEqual(out["comparisonDate"], row["date"])
                self.assertEqual(out["byExchange"][0]["quality"]["comparable"], 1)
                self.assertIn(label, out["method"])
                if day == "28":
                    self.assertNotIn("January 2027", out["method"])

    def test_weekday_scan_preserves_legacy_quality_on_oslo_holiday(self):
        row = {"ticker":"A", "exchange":"Oslo", "close":100, "changePct":2, "volume":50,
               "date":"2026-12-24", "priceStatus":"reported"}
        at = datetime(2026, 12, 24, 19, tzinfo=timezone.utc)
        result = build({"companies":[row], "priceDiagnostics":{}}, {"tickers":[{"ticker":"A"}]}, at)
        self.assertEqual(result["comparisonDate"], row["date"])
        self.assertEqual(result["byExchange"][0]["quality"]["comparable"], 1)
        with self.assertRaises(ValueError):
            build({"companies":[row], "venueCalendar":"unknown"}, {"tickers":[{"ticker":"A"}]}, at)
