import io,json,sys,unittest,zipfile
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"scripts"))
import nordl_usgs_vintage_cf02 as m
class Review(unittest.TestCase):
    def test_inert_parts(self):
        f=io.BytesIO()
        with zipfile.ZipFile(f,"w") as z:
            z.writestr("xl/embeddings/oleObject1.bin",bytes.fromhex("d0cf11e0a1b11ae1")+b"test")
            z.writestr("xl/worksheets/sheet1.xml","<data/>")
        result=m.embedded_inventory(f.getvalue())
        self.assertEqual(len(result["parts"]),1)
        self.assertEqual(result["parts"][0]["format"],"ole_compound")
        self.assertFalse(result["parts"][0]["executed"])
    def test_exact_endpoint(self):
        item=m.ITEMS["nickel_2024"][0]
        self.assertTrue(m.url_ok("https://www.sciencebase.gov/catalog/item/"+item+"?format=json",item,True))
        self.assertTrue(m.url_ok("https://www.sciencebase.gov/catalog/file/get/"+item+"?f=world.csv",item))
        for url in ["https://example.com/catalog/file/get/"+item+"?f=world.csv","https://www.sciencebase.gov/catalog/file/get/other?f=world.csv"]:
            self.assertFalse(m.url_ok(url,item))
    def test_catalog_identity(self):
        item=m.ITEMS["nickel_2024"][0]
        raw=json.dumps({"id":item,"title":"Mineral Commodity Summaries 2024 - NICKEL Data Release","files":[
            {"name":"world.csv","url":"https://www.sciencebase.gov/catalog/file/get/"+item+"?f=world.csv"},
            {"name":"other.csv","url":"https://example.com/file.csv"}]}).encode()
        out,files=m.metadata(raw,"nickel_2024")
        self.assertEqual(len(files),1)
        self.assertEqual(len(out["files"]),2)
        with self.assertRaises(ValueError):m.metadata(raw,"lithium_2024")
    def test_csv_counts_not_values(self):
        out=m.inspect_csv(b"Country,Year,Production\nWorld,2022,100\nWorld,2023,W\n","world.csv",2024)
        self.assertEqual(out["yearCandidates"],[2022,2023])
        self.assertEqual(out["sourceRows"],2)
        self.assertEqual(out["numericObservationsAdmitted"],0)
if __name__=="__main__":unittest.main()
