import sys,unittest
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"scripts"))
from housing_uk_compact_h93 import compact
class Test(unittest.TestCase):
 def test_roundtrip(self):
    a=["UK","E1","Example","region","All property types","2016-09","price-gbp",400000,"","revision possible"]
    b=a.copy();b[5]="2026-09";b[7]=500000
    d=compact({"rows":[a,b]})
    self.assertEqual(d["observationCount"],2);self.assertEqual(d["groups"][0][1],[["2016-09",400000],["2026-09",500000]])
 def test_flags(self):
    with self.assertRaises(ValueError):compact({"rows":[["UK","E1","Example","region","All property types","2016-09","price-gbp",400000,"changed","revision possible"]]})
if __name__=="__main__":unittest.main()
