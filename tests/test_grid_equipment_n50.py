import json,unittest,sys
from pathlib import Path
from html.parser import HTMLParser
ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/"scripts"))
from sec_filings import load_seeds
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
    def test_sec_cohort(self):
        seeds=load_seeds(ROOT)
        base=json.loads((ROOT/"data/us-equity-seed.json").read_text())["records"]
        self.assertEqual(len(seeds),len(base)+6)
        self.assertEqual(seeds[:len(base)],base)
        ids=[(s["mic"],s["symbol"]) for s in seeds]
        self.assertEqual(len(ids),len(set(ids)))
        for symbol in ("ETN","GEV","HUBB","PWR","POWL","VRT","CLF"):
            self.assertEqual(sum(s["symbol"]==symbol for s in seeds),1)
            row=next(s for s in seeds if s["symbol"]==symbol)
            self.assertEqual(row["quoteStatus"],"not_connected")
        clf=next(s for s in seeds if s["symbol"]=="CLF")
        self.assertEqual((clf["id"],clf["mic"],clf["cik"]),("grid:XNYS:CLF","XNYS","0000764065"))
if __name__=="__main__":unittest.main()
