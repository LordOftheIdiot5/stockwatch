import sys
import unittest
from datetime import date
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
import asia_closes as A  # noqa: E402

TODAY = date(2026, 12, 20)
KR_BASIC = {"itemCode": "010120", "stockExchangeType": {"code": "KS"}}
JP_BASIC = {"reutersCode": "6501.T", "stockExchangeType": {"code": "TYO"}, "currencyType": {"code": "JPY"}}
BARS = [{"localDate": "20261217", "openPrice": 150000, "highPrice": 154000, "lowPrice": 148000, "closePrice": 153000,
         "accumulatedTradingVolume": 1},
        {"localDate": "20261218", "openPrice": 152900, "highPrice": 156900, "lowPrice": 152000, "closePrice": 155400,
         "accumulatedTradingVolume": 2},
        {"localDate": "20261216", "openPrice": 1, "highPrice": 1, "lowPrice": 1, "closePrice": 0}]


class Targets(unittest.TestCase):
    def test_codes_and_filters(self):
        inv = {"grid:XKRX:010120": {"mic": "XKRX"}, "grid:XTKS:6501": {"mic": "XTKS"},
               "grid:XTKS:6503": {"mic": "XTKS"}, "grid:XKOS:263750": {"mic": "XKOS"}, "grid:XNYS:GEV": {"mic": "XNYS"}}
        t = A.targets(inv, priced={"grid:XTKS:6503"})
        self.assertEqual([(x["listingId"], x["code"], x["exchange"]) for x in t],
                         [("grid:XKOS:263750", "263750", "KQ"), ("grid:XKRX:010120", "010120", "KS"),
                          ("grid:XTKS:6501", "6501.T", "TYO")])


class Verify(unittest.TestCase):
    def test_exchange_must_match(self):
        kr = A.targets({"grid:XKRX:010120": {"mic": "XKRX"}}, set())[0]
        jp = A.targets({"grid:XTKS:6501": {"mic": "XTKS"}}, set())[0]
        self.assertTrue(A.verified(KR_BASIC, kr))
        self.assertTrue(A.verified(JP_BASIC, jp))
        self.assertFalse(A.verified(KR_BASIC | {"stockExchangeType": {"code": "KQ"}}, kr))
        self.assertFalse(A.verified(JP_BASIC | {"currencyType": {"code": "USD"}}, jp))
        self.assertFalse(A.verified({}, kr))


class Collect(unittest.TestCase):
    def test_row_and_failures(self):
        w = A.targets({"grid:XKRX:010120": {"mic": "XKRX"}, "grid:XKRX:298040": {"mic": "XKRX"}}, set())
        rows, failed = A.collect(w, TODAY, lambda t, d: (KR_BASIC, BARS) if t["code"] == "010120" else ({}, BARS), pause=0)
        self.assertEqual(failed, ["grid:XKRX:298040"])
        r = rows[0]
        self.assertEqual((r["date"], r["close"], r["currency"], r["previous"]["close"], r["changePct"]),
                         ("2026-12-18", 155400.0, "KRW", 153000.0, 1.57))

    def test_failed_listing_retained(self):
        prev = {"rows": [{"listingId": "x", "date": "2026-12-10", "close": 1}, {"listingId": "y", "date": "2026-10-01"}]}
        out = A.merge([], prev, ["x", "y"], TODAY)
        self.assertEqual([(r["listingId"], r["priceStatus"]) for r in out], [("x", "retained")])


if __name__ == "__main__":
    unittest.main()
