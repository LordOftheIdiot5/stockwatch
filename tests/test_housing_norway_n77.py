import sys,unittest
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"scripts"))
from housing_norway_n77 import query,normalize
class Test(unittest.TestCase):
 def test_source_scope(self):
    variables=[{"code":"Region","values":["0301","00"],"valueTexts":["Oslo","Whole country"]},{"code":"Boligtype","values":["1"],"valueTexts":["Blocks of flats"]},{"code":"ContentsCode","values":["P","S"],"valueTexts":["Average price per square metre","Number of sales"]},{"code":"Tid","values":["2026K3"],"valueTexts":["2026Q3"]}]
    q,r,l=query({"variables":variables})
    self.assertEqual(q["query"][0]["selection"]["values"],["0301"])
    dims={"Region":["0301"],"Boligtype":["1"],"ContentsCode":["P","S"],"Tid":["2026K3"]}
    doc={"id":list(dims),"size":[1,1,2,1],"dimension":{k:{"category":{"index":{x:i for i,x in enumerate(v)}}} for k,v in dims.items()},"value":[85000,300],"status":{"0":"p"}}
    d=normalize(doc,r,l,"2026-12-04","fixture")
    self.assertEqual(d["rows"][0],["NO","0301","Oslo","municipality","Blocks of flats","2026Q3","price-nok",85000,"p",""])
    self.assertEqual(d["rows"][1][6],"sales")
    doc["value"]=[None,300]
    with self.assertRaises(ValueError):normalize(doc,r,l,"2026-12-04","fixture")
if __name__=="__main__":unittest.main()
