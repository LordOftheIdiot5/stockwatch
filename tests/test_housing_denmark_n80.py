import pathlib,sys,unittest
sys.path.insert(0,str(pathlib.Path(__file__).resolve().parents[1]/"scripts"))
from housing_denmark_n80 import select,parse
class Test(unittest.TestCase):
    def fixture(self):
        return {"id":"BM010","variables":[{"id":k,"values":[{"id":i,"text":v}]} for k,i,v in [("OMR20","101","København"),("EJKAT20","1","Huse"),("PRIS20","X","Realiseret"),("Tid","2026K2","2026K2")]]}
    def test_exact(self):
        d,q=select(self.fixture())
        self.assertEqual(q["variables"][0]["values"],["101"])
        self.assertEqual(parse("OMR20;EJKAT20;PRIS20;TID;INDHOLD\nKøbenhavn;Huse;Realiseret;2026K2;12345\n".encode(),d)["numericRows"],1)
    def test_aarhus_exact_alias(self):
        m=self.fixture();m["variables"][0]["values"]=[{"id":"751","text":"Århus"}]
        d,_=select(m)
        self.assertEqual(d["OMR20"],{"751":"Århus"})
        m["variables"][0]["values"][0]["id"]="999"
        with self.assertRaises(ValueError):select(m)
    def test_wrong_area(self):
        m=self.fixture();m["variables"][0]["values"][0]["text"]="Region Hovedstaden"
        with self.assertRaises(ValueError):select(m)
    def test_duplicate(self):
        d,_=select(self.fixture())
        row="København;Huse;Realiseret;2026K2;12345\n"
        with self.assertRaises(ValueError):parse(("A;B;C;D;INDHOLD\n"+row+row).encode(),d)
if __name__=="__main__":unittest.main()
