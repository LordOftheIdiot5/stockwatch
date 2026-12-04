import sys,unittest
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"scripts"))
from research_city_geography_n77 import project
def point(name,country,lon,lat):
    return {"type":"Feature","properties":{"name":name,"nameascii":name,"adm0name":country},"geometry":{"type":"Point","coordinates":[lon,lat]}}
class Test(unittest.TestCase):
 def test_country_and_geography(self):
    doc={"type":"FeatureCollection","features":[point("Helsinki","Finland",24.94,60.17),point("Helsinki","Other",1,2),point("Sandvika","Norway",10.52,59.89)]}
    d=project(doc)
    rows={r["geography"]:r for r in d["rows"]}
    self.assertEqual(rows["Helsinki"]["lon"],24.94)
    self.assertEqual(rows["Greater Helsinki"]["place"],"Helsinki")
    self.assertEqual(rows["Bærum"]["place"],"Sandvika")
    self.assertTrue(any(x["geography"]=="Bergen" for x in d["unmatched"]))
    doc["features"].append(point("Helsinki","Finland",25,60))
    self.assertNotIn("Helsinki",{r["geography"] for r in project(doc)["rows"]})
if __name__=="__main__":unittest.main()
