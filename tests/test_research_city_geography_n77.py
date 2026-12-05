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
 def test_expanded_scope(self):
    doc={"type":"FeatureCollection","features":[point("Bristol","United Kingdom",-2.58,51.45),point("Gothenburg","Sweden",11.97,57.7),point("Visby","Sweden",18.29,57.64),point("Aarhus","Denmark",10.2,56.15),point("Bristol","United States",1,2)]}
    rows={r["geography"]:r for r in project(doc)["rows"]}
    self.assertEqual(rows["City of Bristol"]["place"],"Bristol")
    self.assertEqual(rows["Göteborg"]["place"],"Gothenburg")
    self.assertEqual(rows["Gotland"]["place"],"Visby")
    self.assertEqual(rows["Århus"]["place"],"Aarhus")
    self.assertNotIn("Camden",rows)
 def test_dutch_exact_country_and_ambiguity(self):
    doc={"type":"FeatureCollection","features":[point("Amsterdam","Netherlands",4.9,52.37),point("Amsterdam","United States",1,2),point("The Hague","Netherlands",4.3,52.08),point("Utrecht","Netherlands",5.1,52.1)]}
    rows={r["geography"]:r for r in project(doc)["rows"]}
    self.assertEqual(rows["Amsterdam"]["country"],"Netherlands")
    self.assertEqual(rows["'s-Gravenhage (municipality)"]["place"],"The Hague")
    self.assertEqual(rows["Utrecht (municipality)"]["place"],"Utrecht")
    self.assertNotIn("Rotterdam",rows)
    doc["features"].append(point("Utrecht","Netherlands",5.2,52.2))
    self.assertNotIn("Utrecht (municipality)",{r["geography"] for r in project(doc)["rows"]})
if __name__=="__main__":unittest.main()
