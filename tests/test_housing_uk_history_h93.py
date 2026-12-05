import sys,unittest
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"scripts"))
from housing_uk_n78 import normalize
HEADER="Date,RegionName,AreaCode,AveragePrice,Index,SalesVolume,DetachedPrice,SemiDetachedPrice,TerracedPrice,FlatPrice\n"
RAW=(HEADER+"2016-09,London,E12000007,400000,80,100,500000,450000,420000,350000\n2026-09,London,E12000007,500000,100,90,600000,550000,520000,450000\n").encode()
class Test(unittest.TestCase):
 def test_window(self):
    a=normalize(RAW,"2026-12-05")
    b=normalize(RAW,"2026-12-05",start="2016-09",end="2026-09")
    self.assertEqual(len(a["rows"]),7)
    self.assertEqual(len(b["rows"]),14)
    self.assertEqual(b["rows"][-7:],a["rows"])
 def test_invalid_window(self):
    with self.assertRaises(ValueError):normalize(RAW,"2026-12-05",start="2016-19")
if __name__=="__main__":unittest.main()
