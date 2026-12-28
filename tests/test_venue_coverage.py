import sys
import unittest
from datetime import datetime, timezone, timedelta
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
from price_freshness import coverage, coverage_date, completed_quality, pair_complete


class CalendarExceptions(unittest.TestCase):
    def test_two_different_prior_sessions_and_legacy_replay(self):
        from price_freshness import venue_completed_date, CALENDAR_VERSION
        at=datetime(2026,12,28,13,11,tzinfo=timezone.utc)
        early=["Oslo","Stockholm","Copenhagen","Helsinki","Milan","XETRA"]
        later=["NYSE","NasdaqGS","Paris","Brussels","Amsterdam","Irish"]
        for venue in early+later:
            self.assertEqual(venue_completed_date(venue,at),"2026-12-23" if venue in early else "2026-12-24")
        self.assertEqual(venue_completed_date("unknown",at),"2026-12-25")
        snap=dict(companies=[dict(exchange=x) for x in early+later[:3]],priceDiagnostics={})
        self.assertEqual(coverage_date(snap,at),"2026-12-25")
        self.assertEqual(coverage_date(dict(snap,venueCalendar=CALENDAR_VERSION),at),"2026-12-23")
        with self.assertRaises(ValueError):coverage_date(dict(snap,venueCalendar="unknown"),at)

    def test_legacy_row_and_alert_gates(self):
        from price_freshness import current_alerts
        at=datetime(2026,12,24,19,tzinfo=timezone.utc)
        rows=[dict(ticker=str(i),exchange="Oslo",date="2026-12-24",volume=1,close=20,
                   changePct=1,priceStatus="reported") for i in range(10)]
        snap=dict(companies=rows,priceDiagnostics={},alerts=[dict(fresh=True,kind="price",ticker="0",
                  key="px:0:2026-12-24"),dict(kind="news",fresh=True)])
        self.assertEqual(coverage(snap,{"tickers":rows},{},at)["equities"]["comparable"],10)
        for exchange,complete,count in (("Oslo",True,1),("NYSE",False,1),("NYSE",True,2)):
            for row in rows:row.update(exchange=exchange,sessionComplete=complete)
            self.assertEqual(len(current_alerts(snap,at.replace(hour=23))),count)
        rows[-1]["comparisonEligible"]=False
        self.assertEqual(len(current_alerts(snap,at.replace(hour=23))),1)

    def test_completed_move_requires_valid_previous_session(self):
        from price_freshness import valid_move
        for previous,volume,expected in ((25,10,False),(22,10,False),(23,0,False),(23,10,True)):
            bars=[dict(date=f"2026-12-{previous}",volume=volume),dict(date="2026-12-28")]
            self.assertEqual(valid_move(bars,"Oslo"),expected)

    def test_local_early_cutoffs_and_year_end(self):
        from price_freshness import venue_completed_date
        for exchange,day,hour,minute in (("NYSE",24,18,10),("NasdaqGM",24,18,10),
                                        ("XETRA",30,14,0),("Irish",24,12,35)):
            at=datetime(2026,12,day,hour,minute,tzinfo=timezone.utc)
            self.assertEqual(venue_completed_date(exchange,at),at.date().isoformat())
            self.assertLess(venue_completed_date(exchange,at-timedelta(seconds=1)),at.date().isoformat())
        self.assertEqual(venue_completed_date("Oslo",at.replace(day=31,hour=21)),"2026-12-30")
        self.assertEqual(venue_completed_date("Oslo",datetime(2026,6,15,14,25,tzinfo=timezone.utc)),"2026-06-15")

    def test_calendar_proves_adjacency_only_for_the_right_market(self):
        from price_freshness import prior_comparison_date, market_session_baseline
        bars=[dict(date=f"2026-12-{day}",close=20,volume=10) for day in (22,23,28)]
        self.assertEqual(prior_comparison_date(bars,"Oslo"),"2026-12-23")
        for venue in ("NYSE","unknown",None):
            self.assertIsNone(prior_comparison_date(bars,venue))
        for idx,change in [(0,dict(volume=0)),(1,dict(priceStatus="retained")),
                          (1,dict(sessionComplete=False)),(2,dict(volume=0))]:
            bad=[dict(b) for b in bars]
            bad[idx].update(change)
            self.assertIsNone(prior_comparison_date(bad,"Oslo"))
        self.assertIsNone(prior_comparison_date(bars[1:],"Oslo"))
        at=datetime(2026,12,28,13,tzinfo=timezone.utc)
        row=dict(bars[2],exchange="Oslo",currency="NOK",sessionComplete=False,priceStatus="reported",
                 previous=bars[1],changePct=1,priorComparisonDate=bars[1]["date"])
        self.assertEqual(completed_quality(row,"2026-12-23",at),"comparable")
        self.assertEqual(market_session_baseline([row]*11,at),(None,0,None))
        for patch in (dict(volume=0),dict(priceStatus="retained"),dict(date="2026-12-24")):
            self.assertNotEqual(completed_quality(dict(row,**patch),"2026-12-23",at),"comparable")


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
