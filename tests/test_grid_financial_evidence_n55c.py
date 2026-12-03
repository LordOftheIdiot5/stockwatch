import json,unittest,math,re
from pathlib import Path
from datetime import date
from urllib.parse import urlsplit
from html import escape
ROOT=Path(__file__).resolve().parents[1]
class InternationalFinancialEvidence(unittest.TestCase):
 def setUp(self):
  self.d=json.loads((ROOT/"data/grid-financial-evidence-n55c.json").read_text())
  self.html=(ROOT/"investment-themes.html").read_text()
 def test_identity_and_scope(self):
  a=json.loads((ROOT/"docs/research/grid-equipment-companies-n50.json").read_text())
  b=json.loads((ROOT/"docs/research/grid-supply-expansion-n52.json").read_text())
  ids={x["id"] for x in a["records"]+b["records"]}|{x["listingId"] for x in a["existing"]}
  rows=self.d["rows"];self.assertEqual(len(rows),7)
  self.assertEqual(len({x["listingId"] for x in rows}),7)
  self.assertEqual(self.d["schemaVersion"],1)
  reviewed=date.fromisoformat(self.d["reviewed"]);self.assertLessEqual(reviewed,date.today())
  allowed={"koncar.hr","www.siemens-energy.com","investors.nkt.com","ir.the-rsgroup.com","emea.hammondpowersolutions.com","en.yna.co.kr","www.hyosungheavyindustries.com"}
  for r in rows:
   self.assertIn(r["listingId"],ids)
   end=date.fromisoformat(r["end"]);self.assertLessEqual(end,reviewed)
   if r["published"]:self.assertLessEqual(end,date.fromisoformat(r["published"]));self.assertLessEqual(date.fromisoformat(r["published"]),reviewed)
   u=urlsplit(r["source"]);self.assertEqual(u.scheme,"https");self.assertIn(u.netloc,allowed)
   self.assertTrue(r["scope"] and r["period"] and r["note"])
   self.assertIn('data-evidence-id="'+r["listingId"]+'"',self.html)
   self.assertIn(escape(r["source"],quote=True),self.html)
   self.assertEqual(len({m[0] for m in r["metrics"]}),len(r["metrics"]))
   for label,value,unit in r["metrics"]:
    self.assertTrue(label and type(value) in (int,float) and math.isfinite(value))
    self.assertIn(unit,("EURm","CHFm","CADm","KRWm","USDm","%"))
    self.assertIn(escape(label),self.html)
  self.assertNotIn("grid:XZAG:KODT",{x["listingId"] for x in rows})
  self.assertNotIn("grid:XZAG:KODT2",{x["listingId"] for x in rows})
if __name__=="__main__":unittest.main()
