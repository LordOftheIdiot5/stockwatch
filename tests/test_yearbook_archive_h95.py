import hashlib,sys,unittest
from pathlib import Path
from unittest.mock import patch
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"scripts"))
import yearbook_archive_h95 as a
class Test(unittest.TestCase):
 def setUp(self):
    self.raw=b"country,value\nChile,100\n";self.sha=hashlib.sha256(self.raw).hexdigest();self.calls=[]
    self.release={"2024":{"doi":"https://doi.org/10.5066/P1KEQASH","files":{"test.csv":(self.sha,1)}}}
 def put(self,client,raw,key,metadata,mime):
    self.calls.append((key,raw));return "created"
 def test_exact_hash_and_count(self):
    a.validate(self.raw,self.sha,1)
    with self.assertRaises(ValueError):a.validate(self.raw,"0"*64,1)
    with self.assertRaises(ValueError):a.validate(self.raw,self.sha,2)
 def test_manifest_last(self):
    with patch.object(a,"RELEASES",self.release):
      d=a.archive(None,[("2024","test.csv",self.raw)],self.put)
    self.assertTrue(d["readbackVerified"]);self.assertEqual(d["files"],1)
    self.assertEqual(len(self.calls),2);self.assertIn("/manifests/",self.calls[-1][0])
 def test_no_partial_invalid_source(self):
    with patch.object(a,"RELEASES",self.release):
      for rows in ([],[("2024","test.csv",b"bad")],[("2024","test.csv",self.raw)]*2):
        with self.assertRaises(ValueError):a.archive(None,rows,self.put)
    self.assertEqual(self.calls,[])
if __name__=="__main__":unittest.main()
