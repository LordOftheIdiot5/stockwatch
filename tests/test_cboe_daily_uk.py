import sys
import unittest
from datetime import date, datetime, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
import cboe_uk_eod as U  # noqa: E402
from cboe_eod import snapshot  # noqa: E402
from onboarded_inventory import onboarded_records  # noqa: E402

SHEL, NESN, SAP = "GB00BP6MXD84", "CH0038863350", "DE0007164600"
URL = ("https://cdn.cboe.com/data/europe/equities/delayed_data/eqt_trade_CEUX/09ddf30bbc/daily/"
       "eqt_trade_CEUX_20261218_daily.csv")
NOW = datetime(2026, 12, 19, 6, 30, tzinfo=timezone.utc)
INV = [{"id": "ref:XLON:SHEL", "mic": "XLON", "isin": SHEL},
       {"id": "ref:XSWX:NESN", "mic": "XSWX", "isin": NESN},
       {"id": "SAP.DE", "mic": "XETR", "isin": SAP}]


def line(t, isin, price, ccy="GBP", venue="CHIX", system="CLOB", tid="T1", flags="ALGO", pub=None):
    return ",".join([f"2026-12-18 {t}.000000", isin, price, ccy, "MONE", "10", venue, system,
                     f"2026-12-18 {pub or t}.000100", "CHIX", tid, f'"{flags}"'])


class UkBook(unittest.TestCase):
    def rows(self, *lines):
        wanted = U.targets(INV)
        return U.daily_rows(["\n".join(lines)], wanted, {r["id"]: r for r in INV}, date(2026, 12, 18), NOW)

    def test_folder_and_minutes(self):
        self.assertEqual(U.folder_of(URL), "09ddf30bbc")
        urls = U.minute_urls("09ddf30bbc", date(2026, 12, 18))
        self.assertEqual(len(urls), 600)
        self.assertTrue(urls[0].endswith("eqt_trade_CHIX_20261218_0700.csv"))
        with self.assertRaises(ValueError):
            U.folder_of("https://example.com/eqt_trade_CEUX_20261218_daily.csv")

    def test_only_uk_mics_are_targets(self):
        self.assertEqual(U.targets(INV), {(SHEL, "GBP"): "ref:XLON:SHEL", (NESN, "CHF"): "ref:XSWX:NESN"})

    def test_ohlc_from_lit_chix_trades(self):
        rows, blocked = self.rows(
            line("09:00:00", SHEL, "36.10", tid="a"), line("12:00:00", SHEL, "36.90", tid="b"),
            line("16:29:00", SHEL, "36.68", tid="c"),
            line("13:00:00", SHEL, "40.00", venue="CHID", tid="d"),          # dark book: ignored
            line("13:00:00", SHEL, "30.00", system="OTHR", tid="e"),         # off-book: ignored
            line("10:00:00", NESN, "85.07", ccy="CHF", tid="f"))
        self.assertEqual(blocked, set())
        by = {r["listingId"]: r for r in rows}
        s = by["ref:XLON:SHEL"]
        self.assertEqual((s["open"], s["high"], s["low"], s["close"]), ("36.1000", "36.9000", "36.1000", "36.6800"))
        self.assertEqual((s["executionMic"], s["currency"], s["officialClose"]), ("CHIX", "GBP", False))
        self.assertEqual(by["ref:XSWX:NESN"]["close"], "85.0700")

    def test_wrong_currency_and_cancellations(self):
        rows, blocked = self.rows(line("09:00:00", SHEL, "36.10", ccy="EUR", tid="a"),
                                  line("10:00:00", NESN, "85.00", ccy="CHF", tid="b"),
                                  line("10:01:00", NESN, "85.00", ccy="CHF", tid="b", flags="CANC"))
        self.assertEqual(rows, [])
        self.assertIn("ref:XSWX:NESN", blocked)

    def test_unpublished_or_other_day_trades_are_skipped(self):
        rows, _ = self.rows(line("09:00:00", SHEL, "36.10", tid="a", pub="09:00:00"),
                            "2026-12-17 09:00:00.000000," + SHEL + ",1.0,GBP,MONE,1,CHIX,CLOB,2026-12-17 09:00:00.000100,CHIX,z,\"\"")
        self.assertEqual([r["date"] for r in rows], ["2026-12-18"])

    def test_snapshot_accepts_both_books(self):
        ceux = {"listingId": "SAP.DE", "date": "2026-12-18", "executionMic": "CEUX", "kind": "observed_ceux_clob_daily_ohlc",
                "officialClose": False, "eligibleTradeCount": 3, "open": "1.0000", "high": "2.0000", "low": "1.0000", "close": "2.0000"}
        chix = dict(ceux, listingId="ref:XLON:SHEL", executionMic="CHIX", kind="observed_chix_clob_daily_ohlc")
        self.assertEqual(len(snapshot([ceux, chix], NOW, URL)["rows"]), 2)
        with self.assertRaises(ValueError):
            snapshot([dict(chix, kind="observed_ceux_clob_daily_ohlc")], NOW, URL)


class Onboarded(unittest.TestCase):
    def test_new_onboarded_listings_join(self):
        existing = [{"id": "SAP.DE", "mic": "XETR", "isin": SAP}]
        wl = {"tickers": [
            {"ticker": "HOT.DE", "name": "HOCHTIEF", "mic": "XETR", "isin": "DE0006070006", "onboarding": "listing:XETR:HOT"},
            {"ticker": "SAP2.DE", "name": "dup pair", "mic": "XETR", "isin": SAP, "onboarding": "x"},
            {"ticker": "SAP.DE", "name": "dup id", "mic": "XETR", "isin": "DE0006070006", "onboarding": "x"},
            {"ticker": "BAD", "name": "bad isin", "mic": "XETR", "isin": "DE0000000000", "onboarding": "x"},
            {"ticker": "OLD.OL", "name": "not onboarded", "mic": "XOSL", "isin": "NO0010708605"}]}
        out = onboarded_records(wl, existing)
        self.assertEqual([r["id"] for r in out], ["HOT.DE"])
        self.assertEqual(out[0]["priceDate"], None)


if __name__ == "__main__":
    unittest.main()
