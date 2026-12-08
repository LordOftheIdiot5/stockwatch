import io,sys,unittest
from pathlib import Path
from openpyxl import Workbook
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"scripts"))
import nordl_usgs_history_cf02 as m
def fixture(horizontal=False,short=False):
    b=Workbook();s=b.active;s.title="Data"
    s.append(["USGS test workbook"])
    if horizontal:
        s.append(["Metric",*range(2000,2021)])
        s.append(["Production",*range(21)])
    else:
        s.append(["Year","Production","Unit value"])
        s.append(["","metric tons","USD per metric ton"])
        for y in range(2000,2005 if short else 2021):s.append([y,10,20])
    f=io.BytesIO();b.save(f);return f.getvalue()
class Review(unittest.TestCase):
    def test_vertical(self):
        d=m.inspect(fixture(),"lithium");c=d["annualGridCandidates"][0]
        self.assertEqual((c["firstYear"],c["lastYear"],c["yearRows"],c["numericCellsUnclassified"]),(2000,2020,21,42))
        self.assertEqual(d["admittedObservations"],0);self.assertFalse(d["archiveWritten"]);self.assertFalse(d["unitDefinitionsVerified"])
    def test_horizontal(self):
        d=m.inspect(fixture(horizontal=True),"lithium")
        self.assertTrue(any(x.get("yearColumns")==21 for x in d["annualGridCandidates"]))
    def test_reject_short_or_oversized(self):
        with self.assertRaises(ValueError):m.inspect(fixture(short=True),"lithium")
        with self.assertRaises(ValueError):m.inspect(b"x"*(m.MAX+1),"lithium")
if __name__=="__main__":unittest.main()
