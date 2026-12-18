import json
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
import scan_listing_identity as si  # noqa: E402


def repo(d, tickers, records):
    root = Path(d)
    (root / "data").mkdir()
    (root / "watchlist.json").write_text(json.dumps({"tickers": tickers}))
    (root / "data/instrument-directory.json").write_text(json.dumps({"records": records}))
    return root


def rec(figi, ticker, mic, name):
    return {"figi": figi, "ticker": ticker, "mic": mic, "name": name, "securityType": "Common Stock", "compositeFIGI": "C" + figi}


class ScanIdentityTests(unittest.TestCase):
    def test_exact_unique_match_with_name_check(self):
        with tempfile.TemporaryDirectory() as d:
            doc = si.build(repo(d, [{"ticker": "INVE-B.ST", "name": "Investor"}, {"ticker": "SOBI.ST", "name": "Sobi"},
                                    {"ticker": "AFG.OL", "name": "AF Gruppen"}, {"ticker": "UCG.MI", "name": "UniCredit"}],
                                [rec("BBG1", "INVE B", "XSTO", "INVESTOR AB-B SHS"), rec("BBG2", "SOBI", "XSTO", "SWEDISH ORPHAN BIOVITRUM"),
                                 rec("BBG3", "AFG", "XOSL", "AF GRUPPEN ASA"), rec("BBG4", "AFG", "XOSL", "AF GRUPPEN ASA")]))
        matched = {m["listingId"]: m for m in doc["matched"]}
        unmatched = {u["listingId"]: u["reason"] for u in doc["unmatched"]}
        self.assertEqual(matched["INVE-B.ST"]["figi"], "BBG1")          # B-share ticker forms agree
        self.assertEqual(unmatched["SOBI.ST"], "name_mismatch")         # never guessed
        self.assertEqual(unmatched["AFG.OL"], "ambiguous")              # two records: no pick
        self.assertEqual(unmatched["UCG.MI"], "venue_not_in_directory")
        self.assertEqual(doc["coverage"], {"listings": 4, "mic": 4, "figi": 1})

    def test_cadeler_predecessor_never_matches_successor(self):
        with tempfile.TemporaryDirectory() as d:
            root = repo(d, [{"ticker":"CDLR.OL","name":"Cadeler plc","mic":"XOSL",
                             "isin":"GB00BN49H029","previousTicker":"CADLR.OL"}],
                        [rec("BBG00Y3JQ2N2","CADLR","XOSL","CADELER A/S")])
            doc = si.build(root)
            self.assertEqual(doc["matched"], [])
            self.assertEqual(doc["unmatched"][0]["listingId"], "CDLR.OL")
            self.assertEqual(doc["unmatched"][0]["reason"], "no_directory_record")

    def test_names(self):
        self.assertTrue(si.names_agree("Ørsted", "ORSTED A/S"))
        self.assertTrue(si.names_agree("Höegh Autoliners", "HOEGH AUTOLINERS ASA"))
        self.assertFalse(si.names_agree("Sobi", "SWEDISH ORPHAN BIOVITRUM"))


if __name__ == "__main__":
    unittest.main()
