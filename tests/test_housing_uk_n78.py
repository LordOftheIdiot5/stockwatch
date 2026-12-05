import sys,unittest
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"scripts"))
from housing_uk_n78 import normalize
HEADER="Date,RegionName,AreaCode,AveragePrice,Index,SalesVolume,DetachedPrice,SemiDetachedPrice,TerracedPrice,FlatPrice\n"
ROW="01/09/2026,London,E12000007,550000,102,,900000,700000,600000,450000\n"
class Test(unittest.TestCase):
 def test_scope_and_missing(self):
    d=normalize((HEADER+ROW).encode(),"2026-12-04")
    self.assertEqual(len(d["rows"]),6);self.assertEqual(d["missingCells"],1)
    self.assertEqual(d["rows"][0],["UK","E12000007","London","region","All property types","2026-09","price-gbp",550000.0,"","revision possible"])
    self.assertEqual(d["rows"][1][6],"index-uk")
    self.assertNotIn("price-nok",str(d["rows"]))
    with self.assertRaises(ValueError):normalize((HEADER+ROW+ROW).encode(),"2026-12-04")
if __name__=="__main__":unittest.main()
