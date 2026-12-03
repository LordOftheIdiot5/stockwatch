import json,unittest
from pathlib import Path
from urllib.parse import urlsplit
ROOT=Path(__file__).resolve().parents[1]
def read(p):return json.loads((ROOT/p).read_text())
class GridRegistry(unittest.TestCase):
 def test_source_alignment(self):
  a=read("docs/research/grid-equipment-companies-n50.json");b=read("docs/research/grid-supply-expansion-n52.json");f=read("data/grid-financial-evidence-n55c.json");d=read("data/grid-evidence-registry-v1.json")
  self.assertEqual(d["schemaVersion"],1)
  rows=d["records"];by={r["id"]:r for r in rows};self.assertEqual(len(rows),28);self.assertEqual(len(by),len(rows))
  self.assertEqual(set(by),{x["id"] for x in a["records"]+b["records"]}|{x["listingId"] for x in a["existing"]})
  for x in a["records"]+b["records"]:
   r=by[x["id"]];self.assertEqual(r["name"],x["name"]);self.assertEqual(r["exposure"],x["equipment"]);self.assertEqual(r["sameIssuerAs"],x.get("sameIssuerAs"));self.assertEqual(r["relatedGroupId"],x.get("relatedGroupId"));self.assertEqual({v["url"] for v in r["links"]},{x["listingSource"],x["exposureSource"]})
   self.assertEqual(r["note"],x["research"])
  for x in a["existing"]:
   self.assertEqual(by[x["listingId"]]["exposure"],x["role"])
  financial={x["listingId"] for x in f["rows"]}
  self.assertEqual({x["id"] for x in rows if x["financialEvidence"]},financial)
  for x in rows:
   self.assertIn(x["financialEvidence"],(None,x["id"]))
   for link in x["links"]:self.assertEqual(urlsplit(link["url"]).scheme,"https")
   for key in ("sameIssuerAs","relatedGroupId"):
    if x[key]:self.assertIn(x[key],by);self.assertNotEqual(x[key],x["id"])
  self.assertEqual(len(d["operatingEntities"]),3)
  for x in d["operatingEntities"]:
   self.assertNotIn(x["id"],by)
   if x["parentId"]:self.assertIn(x["parentId"],by)
  self.assertEqual({x["id"] for x in d["operatingEntities"]},{x["id"] for x in a["subsidiaries"]+b["operatingEntities"]})
  self.assertIn("data/grid-evidence-registry-v1.json",read("scripts/public-pages-manifest-v122.json")["files"])
if __name__=="__main__":unittest.main()
