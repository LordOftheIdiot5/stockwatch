import contextlib,io,json,sys,tempfile,unittest
from pathlib import Path
from unittest.mock import patch
root=Path(__file__).resolve().parent
sys.path.insert(0,str(root/'scripts'))
from build_public_pages_v122 import build,public_paths,MANIFEST
from esef_publication_hold import PATH as ESEF,expected_public_bytes
manifest={'files':['index.html',ESEF,'data/fundamentals-sec-v1.json'],'patterns':[r'data/sec-companyfacts/[0-9]{10}\.json']}
MANIFEST.write_text(json.dumps(manifest))
for name,raw in {'index.html':b'index',ESEF:b'{"schemaVersion":1,"dataset":"esef-annual-fundamentals","asOf":"2026-12-10","companies":[{"metrics":{"assets":"1000"}}]}','data/fundamentals-sec-v1.json':b'sec','data/sec-companyfacts/0000000001.json':b'history'}.items():
 p=root/name;p.parent.mkdir(parents=True,exist_ok=True);p.write_bytes(raw)
import verify_pages_release as v
class Tests(unittest.TestCase):
 def check(self,fetch,attempts=1,probe=lambda p,n:404):
  with contextlib.redirect_stdout(io.StringIO()):return v.check(attempts=attempts,interval=0,fetch=fetch,probe=probe)
 def good(self,p,n):return expected_public_bytes(p,(root/p).read_bytes())
 def test_artifact_parity(self):
  with tempfile.TemporaryDirectory() as d:
   out=Path(d)/'artifact';build(root,out,manifest);self.assertEqual({p.relative_to(out).as_posix() for p in out.rglob('*') if p.is_file()},set(v.PATHS)|{'.nojekyll'});self.assertTrue(all((out/p).read_bytes()==self.good(p,1) for p in v.PATHS))
 def test_raw_esef_rejected(self):
  with self.assertRaises(RuntimeError):self.check(lambda p,n:(root/p).read_bytes())
 def test_stale_sec_rejected(self):
  with self.assertRaises(RuntimeError):self.check(lambda p,n:b'bad' if p=='data/fundamentals-sec-v1.json' else self.good(p,n))
 def test_exclusion_rejected(self):
  with self.assertRaises(RuntimeError):self.check(self.good,probe=lambda p,n:403)
 def test_large_read(self):
  class R(io.BytesIO):
   status=200
   def geturl(self):return 'fixture'
  raw=b'x'*(3*1024*1024);self.assertEqual(v.read_public_response(R(raw),'fixture',len(raw)),raw);self.assertNotEqual(v.read_public_response(R(raw+b'x'),'fixture',len(raw)),raw)
 def test_redirect_and_partial(self):
  class R(io.BytesIO):
   status=206
   def geturl(self):return 'fixture'
  with self.assertRaises(ValueError):v.read_public_response(R(b'x'),'fixture',1)
  R.status=200
  with self.assertRaises(ValueError):v.read_public_response(R(b'x'),'other',1)
 def test_retry_repeats_successes_negative_control(self):
  calls=[]
  def fetch(p,n):
   calls.append((p,n));return b'bad' if n==1 and p=='index.html' else self.good(p,n)
  self.check(fetch,2);self.assertEqual(len(calls),2*len(v.PATHS));self.assertIn(('data/fundamentals-sec-v1.json',2),calls)
 def test_mixed_deployments_accepted_negative_control(self):
  deployment=[]
  def fetch(p,n):
   deployment.append('A' if p=='index.html' else 'B');return self.good(p,n)
  self.check(fetch);self.assertEqual(set(deployment),{'A','B'})
 def test_noncanonical_path_negative_control(self):
  self.assertEqual(public_paths(root,{'files':['./index.html'],'patterns':[]}),{'./index.html'})
 def test_duplicate_path_silently_deduped_negative_control(self):
  self.assertEqual(public_paths(root,{'files':['index.html','index.html'],'patterns':[]}),{'index.html'})
 def test_arbitrary_file_exception_retried_negative_control(self):
  calls=[]
  def fetch(p,n):calls.append((p,n));raise ValueError('permanent')
  with self.assertRaises(RuntimeError):self.check(fetch,2)
  self.assertEqual(len(calls),2*len(v.PATHS))
 def test_path_alias_build_rejects_after_writing(self):
  with tempfile.TemporaryDirectory() as d:
   out=Path(d)/'artifact'
   with self.assertRaises(ValueError):build(root,out,{'files':['./index.html'],'patterns':[]})
   self.assertTrue((out/'index.html').exists())
if __name__=='__main__':unittest.main(verbosity=2)
