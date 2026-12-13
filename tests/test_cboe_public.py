import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
import cboe_public as cp  # noqa: E402

INV = {"VOLV-B.ST": {"id": "VOLV-B.ST", "mic": "XSTO", "isin": "SE0000115446"},
       "NOKIA.HE": {"id": "NOKIA.HE", "mic": "XHEL", "isin": None}}


def row(**kw):
    r = {"listingId": "VOLV-B.ST", "isin": "SE0000115446", "mic": "XSTO", "executionMic": "CEUX", "currency": "SEK",
         "date": "2026-12-11", "open": "250.0000", "high": "255.5000", "low": "249.0000", "close": "254.0000",
         "officialClose": False, "kind": "observed_ceux_clob_daily_ohlc", "eligibleTradeCount": 40}
    r.update(kw)
    return r


def snap(*rows, date="2026-12-11"):
    return {"scope": "completed_session_eod_aggregate", "date": date, "checkedAt": "2026-12-12T06:40:00Z", "rows": list(rows)}


class CboePublic(unittest.TestCase):
    def test_publishes_tracked_eod_rows_with_source(self):
        doc = cp.project(snap(row(), row(listingId="NOKIA.HE", isin="FI0009000681", mic="XHEL", currency="EUR")), None, INV)
        self.assertEqual([r["listingId"] for r in doc["rows"]], ["NOKIA.HE", "VOLV-B.ST"])
        self.assertEqual(doc["rows"][1]["close"], 254.0)
        self.assertEqual(doc["source"], "Cboe Europe")
        self.assertIn("not the primary exchange's official close", doc["notice"])
        for r in doc["rows"]:  # aggregates only, nothing trade-level
            self.assertFalse({"eligibleTradeCount", "tradeId", "time"} & set(r))

    def test_rejects_wrong_identity_scope_or_prices(self):
        bad = [row(listingId="UNKNOWN"), row(mic="XCSE", currency="DKK"), row(currency="EUR"), row(isin="SE0000000000"),
               row(executionMic="XSTO"), row(officialClose=True), row(date="2026-12-10"), row(close="300.0000"), row(low="abc")]
        for r in bad:
            self.assertEqual(cp.project(snap(r), None, INV)["rows"], [], r)
        with self.assertRaises(ValueError):
            cp.project({**snap(row()), "scope": "delayed_trades"}, None, INV)

    def test_previous_close_and_change(self):
        first = cp.project(snap(row()), None, INV)
        nxt = cp.project(snap(row(date="2026-12-12", low="240.0000", close="241.3000"), date="2026-12-12"), first, INV)
        r = nxt["rows"][0]
        self.assertEqual(r["previous"], {"date": "2026-12-11", "close": 254.0})
        self.assertEqual(r["changePct"], -5.0)
        again = cp.project(snap(row(date="2026-12-12", low="240.0000", close="241.3000"), date="2026-12-12"), nxt, INV)
        self.assertEqual(again["rows"][0]["previous"]["close"], 254.0)


if __name__ == "__main__":
    unittest.main()
