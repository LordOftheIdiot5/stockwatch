import sys
import unittest
from datetime import date
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
import asia_closes as A  # noqa: E402
import india_closes as I  # noqa: E402

HEAD = ("SYMBOL, SERIES, DATE1, PREV_CLOSE, OPEN_PRICE, HIGH_PRICE, LOW_PRICE, LAST_PRICE, CLOSE_PRICE, AVG_PRICE, "
        "TTL_TRD_QNTY, TURNOVER_LACS, NO_OF_TRADES, DELIV_QTY, DELIV_PER\n")


def file(day, close, sym="CGPOWER"):
    return (HEAD + "%s, EQ, %s, 700, 700, 720, 690, %s, %s, 705, 1000, 70, 50, 400, 40\n" % (sym, day, close, close)
            + "%s, BE, %s, 1, 1, 1, 1, 1, 1, 1, 1, 1, 1, 1, 1\n" % (sym, day))


class Parse(unittest.TestCase):
    def test_eq_series_only(self):
        session, rows = I.parse(file("18-Dec-2026", 712.5))
        self.assertEqual(session, date(2026, 12, 18))
        self.assertEqual(rows["CGPOWER"]["close"], 712.5)

    def test_bad_header_rejected(self):
        with self.assertRaises(ValueError):
            I.parse("A,B\n1,2\n")


class Build(unittest.TestCase):
    def test_latest_two_and_rows(self):
        files = {date(2026, 12, 18): file("18-Dec-2026", 712.5), date(2026, 12, 17): file("17-Dec-2026", 700)}
        got = I.latest_two(date(2026, 12, 20), lambda d: files.get(d))
        want = I.targets({"grid:XNSE:CGPOWER": {"mic": "XNSE"}, "grid:XNSE:NOPE": {"mic": "XNSE"},
                          "grid:XNYS:GEV": {"mic": "XNYS"}}, set())
        rows, failed = I.build(want, got)
        self.assertEqual(failed, ["grid:XNSE:NOPE"])
        r = rows[0]
        self.assertEqual((r["date"], r["close"], r["currency"], r["previous"]["date"], r["changePct"]),
                         ("2026-12-18", 712.5, "INR", "2026-12-17", 1.79))


class ChinaOnNaver(unittest.TestCase):
    def test_shanghai_and_shenzhen_codes(self):
        t = A.targets({"grid:XSHG:600089": {"mic": "XSHG"}, "grid:XSHE:000333": {"mic": "XSHE"}}, set())
        self.assertEqual([(x["code"], x["exchange"], x["currency"]) for x in t],
                         [("000333.SZ", "SHZ", "CNY"), ("600089.SS", "SHH", "CNY")])
        self.assertTrue(A.verified({"reutersCode": "600089.SS", "stockExchangeType": {"code": "SHH"},
                                    "currencyType": {"code": "CNY"}}, t[1]))


if __name__ == "__main__":
    unittest.main()
