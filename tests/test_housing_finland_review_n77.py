import sys,unittest
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"scripts"))
from housing_finland_review_n77 import query,summarize
class Test(unittest.TestCase):
 def test_query_and_prices(self):
    variables=[{"code":"R","text":"Region","values":["1","2"],"valueTexts":["Helsinki","Whole country"]},{"code":"M","text":"Month","values":["2026M10"],"valueTexts":["2026M10*"]},{"code":"T","text":"Building type","values":["1"],"valueTexts":["Blocks of flats"]},{"code":"I","text":"Information","values":["P","H"],"valueTexts":["Average price per square metre of old dwellings in housing companies (eur/m2)","Price index of old dwellings in housing companies (2025=100)"]}]
    q,roles,labels=query({"variables":variables});self.assertEqual(q["query"][0]["selection"]["values"],["1"])
    dims={"R":["1"],"M":["2026M10"],"T":["1"],"I":["P","H"]}
    doc={"id":list(dims),"size":[1,1,1,2],"dimension":{d:{"category":{"index":{k:i for i,k in enumerate(v)}}} for d,v in dims.items()},"value":[4500,98]}
    result=summarize(doc,roles,labels)
    self.assertEqual(result["latestPriceLevels"][0]["eurPerSqm"],4500);self.assertTrue(result["latestPriceLevels"][0]["preliminary"])
if __name__=="__main__":unittest.main()
