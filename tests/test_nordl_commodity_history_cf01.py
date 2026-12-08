import io,sys,unittest
from pathlib import Path
from openpyxl import Workbook
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"scripts"))
import nordl_commodity_history_cf01 as m
NAMES=["Copper","Aluminum","Nickel","Zinc","Gold","Silver","Crude oil, Brent","Crude oil, WTI","Iron ore, cfr spot"]
def workbook(duplicate=False,bad=False,multirow=False):
    book=Workbook();s=book.active;s.title="Monthly Prices"
    s.append(["World Bank Commodity Price Data"])
    if multirow:
        s.append([None,*["CODE_"+str(i) for i in range(len(NAMES))]])
        s.append([None,*["($/mt)"]*len(NAMES)])
        s.append([None,*NAMES])
    else:
        s.append([None,*NAMES])
        s.append([None,*["$/mt"]*len(NAMES)])
    s.append(["2005M01",*([1]*len(NAMES))])
    s.append(["2005M02",*[("…" if multirow else None) if i==0 else 2 for i in range(len(NAMES))]])
    s.append(["2005M01" if duplicate else "2005M03",*["bad" if bad and i==0 else 3 for i in range(len(NAMES))]])
    b=io.BytesIO();book.save(b);book.close();return b.getvalue()
class History(unittest.TestCase):
    def test_exact_metadata_and_gaps(self):
        r=m.inspect(workbook(),2026*12)
        copper=next(x for x in r["series"] if x["id"]=="copper")
        self.assertEqual((copper["records"],copper["internalMissingMonths"],copper["firstPeriod"],copper["lastPeriod"]),(2,1,"2005-01","2005-03"))
        self.assertEqual(r["numericObservations"],26)
        self.assertFalse(r["publicPublication"]);self.assertFalse(r["archiveWritten"]);self.assertFalse(r["seriesRightsReviewed"])
    def test_multirow_units_and_unicode_blank(self):
        r=m.inspect(workbook(multirow=True),2026*12)
        copper=next(x for x in r["series"] if x["id"]=="copper")
        self.assertEqual((copper["sourceColumn"],copper["sourceUnit"],copper["records"],copper["blankSourceRows"]),("Copper","($/mt)",2,1))
    def test_invalid_values_and_duplicate(self):
        for raw in [workbook(duplicate=True),workbook(bad=True)]:
            with self.assertRaises(ValueError):m.inspect(raw,2026*12)
    def test_potash_footnotes_and_normalization(self):
        self.assertEqual(m.source_name("Potassium chloride **"),"potassium chloride")
        self.assertIn(m.source_name("Potassium chloride (muriate of potash)"),m.TARGETS["potassium_chloride"])
        normalized={}
        r=m.inspect(workbook(),2026*12,normalized)
        self.assertEqual(normalized["copper"],[["2005-01",1],["2005-03",3]])
        self.assertEqual(sum(map(len,normalized.values())),r["numericObservations"])
    def test_future_and_invalid_period(self):
        with self.assertRaises(ValueError):m.inspect(workbook(),2005*12)
        self.assertIsNone(m.month("2005M13"))
if __name__=="__main__":unittest.main()
