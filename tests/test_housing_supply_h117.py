import copy
import unittest
from scripts.housing_supply_h117 import normalize, SOURCES

def fixture(name):
    filters = SOURCES[name][1]
    ids = list(filters)+["geo","time"]
    codes = {k:[v] for k,v in filters.items()} | {"geo":["FI","NO"],"time":["2024-01","2024-02"] if name=="rents" else ["2024-Q1","2024-Q2"]}
    dim = {d:{"category":{"index":{c:i for i,c in enumerate(codes[d])},"label":{c:c for c in codes[d]}}} for d in ids}
    key = "coicop18" if name=="rents" else "indic_bt"
    dim[key]["category"]["label"][filters[key]] = "Actual rental payments made for housing" if name=="rents" else "Building permits - number of dwellings"
    return {"id":ids,"size":[len(codes[d]) for d in ids],"dimension":dim,"value":{"0":100,"2":101,"3":102},"status":{"2":"p"}}

class TestHousingSupply(unittest.TestCase):
    def test_sparse_flags_and_missing(self):
        for name in SOURCES:
            r=normalize(name,fixture(name))
            self.assertEqual(r["observationCount"],3)
            self.assertEqual(r["missingCells"],1)
            self.assertEqual(r["series"][1]["observations"][0][2],"p")
            self.assertIn("SE",r["missingCountries"])
    def test_dense_values(self):
        p=fixture("permits");p["value"]=[0,None,2,3]
        self.assertEqual(normalize("permits",p)["observationCount"],3)
    def test_wrong_category(self):
        p=fixture("rents");p["dimension"]["coicop18"]["category"]["label"]["CP041"]="Tobacco"
        with self.assertRaises(ValueError): normalize("rents",p)
    def test_wrong_unit(self):
        p=fixture("rents");p["dimension"]["unit"]["category"]["index"]={"I15":0}
        with self.assertRaises(ValueError): normalize("rents",p)
    def test_negative_and_invalid_offset(self):
        for values in ({"0":-1},{"4":1},{"0":float("nan")}):
            p=fixture("permits");p["value"]=values
            with self.assertRaises(ValueError): normalize("permits",p)
    def test_empty(self):
        p=fixture("rents");p["value"]={}
        with self.assertRaises(ValueError): normalize("rents",p)

if __name__=="__main__": unittest.main()
