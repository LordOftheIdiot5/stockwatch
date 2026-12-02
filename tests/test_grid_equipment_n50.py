import json,unittest
from pathlib import Path
from html.parser import HTMLParser
ROOT=Path(__file__).resolve().parents[1]
class N50(unittest.TestCase):
    def test_records_and_pages(self):
        d=json.loads((ROOT/"docs/research/grid-equipment-companies-n50.json").read_text())
        inv=json.loads((ROOT/"data/listing-coverage-v1.json").read_text())["records"]
        ids={r["id"] for r in inv}
        self.assertEqual(len(ids),500)
        rows=d["records"]
        self.assertEqual(len(rows),16)
        self.assertEqual(len({r["id"] for r in rows}),16)
        self.assertEqual(len({(r["mic"],r["symbol"]) for r in rows}),16)
        self.assertEqual(len(d["existing"]),7)
        self.assertEqual(len(d["subsidiaries"]),2)
        stocks=(ROOT/"stocks.html").read_text()
        unlisted=(ROOT/"unlisted.html").read_text()
        for r in rows:
            self.assertNotIn(r["id"],ids)
            self.assertFalse(r["baselineMember"])
            self.assertEqual(r["quoteStatus"],"not_connected")
            self.assertIn('id="'+r["id"]+'"',stocks)
            self.assertTrue(r["listingSource"].startswith("https://"))
            self.assertTrue(r["exposureSource"].startswith("https://"))
        for r in d["existing"]:self.assertIn(r["listingId"],ids)
        for r in d["subsidiaries"]:self.assertIn('id="'+r["id"]+'"',unlisted)
        self.assertEqual(d["subsidiaries"][0]["listedParentId"],"grid:XTKS:6501")
if __name__=="__main__":unittest.main()
