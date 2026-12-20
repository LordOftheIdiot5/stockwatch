import sys
import unittest
from datetime import date
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
import canada_closes as C  # noqa: E402

TODAY = date(2026, 12, 20)
QUOTE = {"symbol": "HPS.A", "name": "Hammond Power Solutions Inc.", "exShortName": "TSX"}
BARS = [{"datetime": "2026-12-17", "openPrice": 185.03, "high": 186.04, "low": 180.76, "closePrice": 182.27, "volume": 1},
        {"datetime": "2026-12-18", "openPrice": 178.96, "high": 186.17, "low": 178.96, "closePrice": 182.77, "volume": 2},
        {"datetime": "2026-12-16", "openPrice": 1, "high": 1, "low": 1, "closePrice": 0}]


class Targets(unittest.TestCase):
    def test_symbols_and_venues(self):
        inv = {"grid:XTSE:HPS.A": {"mic": "XTSE", "symbol": "HPS.A"}, "FM.XTSE": {"mic": "XTSE"},
               "AHR.XTSX": {"mic": "XTSX"}, "grid:XNYS:GEV": {"mic": "XNYS"}, "X.XTSE": {"mic": "XTSE"}}
        t = C.targets(inv, priced={"X.XTSE"})
        self.assertEqual([(x["listingId"], x["symbol"], x["exchange"]) for x in t],
                         [("AHR.XTSX", "AHR", "TSXV"), ("FM.XTSE", "FM", "TSX"), ("grid:XTSE:HPS.A", "HPS.A", "TSX")])


class Verify(unittest.TestCase):
    def test_exchange_and_symbol_must_match(self):
        t = C.targets({"grid:XTSE:HPS.A": {"mic": "XTSE", "symbol": "HPS.A"}}, set())[0]
        self.assertTrue(C.verified(QUOTE, t))
        self.assertFalse(C.verified(QUOTE | {"exShortName": "TSXV"}, t))
        self.assertFalse(C.verified(QUOTE | {"symbol": "HPS.B"}, t))
        self.assertFalse(C.verified(None, t))


class Collect(unittest.TestCase):
    def test_row_and_failure(self):
        w = C.targets({"grid:XTSE:HPS.A": {"mic": "XTSE", "symbol": "HPS.A"}, "FM.XTSE": {"mic": "XTSE"}}, set())
        rows, failed = C.collect(w, TODAY, lambda t, d: (QUOTE, BARS) if t["symbol"] == "HPS.A" else (None, []), pause=0)
        self.assertEqual(failed, ["FM.XTSE"])
        r = rows[0]
        self.assertEqual((r["date"], r["close"], r["currency"], r["previous"]["close"], r["changePct"]),
                         ("2026-12-18", 182.77, "CAD", 182.27, 0.27))


if __name__ == "__main__":
    unittest.main()
