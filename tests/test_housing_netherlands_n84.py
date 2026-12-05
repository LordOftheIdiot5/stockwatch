import pathlib,sys,unittest
sys.path.insert(0,str(pathlib.Path(__file__).resolve().parents[1]/"scripts"))
from housing_netherlands_n84 import select,normalize,values,TARGET
class Test(unittest.TestCase):
 def fixture(self):
    return [{"Key":k,"Title":v+(" (municipality)" if k in {"GM0518","GM0014","GM0344"} else "")} for k,v in TARGET.items()],[{"Key":str(y)+"JJ00"} for y in range(2015,2026)],[{"Key":"AveragePurchasePrice_1","Title":"Average purchase price","Unit":"euro"}]
 def test_metadata(self):
    r,p,m=select(*self.fixture());self.assertEqual((len(r),len(p),m),(15,11,"AveragePurchasePrice_1"))
 def test_wrong_geography(self):
    r,p,m=self.fixture();r[0]["Title"]="Amsterdam region"
    with self.assertRaises(ValueError):select(r,p,m)
 def test_normalize(self):
    r,p,m=select(*self.fixture());rows=[{"Regions":k,"Periods":y,m:400000} for k in r for y in p]
    self.assertEqual(len(normalize(rows,r,p,m)[0]),165)
    with self.assertRaises(ValueError):normalize(rows[:-1],r,p,m)
 def test_pagination(self):
    with self.assertRaises(ValueError):values({"value":[],"odata.nextLink":"next"})
if __name__=="__main__":unittest.main()
