import json,tempfile,unittest
from pathlib import Path
from artifact_receipt import verify,git_blob
from build_public_pages_v122 import build
from esef_publication_hold import PATH
class Receipt(unittest.TestCase):
 def setUp(self):
  self.t=tempfile.TemporaryDirectory();self.addCleanup(self.t.cleanup);self.root=Path(self.t.name)/'root';self.root.mkdir();self.out=Path(self.t.name)/'out';self.files={PATH:json.dumps(dict(schemaVersion=1,dataset='esef-annual-fundamentals',asOf='2026-12-09',companies=[{'amount':999}])).encode(),'data/fundamentals-sec-v1.json':b'synthetic-sec','data/sec-companyfacts/0000000001.json':b'synthetic-history'}
  for n,v in self.files.items():
   p=self.root/n;p.parent.mkdir(parents=True,exist_ok=True);p.write_bytes(v)
  self.manifest=dict(files=[PATH,'data/fundamentals-sec-v1.json'],patterns=[r'data/sec-companyfacts/[0-9]{10}\.json']);self.inventory={'expectedPaths':[dict(path=n,sourceBlob=git_blob(v),mode='100644') for n,v in self.files.items()]};build(self.root,self.out,self.manifest)
 def check(self):return verify(self.root,self.out,self.inventory,self.manifest)
 def test_all_files(self):r=self.check();self.assertEqual(r['files'],3);self.assertFalse(r['productionAuthorized'])
 def test_extra(self):(self.out/'extra').write_text('x');self.assertRaises(ValueError,self.check)
 def test_tampered_output(self):(self.out/'data/fundamentals-sec-v1.json').write_bytes(b'wrong');self.assertRaises(ValueError,self.check)
 def test_tampered_source(self):(self.root/PATH).write_bytes(b'wrong');self.assertRaises(ValueError,self.check)
 def test_duplicate_inventory(self):self.inventory['expectedPaths'].append(self.inventory['expectedPaths'][0]);self.assertRaises(ValueError,self.check)
 def test_missing_dynamic(self):(self.out/'data/sec-companyfacts/0000000001.json').unlink();self.assertRaises(ValueError,self.check)
