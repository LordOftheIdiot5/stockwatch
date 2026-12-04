import sys,unittest,csv,io
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"scripts"))
from mining_source_review_n76 import choose,review,ITEM,FILENAME,FIELDS
class Mining(unittest.TestCase):
 def test_catalog(self):
    u="https://www.sciencebase.gov/catalog/file/get/"+ITEM+"?name="+FILENAME
    d={"id":ITEM,"title":"Mineral Commodity Summaries 2026 Data Release","files":[{"name":FILENAME,"url":u}]}
    self.assertEqual(choose(d),u)
    v=u.replace("?name="+FILENAME,"?f=opaque-catalog-selector");self.assertEqual(choose({**d,"files":[{"name":FILENAME,"url":v}]}),v)
    with self.assertRaises(ValueError):choose({**d,"files":[{"name":FILENAME,"url":v+"&f=second"}]})
    with self.assertRaises(ValueError):choose({**d,"id":"other"})
    with self.assertRaises(ValueError):choose({**d,"files":[{"name":FILENAME,"url":u.replace("www.sciencebase.gov","example.org")}]})
 def test_values_and_notes(self):
    b=io.StringIO();w=csv.writer(b);w.writerow(FIELDS)
    w.writerow(["Copper","World","Copper","Example","Mine production","","metric tons","2025","100","estimated","Yes",""])
    w.writerow(["Copper","World","Copper","Other","Mine production","","metric tons","2025","W","withheld","Yes",""])
    r=review(b.getvalue().encode());self.assertEqual(r["counts"]["numeric"],1);self.assertEqual(r["counts"]["nonNumericOrMissing"],1);self.assertEqual(r["counts"]["withNotes"],2);self.assertFalse(r["published"])
 def test_schema(self):
    with self.assertRaises(ValueError):review(b"Country,Value\nExample,100\n")
if __name__=="__main__":unittest.main()
