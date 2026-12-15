import sys
import unittest
from datetime import datetime, timezone, timedelta
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
from price_freshness import coverage, coverage_date, completed_quality, pair_complete


class VenueCoverage(unittest.TestCase):
    def setUp(self):
        self.at = datetime(2026,12,15,17,0,tzinfo=timezone.utc)
        self.row = dict(ticker="T",date="2026-12-15",exchange="Oslo",volume=10,changePct=1,close=20,sessionComplete=True)
        self.snap = dict(generated=self.at.isoformat(),companies=[self.row])
        self.pair = dict(a="A.ST",b="B.ST",currency="SEK",priceDate="2026-12-15",
                         aLatestDate="2026-12-15",bLatestDate="2026-12-15",latestPairEligible=True)

    def test_evening_build_and_weekend(self):
        h=coverage(self.snap,{"tickers":[self.row]}, {"shareClasses":[self.pair]},self.at)
        self.assertEqual((h["status"],h["comparablePairs"],h["equities"]["comparable"]),("coverage_ok",1,1))
        self.assertEqual(coverage_date(dict(companies=[self.row]), self.at.replace(day=20)), "2026-12-18")
        self.assertEqual(coverage_date(dict(companies=[self.row]), self.at.replace(month=6,hour=15)), "2026-06-15")

    def test_no_early_or_retained_confirmations(self):
        for changes in (dict(exchange="NYSE"),dict(exchange="Unknown"),dict(sessionComplete=False),dict(priceStatus="retained")):
            self.assertEqual(completed_quality(dict(self.row,**changes),self.row["date"],self.at),"unconfirmed")
        self.assertEqual(completed_quality(dict(self.row,volume=0),self.row["date"],self.at),"no_volume")
        self.assertFalse(pair_complete(self.pair,self.row["date"],self.at.replace(hour=16)))
        self.assertFalse(pair_complete(dict(self.pair,bLatestDate="2026-12-14"),self.row["date"],self.at))

    def test_crossing_close_during_build_and_stale_scan(self):
        snap = dict(self.snap,generated=self.at.replace(hour=15).isoformat())
        self.assertEqual(coverage_date(snap,self.at),"2026-12-14")
        h=coverage(self.snap,{"tickers":[self.row]}, {},self.at+timedelta(days=2))
        self.assertEqual(h["status"],"degraded")
