import sys,unittest,csv,io
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"scripts"))
from global_facility_registry_h95 import review,BASE,decimal_review
FIELDS=BASE+[k for i in range(1,9) for k in (f"Equity Owner {i}",f"Share of Equity Owner {i}")]
def fixture(duplicate=False):
    a={k:"" for k in FIELDS};a.update({"Global Entry":"A1","USGS Facility ID":"A","Facility Name":"Example","Feature Type":"Mine","Country (Short Form) or Locality":"Example country","Level 2 (Commodity)":"Copper","Annual Production Capacity":"100","Shared Capacity":"A1","Facility Status":"Assumed active","Equity Owner 1":"Example owner","Share of Equity Owner 1":"-999"})
    b={**a,"Global Entry":"A1" if duplicate else "A2","Level 2 (Commodity)":"Gold"}
    s=io.StringIO();w=csv.DictWriter(s,fieldnames=FIELDS);w.writeheader();w.writerows([a,b]);return s.getvalue().encode()
class Test(unittest.TestCase):
 def test_dedup(self):
    a,b,c,d=review(fixture());self.assertEqual(c["records"],2);self.assertEqual(c["uniqueFacilityIds"],1);self.assertEqual(c["repeatedSharedCapacityKeys"],1);self.assertEqual(c["facilitiesWithOwnerName"],1);self.assertEqual(c["ownershipShareSourceValues"],{"-999":2})
 def test_duplicate(self):
    with self.assertRaises(ValueError):review(fixture(True))
 def test_missing(self):
    self.assertIsNone(decimal_review("-999"));self.assertIsNone(decimal_review("NA"));self.assertEqual(decimal_review("100"),"100")
if __name__=="__main__":unittest.main()
