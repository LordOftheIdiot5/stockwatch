import sys,unittest,csv,io,sqlite3,tempfile
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"scripts"))
from mining_normalize_n76 import build
from mining_source_review_n76 import FIELDS
class Test(unittest.TestCase):
 def test_exact_roundtrip(self):
    b=io.StringIO();w=csv.writer(b);w.writerow(FIELDS)
    w.writerow(["Copper","World","Copper","Example","Mine production","","metric tons","2025","1,250","estimate","Yes","source note"])
    w.writerow(["Copper","World","Copper","Other","Mine production","","metric tons","2025","W","withheld","Yes",""])
    with tempfile.TemporaryDirectory() as d:
        path=Path(d)/"mining.sqlite";r=build(b.getvalue().encode(),path)
        self.assertEqual(r["rows"],2);self.assertEqual(r["numeric"],1)
        with sqlite3.connect(path) as db:
            self.assertEqual(db.execute("SELECT raw_value,numeric_value,notes FROM observations ORDER BY source_row").fetchall(),[("1,250","1250","estimate"),("W",None,"withheld")])
        with self.assertRaises(ValueError):build(b.getvalue().encode(),path)
if __name__=="__main__":unittest.main()
