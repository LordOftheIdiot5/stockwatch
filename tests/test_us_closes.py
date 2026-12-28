import os
import sys
import unittest
from datetime import date
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
import us_closes as U  # noqa: E402

META = {"ticker": "gev", "name": "GE Vernova Inc", "exchangeCode": "NYSE"}
BARS = [{"date": "2026-12-17T00:00:00.000Z", "open": 600.0, "high": 610.0, "low": 595.0, "close": 605.0, "volume": 100},
        {"date": "2026-12-18T00:00:00.000Z", "open": 606.0, "high": 620.0, "low": 604.0, "close": 615.5, "volume": 200},
        {"date": "2026-12-16T00:00:00.000Z", "open": 1.0, "high": 1.0, "low": 1.0, "close": 0.0}]


class Targets(unittest.TestCase):
    def test_symbols_and_filters(self):
        inv = {"grid:XNYS:GEV": {"mic": "XNYS", "symbol": "GEV"}, "BRK.B": {"mic": "XNYS"},
               "NVDA": {"mic": "XNAS"}, "grid:XKRX:010120": {"mic": "XKRX"}}
        t = U.targets(inv, priced={"NVDA"})
        self.assertEqual([(x["listingId"], x["symbol"]) for x in t], [("BRK.B", "BRK-B"), ("grid:XNYS:GEV", "GEV")])


class Parse(unittest.TestCase):
    def test_newest_first_and_bad_rows_dropped(self):
        rows = U.parse(META, BARS, "XNYS", date(2026, 12, 19))
        self.assertEqual([r["date"] for r in rows], ["2026-12-18", "2026-12-17"])

    def test_wrong_exchange_rejected(self):
        self.assertEqual(U.parse(META | {"exchangeCode": "NASDAQ"}, BARS, "XNYS", date(2026, 12, 19)), [])

    def test_collect_row(self):
        rows, failed = U.collect([{"listingId": "grid:XNYS:GEV", "mic": "XNYS", "symbol": "GEV"},
                                  {"listingId": "grid:XNYS:BAD", "mic": "XNYS", "symbol": "BAD"}],
                                 "k", date(2026, 12, 19),
                                 lambda s, k, d: (META, BARS) if s == "GEV" else (_ for _ in ()).throw(ValueError("x")), pause=0)
        self.assertEqual(failed, ["grid:XNYS:BAD"])
        r = rows[0]
        self.assertEqual((r["close"], r["currency"], r["previous"]["close"], r["changePct"]), (615.5, "USD", 605.0, 1.74))


class Sessions(unittest.TestCase):
    def test_closed_dates_never_supply_current_or_previous(self):
        for mic, exchange in (("XNYS", "NYSE"), ("XNAS", "NASDAQ")):
            target = {"listingId": "EX", "mic": mic, "symbol": "EX"}
            meta = {"exchangeCode": exchange}
            for day, expected in ((25, "2026-12-24"), (27, "2026-12-24"), (28, "2026-12-28")):
                with self.subTest(mic=mic, day=day):
                    bars = [dict(BARS[0], date=f"2026-12-{n}", volume=0 if n == 25 else 100)
                            for n in range(23, 29)]
                    rows, failed = U.collect([target], "k", date(2026, 12, day),
                                             lambda *_: (meta, bars), pause=0)
                    self.assertFalse(failed)
                    self.assertEqual(rows[0]["date"], expected)
                    self.assertEqual(rows[0]["previous"]["date"], "2026-12-24" if day == 28 else "2026-12-23")
                    self.assertEqual(rows[0]["changePct"], 0.0)

    def test_missing_session_and_january_holidays(self):
        bars = [dict(BARS[0], date=d) for d in ("2027-01-01", "2027-01-18", "2027-01-19", "2027-01-14")]
        target = {"listingId": "GEV", "mic": "XNYS", "symbol": "GEV"}
        rows, _ = U.collect([target], "k", date(2027, 1, 19), lambda *_: (META, bars), pause=0)
        self.assertEqual(rows[0]["date"], "2027-01-19")
        self.assertNotIn("previous", rows[0])
        self.assertNotIn("changePct", rows[0])
        self.assertEqual(U.parse(META, bars[:2], "XNYS", date(2027, 1, 19)), [])

    def test_failed_refresh_removes_closed_dates_and_invalid_comparisons(self):
        base = {"mic": "XNAS", "date": "2026-12-28", "close": 60, "changePct": 0.0,
                "previous": {"date": "2026-12-25", "close": 60}}
        old = {"rows": [dict(base, listingId="A", date="2026-12-25"), dict(base, listingId="B"),
                        dict(base, listingId="C", date="2026-11-20")]}
        rows = U.merge([], old, ["A", "B", "C"], date(2026, 12, 28))
        self.assertEqual(rows, [{"listingId": "B", "mic": "XNAS", "date": "2026-12-28",
                                 "close": 60, "priceStatus": "retained"}])


    def test_failed_run_cannot_leave_only_a_closed_or_unfinished_session(self):
        from datetime import datetime, timezone
        target = {"listingId": "GEV", "mic": "XNYS", "symbol": "GEV"}
        for minute, stored, expected in ((9, "2026-12-24", None), (10, "2026-12-24", "2026-12-24"),
                                         (10, "2026-12-25", None)):
            with self.subTest(minute=minute, stored=stored), \
                    mock.patch.dict(os.environ, {"STOCKWATCH_TIINGO_API_KEY": "fixture"}), \
                    mock.patch.object(sys, "argv", ["us", "--write"]), \
                    mock.patch.object(U, "datetime") as clock, mock.patch.object(U, "OUT") as out, \
                    mock.patch("cboe_public.tracked", return_value={}), \
                    mock.patch.object(U, "priced_elsewhere", return_value=set()), \
                    mock.patch.object(U, "targets", return_value=[target]), \
                    mock.patch.object(U, "collect", return_value=([], ["GEV"])) as collect:
                clock.now.return_value = datetime(2026, 12, 24, 18, minute, tzinfo=timezone.utc)
                out.read_text.return_value = U.json.dumps({"rows": [dict(target, date=stored, close=60)]})
                U.main()
                self.assertEqual(collect.call_args.args[2], date(2026, 12, 23 if minute == 9 else 24))
                doc = U.json.loads(out.write_text.call_args.args[0])
                self.assertEqual(doc["session"], expected)
                self.assertEqual(len(doc["rows"]), int(expected is not None))

    def test_holiday_only_file_after_failed_refresh(self):
        target = {"listingId": "GEV", "mic": "XNYS", "symbol": "GEV"}
        old = {"rows": [dict(target, date="2026-12-25", close=60)]}
        self.assertEqual(U.merge([], old, ["GEV"], date(2026, 12, 28)), [])


class Key(unittest.TestCase):
    def test_no_key_does_nothing(self):
        with mock.patch.dict(os.environ, {"STOCKWATCH_TIINGO_API_KEY": ""}), mock.patch.object(sys, "argv", ["x", "--write"]), \
                mock.patch.object(U, "collect") as c:
            U.main()
            c.assert_not_called()


if __name__ == "__main__":
    unittest.main()
