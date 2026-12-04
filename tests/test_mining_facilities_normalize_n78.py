import sys,unittest,io,tempfile,sqlite3
from pathlib import Path
from openpyxl import Workbook
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"scripts"))
from mining_facilities_normalize_n78 import normalize,REQUIRED,SHEET
class Test(unittest.TestCase):
 def test_deduplicate_facility_not_commodity(self):
    b=Workbook();s=b.active;s.title=SHEET;s.append(REQUIRED)
    for c in ("Copper","Gold"):s.append(["ID1","Example","Mine",c,"Operating","Example region","Operator","W","tons","Owner","100","https://example.org"])
    raw=io.BytesIO();b.save(raw);b.close()
    with tempfile.TemporaryDirectory() as d:
        path=Path(d)/"test.sqlite";r=normalize(raw.getvalue(),path)
        self.assertEqual((r["sourceRows"],r["uniqueFacilityIds"]),(2,1))
        self.assertEqual(r["regionFacilityIds"],{"Example region":1})
        self.assertEqual(r["commodityFacilityIds"],{"Copper":1,"Gold":1})
        with sqlite3.connect(path) as db:self.assertEqual(db.execute("SELECT COUNT(*) FROM source_rows").fetchone()[0],2)
if __name__=="__main__":unittest.main()
