import sys,unittest
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"scripts"))
from mineral_yearbook_tables_h94 import inspect_csv
class Test(unittest.TestCase):
 def test_source_rows(self):
    d=inspect_csv(b'Country,Production,Status\nChile,100,estimated\nPeru,,withheld\n')
    self.assertEqual(d["rows"],2);self.assertEqual(d["nonemptyByField"]["Production"],1)
 def test_duplicate_header(self):
    with self.assertRaises(ValueError):inspect_csv(b'a,a\n1,2\n')
 def test_wrong_width(self):
    with self.assertRaises(ValueError):inspect_csv(b'a,b\n1\n')
if __name__=="__main__":unittest.main()
