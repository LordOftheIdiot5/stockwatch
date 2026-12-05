import sys,unittest
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"scripts"))
from housing_source_review_n77 import review
def fixture():
    dims={"cities":["A","B"],"unit":["I25","RCH_A"],"time":["2024","2025"]}
    return {"class":"dataset","id":list(dims),"size":[2,2,2],"dimension":{d:{"category":{"index":{k:i for i,k in enumerate(v)},"label":{k:k for k in v}}} for d,v in dims.items()},"value":{"0":92.0,"3":2.0,"5":100.0},"status":{"0":"p"}}
class Test(unittest.TestCase):
 def test_sparse_dimensions(self):
    r=review(fixture());self.assertEqual(r["observations"],3);self.assertEqual(r["units"],{"I25":2,"RCH_A":1});self.assertEqual(len(r["observedGeographies"]),2);self.assertEqual(r["flags"],{"p":1})
 def test_wrong_schema(self):
    for k,v in [("size",[2,2,3]),("value",{"8":1}),("value",{"0":float("nan")})]:
        with self.assertRaises(ValueError):review({**fixture(),k:v})
if __name__=="__main__":unittest.main()
