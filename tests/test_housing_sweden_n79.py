import sys,unittest,io,zipfile
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"scripts"))
from housing_sweden_n79 import normalize,extract
class Test(unittest.TestCase):
 def test_exact_municipality_and_source_unit(self):
    raw='region;observations;2024;2025\n0180 Stockholm;Purchase price, average in 1 000 SEK;7000;7100\n0180 Stockholm;Number;120;130\n0010 Greater Stockholm;Number;1000;1100\n'.encode()
    d=normalize(raw);self.assertEqual(d["municipalityCodes"],["0180"]);self.assertEqual(d["numericReviewed"],4)
    self.assertEqual(d["observations"][1]["rawValue"],"7100")
    with self.assertRaises(ValueError):normalize(raw.replace(b"0180 Stockholm",b"0180 Other"))
 def test_live_long_format(self):
    d=normalize("region;year;observations;Sold one- and two-dwelling buildings\nStockholm;2025;Number;130\nStockholm;2025;Purchase price, average in 1 000 SEK;7100\n".encode())
    self.assertEqual(d["numericReviewed"],2)
    self.assertEqual(d["municipalityCodes"],["0180"])
 def test_property_types_separate(self):
    d=normalize("region;year;observations;type of real estate;Sold one- and two-dwelling buildings\n0180 Stockholm;2025;Number;Permanent;130\n0180 Stockholm;2025;Number;Seasonal;10\n".encode())
    self.assertEqual(d["numericReviewed"],2)
    self.assertEqual({x["propertyType"] for x in d["observations"]},{"Permanent","Seasonal"})
 def test_archive(self):
    b=io.BytesIO()
    with zipfile.ZipFile(b,"w") as z:z.writestr("TAB1166_en.csv","a;b;c")
    self.assertEqual(extract(b.getvalue()),b"a;b;c")
if __name__=="__main__":unittest.main()
