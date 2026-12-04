import sys,unittest,io,zipfile
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"scripts"))
from mining_facilities_review_n78 import catalog,csv_review,review,ITEM,TITLE
class Test(unittest.TestCase):
 def test_catalog_scope(self):
    u="https://www.sciencebase.gov/catalog/file/get/"+ITEM+"?f=opaque"
    d={"id":ITEM,"title":TITLE,"files":[{"name":"facilities.csv","url":u}]}
    self.assertEqual(catalog(d),[("facilities.csv",u)])
    with self.assertRaises(ValueError):catalog({**d,"files":[{"name":"facilities.csv","url":u.replace("www.sciencebase.gov","example.org")}]})
 def test_counts_only(self):
    x=csv_review(b"Name,Commodity,Status\nExample,Copper,\nOther,Iron,Operating\n")
    self.assertEqual(x["rows"],2);self.assertEqual(x["nonemptyByField"]["Status"],1);self.assertNotIn("Example",str(x))
    b=io.BytesIO()
    with zipfile.ZipFile(b,"w") as z:z.writestr("a.csv","Name,Commodity\nExample,Copper\n")
    self.assertEqual(review("x.zip",b.getvalue())[0]["rows"],1)
if __name__=="__main__":unittest.main()
