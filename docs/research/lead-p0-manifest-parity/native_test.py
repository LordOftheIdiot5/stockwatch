import contextlib
import io
import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
import sys
root=Path(__file__).resolve().parent
sys.path.insert(0,str(root/'scripts'))
from build_public_pages_v122 import build, public_paths, MANIFEST
from esef_publication_hold import PATH as ESEF, expected_public_bytes
MANIFEST.write_text(json.dumps({'files':['index.html',ESEF,'data/fundamentals-sec-v1.json'],'patterns':[r'data/sec-companyfacts/[0-9]{10}\.json']}))
for name,raw in {'index.html':b'index',ESEF:b'{"schemaVersion":1,"dataset":"esef-annual-fundamentals","asOf":"2026-12-10","companies":[{"metrics":{"assets":"1000"}}]}','data/fundamentals-sec-v1.json':b'sec','data/sec-companyfacts/0000000001.json':b'history','data/sec-companyfacts/not-selected.txt':b'private'}.items():
    p=root/name;p.parent.mkdir(parents=True,exist_ok=True);p.write_bytes(raw)
import verify_pages_release as v

class Tests(unittest.TestCase):
    def check(self,fetch=None,probe=lambda p,n:404):
        with contextlib.redirect_stdout(io.StringIO()):
            return v.check(attempts=1,interval=0,fetch=fetch or (lambda p,n:expected_public_bytes(p,(root/p).read_bytes())),probe=probe)
    def test_inventory(self):
        self.assertEqual(set(v.PATHS),{'index.html',ESEF,'data/fundamentals-sec-v1.json','data/sec-companyfacts/0000000001.json'})
    def test_builder_verifier_parity(self):
        with tempfile.TemporaryDirectory() as d:
            out=Path(d)/'public';build(root,out,json.loads(MANIFEST.read_text()))
            self.assertEqual({p.relative_to(out).as_posix() for p in out.rglob('*') if p.is_file()},set(v.PATHS)|{'.nojekyll'})
            for p in v.PATHS:self.assertEqual((out/p).read_bytes(),expected_public_bytes(p,(root/p).read_bytes()))
            self.assertEqual(json.loads((out/ESEF).read_bytes())['companies'],[])
            self.assertNotEqual((out/ESEF).read_bytes(),(root/ESEF).read_bytes())
    def test_dynamic_new_file(self):
        p=root/'data/sec-companyfacts/0000000002.json';p.write_bytes(b'new')
        try:self.assertIn(p.relative_to(root).as_posix(),self.check())
        finally:p.unlink()
    def test_stale_sec_rejected(self):
        with self.assertRaises(RuntimeError):self.check(fetch=lambda p,n:b'wrong' if p=='data/fundamentals-sec-v1.json' else expected_public_bytes(p,(root/p).read_bytes()))
    def test_raw_esef_rejected(self):
        with self.assertRaises(RuntimeError):self.check(fetch=lambda p,n:(root/p).read_bytes())
    def test_exclusion_fails_closed(self):
        with self.assertRaises(RuntimeError):self.check(probe=lambda p,n:403)
    def test_missing_path(self):
        with self.assertRaises(ValueError):public_paths(root,{'files':['absent'],'patterns':[]})
    def test_unsafe_path(self):
        with self.assertRaises(ValueError):public_paths(root,{'files':['../outside'],'patterns':[]})
    def test_symlink(self):
        p=root/'data/sec-companyfacts/0000000003.json';p.symlink_to(root/'index.html')
        try:
            with self.assertRaises(ValueError):v.release_paths(root)
        finally:p.unlink()
    def test_response_bounds(self):
        class Response(io.BytesIO):
            status=200
            def geturl(self):return v.BASE+'asset'
        raw=b'x'*(3*1024*1024);url=v.BASE+'asset'
        self.assertEqual(v.read_public_response(Response(raw),url,len(raw)),raw)
        self.assertNotEqual(v.read_public_response(Response(raw+b'!'),url,len(raw)),raw)
        self.assertNotEqual(v.read_public_response(Response(raw[:-1]),url,len(raw)),raw)
        with self.assertRaises(ValueError):v.read_public_response(Response(raw),'https://example.invalid/asset',len(raw))
        bad=Response(raw);bad.status=206
        with self.assertRaises(ValueError):v.read_public_response(bad,url,len(raw))

if __name__=='__main__':unittest.main(verbosity=2)
