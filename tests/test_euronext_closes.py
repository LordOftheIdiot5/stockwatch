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


if __name__ == "__main__":
    unittest.main()
