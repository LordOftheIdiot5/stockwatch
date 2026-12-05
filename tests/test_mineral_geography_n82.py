import sys,unittest
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"scripts"))
from mineral_geography_n82 import normalize,ARCHIVE,CRS,FIELDS
def fixture():
    props=dict(zip(FIELDS,["Example","Li","Test",10,20,"Example region","Reference"]))
    p={"name":"PP1802_CritMin_pts.shp","crsWkt":CRS,"fields":FIELDS,"count":1,"features":[{"properties":props,"shapeType":"POINT","points":[[20,10]],"parts":[]}]}
    q={"name":"PP1802_CritMin_polys.shp","crsWkt":CRS,"fields":FIELDS+["SHAPE_Leng","SHAPE_Area"],"count":1,"features":[{"properties":{**props,"SHAPE_Leng":1,"SHAPE_Area":1},"shapeType":"POLYGON","points":[[20,10],[21,10],[21,11],[20,10]],"parts":[0]}]}
    return {"archiveSha256":ARCHIVE,"source":{"id":"594d3c8ee4b062508e39b332","license":"CC0-1.0"},"layers":[p,q]}
class Test(unittest.TestCase):
 def test_original(self):
    d=fixture();v=normalize(d,strict=False)
    self.assertEqual(v["counts"],{"POINT":1,"POLYGON":1})
    self.assertEqual(v["rows"][1]["coordinates"],d["layers"][1]["features"][0]["points"])
 def test_outside(self):
    d=fixture();d["layers"][0]["features"][0]["points"]=[[181,10]]
    with self.assertRaises(ValueError):normalize(d,strict=False)
 def test_open_ring(self):
    d=fixture();d["layers"][1]["features"][0]["points"][-1]=[20,11]
    with self.assertRaises(ValueError):normalize(d,strict=False)
 def test_crs(self):
    d=fixture();d["layers"][0]["crsWkt"]="wrong"
    with self.assertRaises(ValueError):normalize(d,strict=False)
if __name__=="__main__":unittest.main()
