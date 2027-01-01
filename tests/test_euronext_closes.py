import sys
import unittest
from datetime import date, datetime, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
import euronext_closes as E  # noqa: E402
import registry_isin as R  # noqa: E402

BYG = "NO0003087603"
CSV = ('\ufeff"Historical Data"\n"From 05/12/2026 to 19/12/2026"\n' + BYG + '\n'
       'Date;Open;High;Low;Last;Close;"Number of Shares";"Number of Trades";Turnover;vwap\n'
       '17/12/2026;26.00;26.20;24.60;26.20;26.20;17143;19;438794;25.5961\n'
       '18/12/2026;24.80;26.00;24.20;24.20;24.20;105;6;2599;24.7543\n'
       '16/12/2026;-;-;-;-;-;0;0;0;-\n')


class Parse(unittest.TestCase):
    def test_rows_newest_first(self):
        rows = E.parse(CSV, BYG)
        self.assertEqual([r["date"] for r in rows], ["2026-12-18", "2026-12-17"])
        self.assertEqual(rows[0]["close"], 24.2)

    def test_wrong_isin_or_shape(self):
        with self.assertRaises(ValueError):
            E.parse(CSV, "NO0010360266")
        with self.assertRaises(ValueError):
            E.parse("<html>blocked</html>", BYG)


class Targets(unittest.TestCase):
    INV = {"registry:XOSL:BBG000CHFBZ9": {"mic": "XOSL", "isin": None},
           "EN.PA": {"mic": "XPAR", "isin": "FR0000120503"},
           "SAP.DE": {"mic": "XETR", "isin": "DE0007164600"},
           "ref:XOSL:EQNR": {"mic": "XOSL", "isin": "NO0010096985"}}
    REG = {"registry:XOSL:BBG000CHFBZ9": {"isin": BYG, "currency": "NOK"}}

    def test_only_unpriced_euronext_listings_with_isin(self):
        t = E.targets(self.INV, self.REG, priced={"ref:XOSL:EQNR"})
        self.assertEqual([x["listingId"] for x in t], ["EN.PA", "registry:XOSL:BBG000CHFBZ9"])
        self.assertEqual(t[1]["mics"], ["XOSL", "XOAS", "MERK"])
        self.assertEqual(t[0]["mics"], ["XPAR"])

    def test_collect_tries_oslo_segments_and_keeps_previous(self):
        calls = []

        def fetcher(isin, mic, today):
            calls.append(mic)
            return E.parse(CSV, isin) if mic == "MERK" else []
        rows, failed = E.collect([{"listingId": "x", "isin": BYG, "mics": ["XOSL", "XOAS", "MERK"], "currency": None}],
                                 date(2026, 12, 19), fetcher, pause=0)
        self.assertEqual(calls, ["XOSL", "XOAS", "MERK"])
        self.assertEqual(failed, [])
        r = rows[0]
        self.assertEqual((r["mic"], r["currency"], r["close"], r["previous"]), ("MERK", "NOK", 24.2, {"date": "2026-12-17", "close": 26.2}))
        self.assertEqual(r["changePct"], -7.63)

    def test_failed_listing_keeps_recent_row_only(self):
        old = {"rows": [{"listingId": "a", "date": "2026-12-10", "close": 1.0},
                        {"listingId": "b", "date": "2026-10-01", "close": 1.0}]}
        rows = E.merge([], old, ["a", "b"], date(2026, 12, 19))
        self.assertEqual([(r["listingId"], r["priceStatus"]) for r in rows], [("a", "retained")])
        doc = E.document(rows, datetime(2026, 12, 19, tzinfo=timezone.utc))
        self.assertEqual((doc["source"], doc["session"], doc["coverage"]["retained"]), ("Euronext", "2026-12-10", 1))


class RegistryIsin(unittest.TestCase):
    def test_build_keeps_verified_and_rejects_duplicates(self):
        rows = [{"id": "registry:XOSL:F1", "name": "A ASA", "mic": "XOSL", "figi": "F1"},
                {"id": "registry:XOSL:F2", "name": "B ASA", "mic": "XOSL", "figi": "F2"}]
        prev = {"records": [{"listingId": "registry:XOSL:F1", "figi": "F1", "registryMic": "XOSL", "isin": BYG, "status": "verified"}]}
        seen = []

        def resolver(lid, name, mic, figi):
            seen.append(lid)
            return {"listingId": lid, "figi": figi, "registryName": name, "registryMic": mic, "isin": None,
                    "status": "unresolved", "reason": "no_firds_candidate"}
        doc = R.build(rows, prev, datetime(2026, 12, 20, tzinfo=timezone.utc), resolver)
        self.assertEqual(seen, ["registry:XOSL:F2"])
        self.assertEqual((doc["verified"], doc["unresolved"]), (1, 1))

        def dup(lid, name, mic, figi):
            return {"listingId": lid, "figi": figi, "registryMic": mic, "isin": BYG, "status": "verified"}
        with self.assertRaises(ValueError):
            R.build(rows, None, datetime(2026, 12, 20, tzinfo=timezone.utc), dup)


class Recovery(unittest.TestCase):
    now = datetime(2026, 12, 28, 14, tzinfo=timezone.utc)
    lid = "registry:XOSL:BBG000CHFBZ9"

    def setUp(self):
        self.inventory = {self.lid: {"mic": "XOSL", "isin": BYG}}
        self.issuer = {"kind": "listed", "id": self.lid, "listingIds": [self.lid], "mic": "XOSL", "isin": BYG}
        self.row = dict(E.parse(CSV, BYG)[0], listingId=self.lid, inventoryIsin=BYG, currency="NOK", mic="XOSL")
        self.feed = {"schemaVersion": 1, "source": "Cboe Europe", "session": "2026-12-24",
                     "rows": [], "retained": [self.row]}

    def plan(self, *, now=None, scanned=None):
        return E.plan(E.targets(self.inventory, {}, set()), self.inventory, {self.lid}, now or self.now,
                      signals={"companies": scanned or []}, cboe=self.feed, directory={"companies": [self.issuer]})

    def test_after_holiday_close_and_positive_scanner(self):
        self.row["date"] = "2026-12-23"
        self.assertEqual(self.plan(), [])
        after = self.now.replace(hour=19)
        target, = self.plan(now=after)
        self.assertEqual((target["mics"], target["through"]), (["XOSL"], "2026-12-28"))
        self.assertEqual(self.plan(now=after, scanned=[{"ticker": self.lid, "close": 1}]), [])
        self.feed["rows"] = [self.row]
        self.assertEqual(self.plan(now=after), [])

    def test_exact_identity_and_listing_status(self):
        for patch in ({"mic": "MERK"}, {"currency": "EUR"}, {"inventoryIsin": "NO0010096985"},
                      {"date": "2026-12-24"}, {"date": "2026-12-19"}, {"date": "2026-02-29"}, {"close": True}):
            with self.subTest(patch=patch):
                self.feed["retained"] = [self.row | patch]
                self.assertEqual(self.plan(), [])
        self.feed["retained"] = [self.row]
        self.issuer["listingEvents"] = [{"listingId": self.lid, "status": "delisted"}]
        self.assertEqual(self.plan(), [])

    def test_registry_conflict_or_duplicate_does_not_probe(self):
        for patch in ({"currency": "EUR"}, {"registryMic": "XOAS"}, {"isin": "NO0010096985"}):
            self.assertEqual(E.targets(self.inventory, {self.lid: patch}, set()), [])
        self.inventory["other"] = self.inventory[self.lid]
        self.assertEqual(self.plan(), [])

    def test_rotation_keeps_missing_first_and_reserves_a_turn(self):
        from datetime import timedelta
        target, = self.plan()
        missing = {"listingId": "missing"}
        overdue = [dict(target, listingId=str(i)) for i in range(44)]
        seen = set()
        for offset in range(70):
            day = self.now.date() + timedelta(days=offset)
            if day.weekday() >= 5:
                continue
            batch = E.ordered_recovery(overdue + [missing], day)
            self.assertEqual(batch[0], missing)
            self.assertEqual(len(set(t["listingId"] for t in batch)), E.RECOVERY_BUDGET + 1)
            seen.update(t["listingId"] for t in batch[1:])
        self.assertEqual(seen, {t["listingId"] for t in overdue})

    def test_no_rollback_no_wrong_segment_or_holiday(self):
        calls = []
        def run(prior, *bars):
            def fetch(isin, mic, day):
                calls.append((isin, mic))
                return bars
            return E.refresh(self.plan(), prior, self.now.date(), fetch, 0)[0]
        bar = E.parse(CSV, BYG)[0]
        self.assertEqual(run(None, bar), [])
        self.assertEqual(run(None, dict(bar, date="2026-12-24")), [])
        rows = run(None, dict(bar, date="2026-12-22"))
        prior = E.document(rows, self.now)
        for candidate in (dict(bar, date="2026-12-21"), dict(bar, date="2026-12-22", close=24.8)):
            self.assertEqual(run(prior, candidate), [dict(rows[0], priceStatus="retained")])
        self.assertEqual(calls, [(BYG, "XOSL")] * 5)

    def test_conflicting_daily_values_are_never_chosen_by_order(self):
        self.assertEqual(E.parse(CSV + "18/12/2026;24.80;26;24;25;25\n", BYG), [])



class ParisReview(unittest.TestCase):
    now = datetime(2027, 1, 1, 16, tzinfo=timezone.utc)

    def setUp(self):
        self.inventory = {}
        self.registry = {}
        self.signals = {"companies": []}
        self.directory = {"companies": []}
        self.previous = {"source": "Euronext", "schemaVersion": 1, "rows": []}
        self.cboe = {"source": "Cboe Europe", "schemaVersion": 1, "session": "2026-12-31",
                     "generated": "2027-01-01T12:00:00Z", "rows": [], "retained": []}
        for lid, (isin, figi) in E._PARIS_REVIEW.items():
            self.inventory[lid] = dict(id=lid, mic="XPAR", isin=isin, figi=figi, identityStatus="isin_and_mic")
            self.directory["companies"].append(dict(id=lid, kind="listed", mic="XPAR", isin=isin,
                                                    listingIds=[lid], aliases=[isin, figi]))
            self.cboe["retained"].append(dict(listingId=lid, mic="XPAR", inventoryIsin=isin,
                                               date="2026-12-30", open=2, high=3, low=1, close=2,
                                               currency="EUR"))
        self.lid = "ref:XPAR:BNP"

    def preview(self):
        return E.review_paris_recovery(self.inventory, self.registry, set(E._PARIS_REVIEW), self.now,
                                        signals=self.signals, directory=self.directory,
                                        cboe=self.cboe, previous=self.previous)

    def test_review_only_does_not_change_live_planning(self):
        from unittest.mock import patch
        with patch.object(E, "fetch", side_effect=AssertionError("network not allowed")):
            result = self.preview()
        self.assertEqual(result["review"], ["ref:XPAR:BNP", "ref:XPAR:TTE"])
        self.assertEqual(result["through"], "2026-12-31")
        self.assertEqual(result["requests"], 0)
        self.assertEqual(E.RECOVERY_BUDGET, 8)
        self.assertFalse(result["activation"])
        self.assertNotIn("XPAR", E.RECOVERY_VENUES)
        self.assertEqual(E.plan(E.targets(self.inventory, self.registry, set()),
                                self.inventory, set(E._PARIS_REVIEW), self.now,
                                signals=self.signals, cboe=self.cboe, directory=self.directory), [])

    def test_exact_primary_identity_only(self):
        for obj, changes in [
            (self.inventory[self.lid], {"figi": "wrong", "id": "other", "currency": "USD", "mic": "XAMS",
                                        "verified": False, "identityStatus": "unverified"}),
            (self.directory["companies"][0], {"kind": "unlisted", "mic": "XAMS", "isin": BYG, "revoked": True,
                                               "listingIds": [self.lid, "secondary"],
                                               "listingEvents": [{"listingId": self.lid, "status": "retired"}]}),
            (self.cboe["retained"][0], {"inventoryIsin": BYG, "mic": "XAMS", "open": True,
                                         "currency": "USD", "sessionComplete": False, "date": "2026-12-31"})]:
            for key, value in changes.items():
                with self.subTest(key=key, value=value):
                    old = obj.copy()
                    obj[key] = value
                    self.assertNotIn(self.lid, self.preview()["review"])
                    obj.clear()
                    obj.update(old)
        self.registry[self.lid] = {"isin": BYG}
        self.assertNotIn(self.lid, self.preview()["review"])

    def test_no_duplicates_missing_identity_or_existing_quotes(self):
        for group, row in [(self.cboe["rows"], self.cboe["retained"][0]),
                           (self.directory["companies"], self.directory["companies"][0]),
                           (self.signals["companies"], {"ticker": self.lid}),
                           (self.previous["rows"], {"listingId": self.lid})]:
            group.append(row)
            self.assertNotIn(self.lid, self.preview()["review"])
            group.pop()

    def test_stale_future_and_incomplete_dates(self):
        for key, bad in (("session", "2026-12-30"), ("session", "2027-01-01"),
                         ("generated", "2026-12-31T08:10:00Z"), ("generated", "2027-01-02T00:00:00Z")):
            old = self.cboe[key]
            self.cboe[key] = bad
            with self.assertRaises(ValueError):
                self.preview()
            self.cboe[key] = old
        for day in ("2026-12-25", "2026-12-27", "2027-01-01", "not-a-date"):
            self.cboe["retained"][0]["date"] = day
            self.assertNotIn(self.lid, self.preview()["review"])

    def test_missing_first_and_shared_cap(self):
        from unittest.mock import patch
        base = [{"listingId": "missing"}] + [
            {"listingId": f"oslo-{i}", "recoveryAfter": "2026-12-29", "through": "2026-12-30"}
            for i in range(9)]
        with patch.object(E, "plan", return_value=base):
            result = self.preview()
        self.assertEqual(result["queue"][0], "missing")
        self.assertEqual(len(result["queue"]), 1 + E.RECOVERY_BUDGET)
        self.assertEqual(set(result["review"] + result["deferred"]), set(E._PARIS_REVIEW))
        self.assertGreater(len(result["deferred"]), 0)


class LumiReview(unittest.TestCase):
    def setUp(self):
        self.now = datetime(2026, 12, 31, 11, tzinfo=timezone.utc)
        self.lid = "registry:XOSL:BBG00Z5NB325"
        self.isin = "NO0010927288"
        self.reference = "https://live.euronext.com/en/review/Oslo/MERK"
        self.oslo = dict(schemaVersion=1, reviewed="2026-12-04", records=[dict(
            listingId=self.lid, registryFigi="BBG00Z5NB325", registryMic="XOSL",
            registryName="LUMI EDUCATION GROUP AS", identityStatus="reviewed_exchange_issuer_match",
            quoteEligibility="segment_source_review_required", mic="MERK", isin=self.isin,
            currency="NOK", symbol="LUMI", source=self.reference)])
        stamp = "2026-12-31T10:00:00Z"
        self.gap = dict(id=self.lid, issuer=self.lid, mic="XOSL", figi="BBG00Z5NB325",
                        isin=None, observedAt=stamp, conflict=False, review=dict(
                            action="segment", segment=dict(mic="MERK", isin=self.isin, reviewed="2026-12-04")))
        self.recovery = dict(status="reconciled", reviewStatus="review", generation=3,
                             scannedAt=stamp, listings=1, dated=0, missing=[self.gap], excluded=[])
        # Fictional confirmations and bars. No provider data in the fixtures.
        self.record = dict(listingId=self.lid, issuer="LUMI EDUCATION GROUP AS", isin=self.isin,
                           mic="XOSL", segmentMic="MERK", exchangeSymbol="LUMI", currency="NOK",
                           shareClass="ordinary", checkedAt="2026-12-31",
                           source=self.reference, status="verified_current")
        self.instrument = dict(self.record, instrumentId=self.isin+"-MERK",
                               source=E.PAGE.format(isin=self.isin, mic="MERK"))
        url = E.URL.format(isin=self.isin, mic="MERK", start="2026-12-17", end="2026-12-31")
        self.line = "30/12/2026;95;105;90;98;100;21;2;2100;100\n"
        self.header = CSV.replace(BYG, self.isin).split("17/12/2026;")[0]
        self.download = dict(requestedUrl=url, responseUrl=url, redirected=False, status=200,
                             retrievedAt=self.now, body=(self.header + self.line).encode())

    def review(self, **patch):
        return E.private_lumi_review(self.recovery, {}, {}, self.oslo, [self.record],
                                     self.instrument, dict(self.download, **patch), now=self.now)

    def test_exact_segment_only_and_no_new_targets_or_prices(self):
        from unittest.mock import patch
        from cboe_public import tracked
        before = E.planned_targets(tracked(), R.isin_map(), E.priced_elsewhere(), self.now, E.targets)
        with patch("urllib.request.urlopen", side_effect=AssertionError("network")):
            result = self.review()
        self.assertEqual(result, dict(listingId=self.lid, segmentMic="MERK", session="2026-12-30",
                                     nextCheck="permission", rights=dict.fromkeys(
                                         ("collection", "display", "retention", "export"), "unverified")))
        self.assertEqual(E.planned_targets(tracked(), R.isin_map(), E.priced_elsewhere(), self.now, E.targets), before)
        self.assertIsNone(self.gap["isin"])

    def test_independent_currency_class_and_identity_required(self):
        from unittest.mock import patch
        for row in (self.record, self.instrument):
            for bad in (dict(checkedAt="2026-12-30"), dict(issuer="Other"), dict(exchangeSymbol="OTHER"),
                        dict(status="unverified"), dict(currency=None), dict(currency="EUR"),
                        dict(shareClass=None), dict(shareClass="B"), dict(isin=BYG),
                        dict(segmentMic="XOSL"), dict(segmentMic="XOAS")):
                with self.subTest(bad=bad), patch.dict(row, bad), self.assertRaises(ValueError):
                    self.review()
        for bad in (dict(instrumentId=self.isin+"-XOSL"), dict(source=self.reference)):
            with patch.dict(self.instrument, bad), self.assertRaises(ValueError):
                self.review()
        self.record["source"] = self.instrument["source"] + "?copy"
        with self.assertRaises(ValueError):
            self.review()

    def test_requires_verified_price17_route_and_fresh_snapshot(self):
        self.oslo["records"].append(self.oslo["records"][0])
        with self.assertRaises(ValueError):
            self.review()
        self.oslo["records"].pop()
        self.gap["observedAt"] = self.recovery["scannedAt"] = "2026-12-31T12:00:00Z"
        with self.assertRaises(ValueError):
            self.review()

    def test_response_and_retrieval_guards(self):
        url = self.download["requestedUrl"]
        for bad in (dict(redirected=True), dict(status=302), dict(responseUrl=url.replace("MERK", "XOSL")),
                    dict(requestedUrl=url.replace("MERK", "XOAS")), dict(requestedUrl=url+"&extra"),
                    dict(retrievedAt=self.now.replace(day=30)), dict(retrievedAt=self.now.replace(hour=12)),
                    dict(retrievedAt=self.now.replace(tzinfo=None)), dict(body=b" " * 524289)):
            with self.subTest(bad=tuple(bad)), self.assertRaises(ValueError):
                self.review(**bad)

    def test_window_excludes_older_records_and_holiday_placeholders(self):
        past = "02/01/2025;invalid-outside-window\n"
        holiday = "24/12/2026;-;-;-;-;-;0;0;0;-\n"
        result = self.review(body=(self.header + past + holiday + self.line).encode())
        self.assertEqual(result["session"], "2026-12-30")

    def test_duplicate_invalid_stale_and_nontrading_rows(self):
        line = self.line
        for data in (line + line, line + line.replace(";100;", ";101;"),
                     line.replace("30/12", "29/12"), line.replace(";100;", ";120;"),
                     line.replace(";21;", ";0;"), line.replace(";2;", ";0;"),
                     line + line.replace("30/12", "24/12"), line + line.replace("30/12/2026", "01/01/2027"),
                     line.replace(";21;", ";"), line.replace(";100;", ";NaN;")):
            with self.assertRaises(ValueError):
                self.review(body=(self.header + data).encode())
        for wrong in (self.header.replace(self.isin, BYG), self.header.replace("Trades", "Orders")):
            with self.assertRaises(ValueError):
                self.review(body=(wrong + line).encode())


class OsloHistory(unittest.TestCase):
    def setUp(self):
        from datetime import timedelta
        self.now = datetime(2026, 12, 29, 8, tzinfo=timezone.utc)
        days = [date(2026, 11, 13) + timedelta(days=i) for i in range(46)]
        self.window = [d for d in days if d.weekday() < 5 and d not in (date(2026,12,24), date(2026,12,25))]
        self.inputs = {}
        for lid, isin in E.OSLO_PILOTS.items():
            text = "Historical Data\nPeriod\n" + isin + "\nDate;Open;High;Low;Last;Close\n"
            text += "12/11/2026;-;-;-;-;-\n"
            text += "".join(f"{d:%d/%m/%Y};95;105;90;98;100\n" for d in reversed(self.window))
            self.inputs[lid] = dict(body=text.encode(), retrievedAt=self.now,
                currency="NOK", sourceUrl=E.URL.format(isin=isin, mic="XOSL",
                start="2026-11-13", end="2026-12-28"))

    def test_history(self):
        import hashlib, json
        raw, receipt = E.private_oslo_history(self.inputs, now=self.now)
        self.assertEqual(hashlib.sha256(raw.encode()).hexdigest(), receipt)
        doc = json.loads(raw)
        self.assertEqual(doc["basis"], "official_close")
        self.assertEqual(len(doc["listings"]), 5)
        for item in doc["listings"]:
            self.assertEqual(item["observations"], [{"date": str(d), "close":100} for d in self.window])

    def test_bad_records(self):
        for extra in [b"unknown;-;-;-;-;-", b"24/12/2026;95;105;90;98;100",
                      b"23/12/2026;95;105;90;98;100", b"23/12/2026;95;105;90;98;101",
                      b"23/12/2026;-;-;-;-;-", b"31/11/2026;95;105;90;98;100"]:
            with self.subTest(extra=extra), self.assertRaises(ValueError):
                item = self.inputs["ref:XOSL:EQNR"]
                E.private_oslo_history({**self.inputs, "ref:XOSL:EQNR":dict(item, body=item["body"]+extra)}, now=self.now)

    def test_only_reviewed_holiday_no_trade_marker(self):
        lid = "ref:XOSL:ORK"
        item = self.inputs[lid]
        base = item["body"].replace(b"Last;Close", b'Last;Close;"Number of Shares";"Number of Trades";Turnover;vwap')
        base = base.replace(b"95;105;90;98;100", b"95;105;90;98;100;1;123;99;0")
        marker = b"24/12/2026;-;-;-;-;-;0;0;0;-\n"
        def check(extra):
            return E.private_oslo_history({**self.inputs,lid:dict(item, body=base+extra)}, now=self.now)
        self.assertEqual(check(marker), check(b""))
        reference = b"24/12/2026;0.00;0;0;0;99.5;0;0;0.0;0\n"
        self.assertEqual(check(reference), check(b""))
        for bad in (reference.replace(b"24/", b"23/"), reference.replace(b"99.5;0;0", b"99.5;0;1"),
                    reference.replace(b"99.5", b"unknown"), reference + marker, marker+marker, marker.replace(b"24/",b"23/"), marker.replace(b"24/",b"26/"),
                    marker.replace(b";0;0;0;",b";0;1;0;"), marker.replace(b";-;",b";101;")):
            with self.assertRaises(ValueError):
                check(bad)

    def test_shifted_and_out_of_range_close(self):
        lid = "ref:XOSL:ORK"
        for bad in (b"95;105;90;98;100;1;123;99", b"95;1e12;90;98;1e12;1;123;99;0"):
            item = self.inputs[lid]
            body = item["body"].replace(b"Last;Close", b"Last;Close;Shares;Trades;Turnover;VWAP")
            body = body.replace(b"95;105;90;98;100", b"95;105;90;98;100;1;123;99;0")
            body = body.replace(b"95;105;90;98;100;1;123;99;0", bad, 1)
            with self.assertRaises(ValueError):
                E.private_oslo_history({**self.inputs,lid:dict(item, body=body)}, now=self.now)

    def test_invalid_inputs(self):
        from datetime import timedelta
        lid="ref:XOSL:TEL"
        item=self.inputs[lid]
        for patch in [dict(sourceUrl=item["sourceUrl"].replace("XOSL","MERK")), dict(currency="EUR"),
                      dict(body=self.inputs["ref:XOSL:DNB"]["body"]),
                      dict(body=item["body"].replace(b"28/12/2026;95;105;90;98;100\n",b"")),
                      dict(body=item["body"].replace(b"98;100", b"98;NaN")),
                      dict(retrievedAt=self.now+timedelta(seconds=1)),
                      dict(retrievedAt=self.now-timedelta(days=1))]:
            with self.assertRaises(ValueError):
                E.private_oslo_history({**self.inputs,lid:dict(item, **patch)}, now=self.now)
        del self.inputs[lid]
        with self.assertRaises(ValueError):
            E.private_oslo_history(self.inputs, now=self.now)


if __name__ == "__main__":
    unittest.main()
