import pathlib,sys,unittest
sys.path.insert(0,str(pathlib.Path(__file__).resolve().parents[1]/"scripts"))
from global_mineral_source_n81 import inspect,ITEM,select_archive
class Test(unittest.TestCase):
 def fixture(self):
    return {"id":ITEM,"title":"Global Distribution of Selected Mines, Deposits, and Districts of Critical Minerals","files":[{"name":"test.zip","url":"https://www.sciencebase.gov/catalog/file/get/"+ITEM+"?f=abc","size":100}]}
 def test_catalog(self):
    self.assertEqual(inspect(self.fixture())["referencePeriod"],"2017")
 def test_host(self):
    d=self.fixture();d["files"][0]["url"]="https://example.com/test.zip"
    with self.assertRaises(ValueError):inspect(d)
 def test_archive_selector(self):
    d=inspect(self.fixture());d["files"][0]["name"]="PP1802_CritMin_Shapefiles.zip"
    d["files"][0]["url"]="https://www.sciencebase.gov/catalog/file/get/"+ITEM+"?f=__disk__0123456789abcdef"
    self.assertEqual(select_archive(d)["size"],100)
    d["files"][0]["url"]="https://www.sciencebase.gov/catalog/file/get/"+ITEM+"?name=test.zip"
    with self.assertRaises(ValueError):select_archive(d)
 def test_id(self):
    d=self.fixture();d["id"]="other"
    with self.assertRaises(ValueError):inspect(d)
if __name__=="__main__":unittest.main()
