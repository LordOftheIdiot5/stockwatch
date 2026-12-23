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


class Key(unittest.TestCase):
    def test_no_key_does_nothing(self):
        with mock.patch.dict(os.environ, {"STOCKWATCH_TIINGO_API_KEY": ""}), mock.patch.object(sys, "argv", ["x", "--write"]), \
                mock.patch.object(U, "collect") as c:
            U.main()
            c.assert_not_called()


if __name__ == "__main__":
    unittest.main()
