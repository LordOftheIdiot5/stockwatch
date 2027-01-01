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


class PrivatePriceGapTests(unittest.TestCase):
    def setUp(self):
        self.now = datetime(2027, 1, 1, 12, tzinfo=timezone.utc)
        stamp = self.now.isoformat()
        self.rows = [
            dict(ticker=k, exchange=venue, priceStatus="reported", date=day, currency="NOK", close=20, changePct=1,
                 volume=30, comparisonEligible=True, sessionComplete=True, priceObservedAt=stamp)
            for k, venue, day in (
                ("A", "Oslo", "2026-12-30"), ("B", "Paris", "2026-12-31"),
                ("C", "Stockholm", "2026-11-19"), ("D", "Oslo", "2026-12-30"),
                ("E", "HKSE", "2026-12-31"), ("F", "KSE", "2026-12-30"),
                ("G", "NSE", "2027-01-01"), ("H", "Oslo", "2026-12-30"))]
        self.rows[2]["priceStatus"] = self.rows[4]["priceStatus"] = "retained"
        self.rows[3]["volume"] = 0
        self.rows.extend(dict(ticker=k, exchange="Oslo", priceStatus="unavailable", unavailable=True)
                         for k in ("I", "J"))
        self.snap = dict(generated=stamp, venueCalendar="cash-dec2026-jan2027-v3", tickers=10,
                         companies=self.rows, marketComparisonDate="2026-12-30")
        self.dir = dict(scannedAt=stamp, generation=78, status="reconciled", listings=12, dated=9,
                        history=dict(connected=[], missing=list("ABCDEFGHIJKL"), unknown=[]),
                        excluded=[dict(id="L", scanned=False, effective="2026-12-01", reason="delisted",
                                       source="https://example.org/delisting")],
                        missing=[dict(id=k, scanned=k=="I", observedAt=stamp) for k in ("I","K")],
                        scannerFallbacks=[dict(id="J", issuer="J", source="TMX Money", date="2026-12-31")],
                        retained=[dict(id=r["ticker"], issuer=r["ticker"], source="Scan", date=r["date"])
                                  for r in self.rows if r["priceStatus"] == "retained"])
        self.queue = dict(generated=stamp, comparisonDate="2026-12-30", directoryRecovery=self.dir)

    def review(self):
        from price_evidence import review_price_gaps
        return review_price_gaps(self.snap, self.queue, self.now)

    def test_cross_session_coverage_never_changes_existing_counts(self):
        watch = {"tickers": self.rows}
        before = build(self.snap, watch, self.now)
        report = self.review()
        self.assertEqual(report["scanner"], dict(venue_current=4, no_volume=1, older=1, retained=1,
                                                calendar_unknown=1, missing=1, evidence_elsewhere=1))
        self.assertEqual(report["laterVenueCurrent"], 2)
        self.assertEqual(report["comparison"]["comparable"], 2)
        self.assertEqual(report["directory"], dict(missing=2, inactive=1, evidenceElsewhere=1,
                                                  missingOutsideScan=1, retained=2, fallbackOlder=0, fallbackRetained=0))
        self.assertFalse(report["publicPublication"])
        self.assertEqual(before, build(self.snap, watch, self.now))
        self.assertTrue(all("close" not in r for r in report["rows"]))

    def test_mixed_and_duplicated_receipts_stop(self):
        from unittest.mock import patch
        for row, change in ((self.queue, {"generated": "2027-01-01T11:00:00+00:00"}),
                            (self.dir, {"scannedAt": "2026-12-31T09:00:00Z"}),
                            (self.snap, {"venueCalendar": "unknown"}),
                            (self.queue, {"comparisonDate": "2026-12-31"}),
                            (self.rows[0], {"ticker": "B"}),
                            (self.dir["missing"][0], {"id": "L"}),
                            (self.dir["excluded"][0], {"effective": "2028-01-01"}),
                            (self.dir["scannerFallbacks"][0], {"source": "Scan"}),
                            (self.dir["retained"][0], {"date": "2026-12-31"}),
                            (self.dir["history"], {"unknown": ["L"]})):
            with self.subTest(change=change), patch.dict(row, change), self.assertRaises(ValueError):
                self.review()

    def test_old_fallback_keeps_date_but_never_adds_evidence(self):
        self.dir["scannerFallbacks"][0]["date"] = "2026-11-01"
        result = self.review()
        item = next(r for r in result["rows"] if r["ticker"] == "J")
        self.assertEqual((item["reason"], item["alternativeDate"]), ("fallback_older", "2026-11-01"))
        self.assertEqual(result["directory"]["evidenceElsewhere"], 0)
        self.assertEqual(result["scanner"]["venue_current"], 4)

    def test_retained_fallback_does_not_validate_a_move(self):
        self.dir["retained"].append(self.dir["scannerFallbacks"][0].copy())
        item = next(r for r in self.review()["rows"] if r["ticker"] == "J")
        self.assertEqual((item["reason"], item["retained"], item["comparison"]),
                         ("fallback_retained", True, "unavailable"))
        self.dir["retained"][-1]["source"] = "Other"
        with self.assertRaises(ValueError):
            self.review()

    def test_unproven_completion_never_counts(self):
        from unittest.mock import patch
        for attrs in (dict(priceObservedAt=None), dict(comparisonEligible=None), dict(sessionComplete=None),
                      dict(sessionComplete=False), dict(priceStatus="unknown"), dict(volume=-1)):
            with self.subTest(attrs=attrs), patch.dict(self.rows[1], attrs):
                self.assertEqual(self.review()["laterVenueCurrent"], 1)


class FullPriceRoutesTests(unittest.TestCase):
    def setUp(self):
        self.now = datetime(2027, 1, 1, 12, tzinfo=timezone.utc)
        stamp = self.now.isoformat()
        day = "2026-12-30"
        self.snap = dict(generated=stamp, venueCalendar="cash-dec2026-jan2027-v3", tickers=1,
                         marketComparisonDate=day, companies=[
                             dict(ticker="A", exchange="Oslo", close=20, volume=30, changePct=1,
                                  priceStatus="reported", priceObservedAt=stamp, currency="NOK",
                                  date=day, sessionComplete=True, comparisonEligible=True)])
        companies = [dict(id="first", kind="listed", listingIds=["A","B"]),
                     dict(id="second", kind="listed", listingIds=["C"]),
                     dict(id="third", kind="listed", listingIds=["D"]),
                     dict(id="unlisted:fourth", kind="unlisted", listingIds=[])]
        identity = dict(generation=5, payloadHash="a"*64)
        self.directory = dict(**identity, companies=companies,
                              coverage=dict(generation=5, listed=3, unlisted=1, total=4))
        self.news = dict(official=identity.copy(), rotation=["B","C","D"], queries=dict(B={}, C={}, D={}),
                         generated=stamp, listings=3)
        self.unlisted = dict(attemptedAt=stamp, rotation=["fourth"], coverage=dict(fourth={}))
        alt = dict(id="C", issuer="second", source="Other", date="2026-12-29")
        self.selected = dict(**identity, scannedAt=stamp, membership=[
            [r["id"], r["kind"], r["listingIds"].copy()] for r in companies], rows=[
                dict(id="A", issuer="first", source="Scan", date=day, retained=False),
                dict(alt, retained=True)])
        self.recovery = dict(status="reconciled", generation=5, scannedAt=stamp, listings=4, dated=2,
                             history=dict(connected=[], missing=list("ABCD"), unknown=[]),
                             scannerFallbacks=[], retained=[alt], reviewStatus="review",
                             missing=[dict(id="B", issuer="first", scanned=False, observedAt=stamp,
                                           conflict=False, otherClassPriced=True, review=dict(action="shareClass"))],
                             excluded=[dict(id="D", issuer="third", scanned=False, reason="delisted",
                                            source="https://example.org/notice", effective=day, otherClassPriced=False)])
        self.queue = dict(generated=stamp, comparisonDate=day, directoryRecovery=self.recovery)
        self.inventory = dict(status="reconciled", generation=5, scannedAt=stamp, listings=4, dated=2,
                              companies=4, listed=3, unlisted=1, scanned=1, missing=2, retained=1,
                              pricedCompanies=2, noPricedClass=1, filledElsewhere=0,
                              sourceDates={"Scan": {day: 1}, "Other": {"2026-12-29": 1}})
        self.score = dict(directory=self.inventory, generated=stamp, comparisonDate=day,
                          calendarVersion=self.snap["venueCalendar"])

    def report(self):
        from unittest.mock import patch
        import price_evidence as m
        with patch.object(m, "_selected_dates", return_value=self.selected):
            return m.review_price_routes(self.snap, self.queue, self.now, score=self.score, directory=self.directory,
                                         news=self.news, unlisted=self.unlisted)

    def test_distinct_routes_and_no_sibling_price(self):
        result = self.report()
        self.assertEqual(result["coverage"]["partialCoverage"], 1)
        self.assertEqual(result["gapActions"], dict(shareClass=1, retired=1))
        self.assertEqual(result["newsRoutes"]["rotation"], 3)
        first, second, third, fourth = result["rows"]
        self.assertEqual(first["datedClasses"], 1)
        a, b = first["listings"]
        self.assertEqual((a["status"], a["newsRoute"]), ("venue_current", "scanner"))
        self.assertEqual((b["status"], b["newsRoute"], b["date"]), ("missing", "rotation", None))
        self.assertTrue(b["nextCheck"])
        self.assertEqual(second["listings"][0]["status"], "retained_elsewhere")
        self.assertEqual(third["listings"][0]["status"], "inactive")
        self.assertTrue(fourth["newsOnly"])
        self.assertFalse(fourth["listings"])
        self.assertNotIn("close", str(result))
        self.assertFalse(result["publicPublication"])

    def test_mixed_sources_and_crossed_ids_stop(self):
        from unittest.mock import patch
        for doc, attrs in ((self.directory, dict(generation=4)), (self.inventory, dict(scannedAt="old")),
                           (self.score, dict(calendarVersion="old")), (self.news["official"], dict(payloadHash="b"*64)),
                           (self.news, dict(rotation=["A","B","C"])), (self.unlisted, dict(coverage={})),
                           (self.directory["companies"][0], dict(listingIds=["A","C"])),
                           (self.selected["rows"][1], dict(issuer="first")),
                           (self.selected["rows"][1], dict(retained=False)),
                           (self.recovery["missing"][0], dict(otherClassPriced=False)),
                           (self.inventory, dict(sourceDates={})), (self.selected, dict(rows=self.selected["rows"]*2))):
            with self.subTest(attrs=attrs), patch.dict(doc, attrs), self.assertRaises(ValueError):
                self.report()
