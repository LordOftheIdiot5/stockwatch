import json,unittest
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1]
class N52(unittest.TestCase):
 def test_listing_research(self):
  d=json.loads((ROOT/"docs/research/grid-supply-expansion-n52.json").read_text())
  n50=json.loads((ROOT/"docs/research/grid-equipment-companies-n50.json").read_text())
  inv=json.loads((ROOT/"data/listing-coverage-v1.json").read_text())["records"]
  self.assertEqual(len({r["id"] for r in inv}),500)
  ids={r["id"] for r in inv}|{r["id"] for r in n50["records"]}
  self.assertEqual(len(d["records"]),5)
  self.assertEqual(len({r["id"] for r in d["records"]}),5)
  for r in d["records"]:
   self.assertNotIn(r["id"],ids)
   self.assertEqual(r["quoteStatus"],"not_connected")
   self.assertFalse(r["baselineMember"])
   self.assertIn('id="'+r["id"]+'"',(ROOT/"stocks.html").read_text())
  self.assertEqual(d["records"][2]["sameIssuerAs"],d["records"][1]["id"])
  self.assertEqual(d["operatingEntities"][0]["listedParentId"],"grid:XNYS:GEV")
  self.assertIn('id="prolec-ge"',(ROOT/"unlisted.html").read_text())
if __name__=="__main__":unittest.main()
