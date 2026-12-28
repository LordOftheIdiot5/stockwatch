"""B1/F1: the headline market move uses each venue's own completed session."""
import sys
import unittest
from datetime import datetime, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
from price_freshness import market_session_baseline, venue_completed_date  # noqa: E402


def row(exchange, day, pct, volume=100, status="reported"):
    return {"exchange": exchange, "date": day, "close": 10, "changePct": pct,
            "volume": volume, "priceStatus": status}


class VenueCompletedDate(unittest.TestCase):
    def test_madrid_half_day_keeps_the_buffer_and_legacy_cutoff(self):
        for day in (24, 31):
            at = datetime(2026, 12, day, 13, 10, tzinfo=timezone.utc)
            self.assertLess(venue_completed_date("MCE", at.replace(minute=9)), at.date().isoformat())
            self.assertEqual(venue_completed_date("MCE", at), at.date().isoformat())
            self.assertLess(venue_completed_date("MCE", at, calendar="cash-dec2026-jan2027-v2"),
                            at.date().isoformat())
            self.assertLess(venue_completed_date("Vienna", at), at.date().isoformat())

    def test_after_european_close_same_day(self):
        now = datetime(2026, 12, 14, 17, 7, tzinfo=timezone.utc)  # Monday
        self.assertEqual(venue_completed_date("Stockholm", now), "2026-12-14")
        self.assertEqual(venue_completed_date("Oslo", now), "2026-12-14")
        self.assertEqual(venue_completed_date("Helsinki", now), "2026-12-14")
        # New York is still open: its last completed session is Friday.
        self.assertEqual(venue_completed_date("NYSE", now), "2026-12-11")

    def test_before_close_and_weekend(self):
        self.assertEqual(venue_completed_date("XETRA", datetime(2026, 12, 14, 12, tzinfo=timezone.utc)), "2026-12-11")
        self.assertEqual(venue_completed_date("Paris", datetime(2026, 12, 13, 12, tzinfo=timezone.utc)), "2026-12-11")

    def test_unknown_venue_keeps_conservative_cutoff(self):
        now = datetime(2026, 12, 14, 17, 7, tzinfo=timezone.utc)
        self.assertEqual(venue_completed_date("Nowhere", now), "2026-12-11")
        self.assertEqual(venue_completed_date(None, now), "2026-12-11")


class MarketSessionBaseline(unittest.TestCase):
    def test_evening_uses_todays_completed_session(self):
        # The 14 Dec 17:07 UTC scan: 150 rows reported for Monday, two
        # stragglers still on Friday. The old cutoff kept only the stragglers.
        now = datetime(2026, 12, 14, 17, 7, tzinfo=timezone.utc)
        rows = [row("Stockholm", "2026-12-14", 1.0)] * 80 + [row("XETRA", "2026-12-14", -1.0)] * 70
        rows += [row("Oslo", "2026-12-11", 50.0), row("Milan", "2026-12-11", -50.0)]
        market, size, session = market_session_baseline(rows, now)
        self.assertEqual((size, session), (150, "2026-12-14"))
        self.assertEqual(market, 1.0)

    def test_sessions_are_never_pooled(self):
        now = datetime(2026, 12, 14, 17, 7, tzinfo=timezone.utc)
        rows = [row("Stockholm", "2026-12-14", 2.0)] * 12 + [row("NYSE", "2026-12-11", -9.0)] * 11
        self.assertEqual(market_session_baseline(rows, now), (2.0, 12, "2026-12-14"))

    def test_january_us_holiday_and_europe_are_separate(self):
        at=datetime(2027,1,18,23,tzinfo=timezone.utc)
        us=("NYSE","NasdaqGS","NasdaqGM","NasdaqCM")
        for venue in us:
            self.assertEqual(venue_completed_date(venue,at),"2027-01-15")
        rows=[row(v,"2027-01-18",99) for v in us]*6
        rows.extend([row("Oslo","2027-01-18",3)]*10)
        rows.extend([row("NYSE","2027-01-15",1)]*9)
        self.assertEqual(market_session_baseline(rows,at),(3,10,"2027-01-18"))
        self.assertEqual(venue_completed_date("NYSE",at.replace(day=19,hour=21,minute=9)),"2027-01-15")
        self.assertEqual(venue_completed_date("NYSE",at.replace(day=19,hour=21,minute=10)),"2027-01-19")

    def test_intraday_bars_do_not_count(self):
        now = datetime(2026, 12, 14, 12, tzinfo=timezone.utc)
        rows = [row("Stockholm", "2026-12-14", 3.0)] * 100 + [row("Oslo", "2026-12-11", 1.0)] * 2
        self.assertEqual(market_session_baseline(rows, now), (None, 2, "2026-12-11"))

    def test_retained_and_zero_volume_excluded(self):
        now = datetime(2026, 12, 14, 23, tzinfo=timezone.utc)
        rows = [row("Paris", "2026-12-14", 1.0)] * 10
        rows += [row("Paris", "2026-12-14", 99.0, status="retained"), row("Paris", "2026-12-14", -99.0, volume=0)]
        self.assertEqual(market_session_baseline(rows, now), (1.0, 10, "2026-12-14"))

    def test_empty(self):
        self.assertEqual(market_session_baseline([], datetime(2026, 12, 14, tzinfo=timezone.utc)), (None, 0, None))


class ScanMarketBaseline(unittest.TestCase):
    def setUp(self):
        import scan
        self.scan = scan

    def test_daytime_keeps_previous_baseline_for_the_same_session(self):
        now = datetime(2026, 12, 14, 12, tzinfo=timezone.utc)
        rows = [row("Stockholm", "2026-12-14", 3.0)] * 100
        prev = {"generated": "2026-12-11T22:07:00+00:00", "marketPct": 0.4,
                "marketSampleSize": 140, "marketComparisonDate": "2026-12-11"}
        self.assertEqual(self.scan.market_baseline(rows, prev, now),
                         (0.4, 140, "2026-12-11", "2026-12-11T22:07:00+00:00"))
        # Carried again an hour later: the original scan stays named.
        again = {**prev, "generated": "2026-12-14T12:07:00+00:00",
                 "marketBaselineCarriedFrom": "2026-12-11T22:07:00+00:00"}
        self.assertEqual(self.scan.market_baseline(rows, again, now)[3], "2026-12-11T22:07:00+00:00")

    def test_no_carry_from_another_session(self):
        now = datetime(2026, 12, 14, 12, tzinfo=timezone.utc)
        rows = [row("Stockholm", "2026-12-14", 3.0)] * 100
        prev = {"generated": "x", "marketPct": 0.4, "marketSampleSize": 140, "marketComparisonDate": "2026-12-10"}
        self.assertEqual(self.scan.market_baseline(rows, prev, now), (None, 0, "2026-12-11", None))

    def test_fresh_baseline_wins(self):
        now = datetime(2026, 12, 14, 17, 7, tzinfo=timezone.utc)
        rows = [row("Stockholm", "2026-12-14", 1.5)] * 20
        prev = {"generated": "x", "marketPct": 0.4, "marketSampleSize": 140, "marketComparisonDate": "2026-12-11"}
        self.assertEqual(self.scan.market_baseline(rows, prev, now), (1.5, 20, "2026-12-14", None))


if __name__ == "__main__":
    unittest.main()
