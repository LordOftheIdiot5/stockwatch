import os
import sys
import unittest
from datetime import date
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
import nordic_closes as N  # noqa: E402

TODAY = date(2026, 12, 21)
LIST = [{"Code": "HAKI-B", "Isin": "SE0000122657", "Currency": "SEK"},
        {"Code": "DUP1", "Isin": "SE0005497732", "Currency": "SEK"},
        {"Code": "DUP2", "Isin": "SE0005497732", "Currency": "SEK"},
        {"Code": "OTHER", "Isin": None, "Currency": "SEK"}]
BARS = [{"date": "2026-12-17", "open": 10, "high": 11, "low": 9.5, "close": 10.0, "volume": 5},
        {"date": "2026-12-18", "open": 10, "high": 11, "low": 10, "close": 10.5, "volume": 7},
        {"date": "2026-12-19", "open": 1, "high": 1, "low": 1, "close": 0}]


def want(*pairs):
    return [{"listingId": lid, "mic": "XSTO", "isin": isin, "exchange": "ST", "currency": "SEK"} for lid, isin in pairs]


class Targets(unittest.TestCase):
    def test_isin_from_registry_and_filters(self):
        inv = {"registry:XSTO:A": {"mic": "XSTO"}, "registry:XHEL:B": {"mic": "XHEL", "isin": "FI4000490875"},
               "registry:XSTO:C": {"mic": "XSTO"}, "X": {"mic": "XSTO", "isin": "SE0000000001"}}
        t = N.targets(inv, {"registry:XSTO:A": {"isin": "SE0000122657"}}, priced={"X"})
        self.assertEqual([(x["listingId"], x["exchange"], x["currency"]) for x in t],
                         [("registry:XHEL:B", "HE", "EUR"), ("registry:XSTO:A", "ST", "SEK")])


class Match(unittest.TestCase):
    def test_unique_isin_only(self):
        m = N.match(LIST, want(("a", "SE0000122657"), ("b", "SE0005497732")), "ST")
        self.assertEqual(m, {"a": "HAKI-B.ST"})


class Run(unittest.TestCase):
    def test_list_then_bars_and_rotation(self):
        lists, bars = [], []
        w = want(("a", "SE0000122657"))
        rows, sym, stats = N.run(w, {}, None, "k", TODAY,
                                 get_list=lambda ex, k: lists.append(ex) or LIST,
                                 get_bars=lambda c, k, d: bars.append(c) or BARS, pause=0)
        self.assertEqual((lists, bars, stats["calls"]), (["ST"], ["HAKI-B.ST"], 2))
        r = rows[0]
        self.assertEqual((r["date"], r["close"], r["previous"]["close"], r["changePct"]), ("2026-12-18", 10.5, 10.0, 5.0))
        # Next run: symbol cached, list not refetched within a week.
        lists.clear()
        N.run(w, sym, {"rows": rows}, "k", TODAY, get_list=lambda ex, k: lists.append(ex) or LIST,
              get_bars=lambda c, k, d: BARS, pause=0)
        self.assertEqual(lists, [])

    def test_budget_and_oldest_first(self):
        w = want(*[("l%02d" % i, "SE%010d" % i) for i in range(25)])
        sym = {"exchanges": {"ST": TODAY.isoformat()},
               "symbols": {t["listingId"]: {"code": t["listingId"] + ".ST"} for t in w}}
        prev = {"rows": [{"listingId": "l00", "date": "2026-12-18", "close": 1}]}
        seen = []
        _, _, stats = N.run(w, sym, prev, "k", TODAY, get_list=None,
                            get_bars=lambda c, k, d: seen.append(c) or BARS, pause=0)
        self.assertEqual(stats["calls"], N.CALL_BUDGET)
        self.assertNotIn("l00.ST", seen)  # freshest row waits its turn

    def test_over_limit_stops_and_keeps_old_rows(self):
        w = want(("a", "SE0000122657"))
        sym = {"exchanges": {"ST": TODAY.isoformat()}, "symbols": {"a": {"code": "HAKI-B.ST"}}}
        prev = {"rows": [{"listingId": "a", "date": "2026-12-15", "close": 9}]}

        def over(*_):
            raise N.OverLimit()
        rows, _, stats = N.run(w, sym, prev, "k", TODAY, get_list=None, get_bars=over, pause=0)
        self.assertEqual((stats["calls"], rows[0]["close"]), (0, 9))


class Key(unittest.TestCase):
    def test_no_key_does_nothing(self):
        with mock.patch.dict(os.environ, {"STOCKWATCH_EODHD_API_KEY": ""}), mock.patch.object(sys, "argv", ["x", "--write"]), \
                mock.patch.object(N, "run") as r:
            N.main()
            r.assert_not_called()

    def test_errors_never_carry_the_url(self):
        import urllib.error
        err = urllib.error.HTTPError("https://eodhd.com/api/eod/X?api_token=SECRET", 404, "nf", {}, None)
        with mock.patch.object(N.urllib.request, "urlopen", side_effect=err):
            with self.assertRaises(ValueError) as cm:
                N.fetch_bars("X.ST", "SECRET", TODAY)
        self.assertNotIn("SECRET", str(cm.exception))
        self.assertIsNone(cm.exception.__cause__)


if __name__ == "__main__":
    unittest.main()
