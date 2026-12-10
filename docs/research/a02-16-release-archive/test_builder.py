import hashlib,json,tempfile,unittest
from pathlib import Path
from build_public_pages_v122 import build
from esef_publication_hold import PATH,held_bytes
class Builder(unittest.TestCase):
 def setUp(self):
  self.t=tempfile.TemporaryDirectory();self.addCleanup(self.t.cleanup);self.root=Path(self.t.name)/'checkout';self.root.mkdir();self.out=Path(self.t.name)/'artifact';self.esef=dict(schemaVersion=1,dataset='esef-annual-fundamentals',asOf='2026-12-09',companies=[dict(metrics={str(j):i for j in range(9 if i<57 else 8)}) for i in range(96)]);self.raw=json.dumps(self.esef).encode();self.write(PATH,self.raw);self.write('data/fundamentals-sec-v1.json',b'{"synthetic":true}\n');self.write('data/sec-companyfacts/0000080420.json',b'{"synthetic":true}\n');self.manifest=dict(files=[PATH,'data/fundamentals-sec-v1.json'],patterns=[r'data/sec-companyfacts/[0-9]{10}\.json'])
 def write(self,path,raw):
  p=self.root/path;p.parent.mkdir(parents=True,exist_ok=True);p.write_bytes(raw)
 def test_reduced_artifact(self):
  self.assertEqual(sum(len(c['metrics']) for c in self.esef['companies']),825);r=build(self.root,self.out,self.manifest);self.assertEqual(r['files'],3);self.assertEqual((self.root/PATH).read_bytes(),self.raw);b=(self.out/PATH).read_bytes();self.assertEqual(json.loads(b)['companies'],[]);self.assertEqual(hashlib.sha256(b).hexdigest(),'74e58e6ded9af0180f41e07c1e8146b39b325391239ac701f4091fe8f01bf53b');self.assertEqual({p.relative_to(self.out).as_posix() for p in self.out.rglob('*') if p.is_file()},{PATH,'data/fundamentals-sec-v1.json','data/sec-companyfacts/0000080420.json','.nojekyll'});self.assertEqual((self.out/'data/fundamentals-sec-v1.json').read_bytes(),(self.root/'data/fundamentals-sec-v1.json').read_bytes());self.assertEqual((self.out/'data/sec-companyfacts/0000080420.json').read_bytes(),(self.root/'data/sec-companyfacts/0000080420.json').read_bytes())
 def test_malformed(self):
  self.write(PATH,b'{"schemaVersion":1,"schemaVersion":1}');self.assertRaises(ValueError,build,self.root,self.out,self.manifest);self.assertFalse(self.out.exists())
 def test_missing(self):
  (self.root/'data/fundamentals-sec-v1.json').unlink();self.assertRaises(ValueError,build,self.root,self.out,self.manifest);self.assertFalse(self.out.exists())
 def test_symlink(self):
  p=self.root/'data/sec-companyfacts/0000080420.json';p.unlink();p.symlink_to(self.root/PATH);self.assertRaises(ValueError,build,self.root,self.out,self.manifest);self.assertFalse(self.out.exists())
