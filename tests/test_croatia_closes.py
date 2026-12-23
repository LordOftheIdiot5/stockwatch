import sys
import unittest
from datetime import date
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
import croatia_closes as Z  # noqa: E402

TODAY = date(2026, 12, 20)


def row(day, o, h, lo, c, model="CT", cls="EQTY"):
    return {"date_yyyy_MM_dd": day, "trading_model_id": model, "security_class_id": cls, "open_price_n": o,
            "high_price_n": h, "low_price_n": lo, "last_price_n": c, "volume_n": 10.0}


DOC = {"ErrMsg": "", "rows": [row("2026-12-18", 1178, 1184, 1170, 1176),
                              row("2026-12-18", 0, 0, 0, 0, model="<span>block</span>"),
                              row("2026-12-17", 1170, 1180, 1165, 1174),
                              row("2026-12-16", 1, 1, 1, 0)]}


class Targets(unittest.TestCase):
    def test_isin_and_filters(self):
        inv = {"grid:XZAG:KOEI": {"mic": "XZAG", "isin": "HRKOEIRA0009"}, "grid:XZAG:KODT": {"mic": "XZAG"},
               "grid:XZAG:X": {"mic": "XZAG", "isin": "HRXXXXXX0001"}, "grid:XWAR:ELT": {"mic": "XWAR", "isin": "PLELEKT00016"}}
        t = Z.targets(inv, {"grid:XZAG:KODT": {"isin": "HRKODTRA0007"}}, priced={"grid:XZAG:X"})
        self.assertEqual([(x["listingId"], x["isin"]) for x in t],
                         [("grid:XZAG:KODT", "HRKODTRA0007"), ("grid:XZAG:KOEI", "HRKOEIRA0009")])


class Parse(unittest.TestCase):
    def test_continuous_trading_only(self):
        rows = Z.parse(DOC, TODAY)
        self.assertEqual([(r["date"], r["close"]) for r in rows], [("2026-12-18", 1176.0), ("2026-12-17", 1174.0)])

    def test_error_message_rejected(self):
        self.assertEqual(Z.parse(DOC | {"ErrMsg": "Unknown security"}, TODAY), [])


class Collect(unittest.TestCase):
    def test_row_and_failure(self):
        w = [{"listingId": "a", "mic": "XZAG", "isin": "HRKOEIRA0009"}, {"listingId": "b", "mic": "XZAG", "isin": "HRKODTRA0007"}]
        rows, failed = Z.collect(w, TODAY, lambda isin, d: DOC if isin == "HRKOEIRA0009" else {"rows": []}, pause=0)
        self.assertEqual(failed, ["b"])
        r = rows[0]
        self.assertEqual((r["close"], r["currency"], r["previous"]["close"], r["changePct"]), (1176.0, "EUR", 1174.0, 0.17))


if __name__ == "__main__":
    unittest.main()
