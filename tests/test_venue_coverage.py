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

    def test_friday_close_survives_monday_open_only_with_evidence(self):
        from price_freshness import prior_comparison_date, price_quality
        at=datetime(2026,12,21,9,tzinfo=timezone.utc)
        target='2026-12-18'
        bars=[dict(date=day,close=30,volume=100) for day in ('2026-12-17',target,'2026-12-21')]
        row=dict(self.row,date='2026-12-21',sessionComplete=False,currency='NOK',priceStatus='reported',
                 previous=dict(date=target,close=30),priorComparisonDate=prior_comparison_date(bars))
        self.assertEqual(completed_quality(row,target,at),'comparable')
        self.assertEqual(price_quality(row,target),'unconfirmed')
        snap=dict(generated=at.isoformat(),companies=[row])
        h=coverage(snap,{'tickers':[row]}, {},at)
        self.assertEqual(h['fromPriorSession']['equities'],1)
        self.assertEqual(h['status'],'coverage_ok')
        for change in (dict(previous=None),dict(previous=dict(date=target,close=0)),dict(date='2026-12-22'),
                       dict(priceStatus='retained'),dict(priorComparisonDate=None),dict(exchange='unknown'),
                       dict(sessionComplete=True),dict(currency=None)):
            self.assertNotEqual(completed_quality(dict(row,**change),target,at),'comparable')
        self.assertNotEqual(completed_quality(row,target,at.replace(hour=17)),'comparable')
        for change in (dict(volume=0),dict(volume=None),dict(close=0),dict(date='2026-12-17')):
            self.assertIsNone(prior_comparison_date([bars[0],dict(bars[1],**change),bars[2]]))
        self.assertIsNone(prior_comparison_date([dict(bars[0],date='2026-12-16'),*bars[1:]]))

    def test_each_leg_requires_previous_venue_close(self):
        at=datetime(2026,12,21,9,tzinfo=timezone.utc)
        day='2026-12-21'
        target='2026-12-18'
        move=dict(date=day,previousDate=target,previousClose=20,changePct=3,method='individual_daily_closes')
        pair=dict(self.pair,priceDate=day,aLatestDate=day,bLatestDate=day,
                  aDailyMove=move,bDailyMove=move,observationStatus='reported')
        self.assertTrue(pair_complete(pair,target,at))
        for change in (dict(bDailyMove=None),dict(aDailyMove=dict(move,previousDate='2026-12-17')),
                       dict(bLatestDate=target),dict(observationStatus='retained'),dict(latestPairEligible=False)):
            self.assertFalse(pair_complete(dict(pair,**change),target,at))
        self.assertFalse(pair_complete(pair,target,at.replace(hour=19)))
