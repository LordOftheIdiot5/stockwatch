import json
import sys
import tempfile
import unittest
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
import news_universe as nu  # noqa: E402

NOW = datetime(2026, 12, 7, 9, 0, tzinfo=timezone.utc)


def repo(tmp):
    root = Path(tmp)
    (root / "data").mkdir()
    (root / "watchlist.json").write_text(json.dumps({"tickers": [{"ticker": "EQNR.OL"}]}))
    (root / "data/listing-coverage-v1.json").write_text(json.dumps({"records": [
        {"id": "EQNR.OL", "name": "Equinor", "venue": "Oslo", "group": "monitored"},
        {"id": "registry:XOSL:A", "name": "AASEN SPAREBANK", "venue": "Oslo", "group": "registry", "sector": "Banks"},
        {"id": "registry:XSTO:B", "name": "Framery Group AB (publ)", "venue": "Stockholm", "group": "registry"},
        {"id": "registry:XSTO:C", "name": "AB", "venue": "Stockholm", "group": "registry"},
    ]}))
    (root / "data/grid-listing-expansion-v1.json").write_text(json.dumps({"records": [
        {"id": "grid:XNYS:ETN", "name": "Eaton", "mic": "XNYS", "sector": "Grid"}]}))
    return root


def web(phrase, count, lang):
    return [
        {"title": f"{phrase} wins contract", "url": f"https://news.example/{phrase}/{lang}", "publisher": "Example",
         "published": "Sun, 06 Dec 2026 10:00:00 +0000", "lang": lang},
        {"title": f"{phrase} history", "url": f"https://news.example/{phrase}/old", "publisher": "Example",
         "published": "Mon, 02 Jun 2025 10:00:00 +0000", "lang": lang},
        {"title": "Ten stocks to buy", "url": "https://junk.example/x", "publisher": "Farm",
         "published": "Sun, 06 Dec 2026 11:00:00 +0000", "lang": lang, "junk": True},
    ]


def feeds():
    return [
        {"source": "newsweb", "issuerName": "AASEN SPAREBANK", "title": "Aasen Sparebank: Q4 results", "url": "https://newsweb.oslobors.no/message/1", "published": "2026-12-06T07:00:00Z", "regulatory": True},
        {"source": "mfn", "title": "Framery launches product", "url": "https://mfn.se/a/framery-group/framery-launches", "published": "Sun, 06 Dec 2026 08:00:00 +0000"},
        {"source": "mfn", "title": "Unknown issuer news", "url": "https://mfn.se/a/someone-else/x", "published": "Sun, 06 Dec 2026 08:00:00 +0000"},
        {"source": "newsweb", "issuerName": "AASEN SPAREBANK", "title": "Aasen Sparebank: mandatory notification of trade", "url": "https://newsweb.oslobors.no/message/2", "published": "2026-12-06T07:05:00Z"},
    ]


class NewsUniverseTests(unittest.TestCase):
    def test_universe_excludes_hourly_scan_companies(self):
        with tempfile.TemporaryDirectory() as d:
            ids = [c["id"] for c in nu.universe(repo(d))]
        self.assertNotIn("EQNR.OL", ids)
        self.assertEqual(sorted(ids), ["grid:XNYS:ETN", "registry:XOSL:A", "registry:XSTO:B", "registry:XSTO:C"])

    def test_names(self):
        self.assertEqual(nu.strip_legal("Framery Group AB (publ)"), "framery group")
        self.assertEqual(nu.search_name("AASEN SPAREBANK ASA"), "Aasen Sparebank")

    def test_disclosures_match_exchange_issuer_exactly_and_flag_routine(self):
        with tempfile.TemporaryDirectory() as d:
            out = nu.finish(nu.disclosures(nu.universe(repo(d)), feeds(), NOW))
        by_url = {x["url"]: x for x in out}
        self.assertEqual(len(out), 3)  # the unknown issuer is never guessed
        q4 = by_url["https://newsweb.oslobors.no/message/1"]
        self.assertEqual((q4["ticker"], q4["identityTier"], q4["category"], q4["routine"]), ("registry:XOSL:A", "issuer_verified", "Earnings / results", False))
        self.assertTrue(by_url["https://newsweb.oslobors.no/message/2"]["routine"])
        self.assertEqual(by_url["https://mfn.se/a/framery-group/framery-launches"]["ticker"], "registry:XSTO:B")

    def test_run_keeps_a_month_appends_once_and_rotates(self):
        with tempfile.TemporaryDirectory() as d:
            root = repo(d)
            first = nu.run(NOW, root, web, feeds, batch_size=2)
            month = json.loads((root / "data/news-universe/2026-12.json").read_text(encoding="utf-8"))
            self.assertFalse(any("history" in x["headline"] for x in month["items"]))  # older than a month
            self.assertFalse(any("Ten stocks" in x["headline"] for x in month["items"]))  # junk
            self.assertNotIn("registry:XSTO:C", first["batch"] + [x["ticker"] for x in month["items"] if x["type"] == "news"])
            count = len(month["items"])
            second = nu.run(NOW, root, web, feeds, batch_size=2)
            self.assertTrue(set(first["batch"]).isdisjoint(second["batch"]))  # next run searches the others
            again = json.loads((root / "data/news-universe/2026-12.json").read_text(encoding="utf-8"))
            ids = [x["id"] for x in again["items"]]
            self.assertEqual(len(ids), len(set(ids)))
            self.assertGreaterEqual(len(ids), count)
            latest = json.loads((root / "data/news-universe/latest.json").read_text(encoding="utf-8"))
            self.assertTrue(all(set(x) >= {"ticker", "headline", "url", "published", "identityTier", "category"} for x in latest["items"]))
            index = json.loads((root / "data/news-universe/index.json").read_text(encoding="utf-8"))
            self.assertEqual(index["listings"], 4)
            self.assertEqual(index["checkedOnce"], 4)


if __name__ == "__main__":
    unittest.main()


class DynamicDirectoryTests(unittest.TestCase):
    def test_new_listed_company_enters_rotation_once(self):
        with tempfile.TemporaryDirectory() as d:
            root=repo(d)
            (root/'data/company-directory-v1.json').write_text(json.dumps({'companies':[{'id':'new','kind':'listed','name':'Example AB','listingIds':['listing:XSTO:EX','EQNR.OL'],'mic':'XSTO'},{'id':'private','kind':'unlisted','name':'Private AB','listingIds':[]}]}))
            rows=nu.universe(root)
            self.assertEqual(sum(c['id']=='listing:XSTO:EX' for c in rows),1)
            self.assertNotIn('EQNR.OL',[c['id'] for c in rows])
            self.assertEqual(nu.pick_batch(rows,{c['id']:'2026-12-07' for c in rows if c['id']!='listing:XSTO:EX'},1)[0]['id'],'listing:XSTO:EX')
