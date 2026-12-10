import json,tempfile,unittest
from pathlib import Path
from esef_publication_hold import hold,held_bytes,expected_public_bytes,PATH,STATUS
from build_public_pages_v122 import build

class HoldTests(unittest.TestCase):
    def setUp(self):
        self.doc={"schemaVersion":1,"dataset":"esef-annual-fundamentals","asOf":"2026-12-10","companies":[{"issuerLei":"example","metrics":{"assets":"999999999"}}]}
    def test_all_amounts_held(self):
        raw=json.dumps(self.doc).encode()
        out=held_bytes(raw)
        self.assertEqual(json.loads(out)["companies"],[])
        self.assertNotIn(b"999999999",out)
        self.assertNotIn(b"example",out)
        self.assertEqual(json.loads(out)["publicationStatus"],STATUS)
        self.assertEqual(held_bytes(out),out)
    def test_other_datasets_unchanged(self):
        for path in ["data/fundamentals-sec-v1.json","data/fundamentals.json","index.html"]:
            self.assertEqual(expected_public_bytes(path,b"untouched"),b"untouched")
    def test_malformed_inputs(self):
        for bad in [None,{},dict(self.doc,schemaVersion=True),dict(self.doc,asOf="2026-02-30"),dict(self.doc,companies=None),dict(self.doc,dataset="other")]:
            with self.subTest(bad=bad),self.assertRaises(ValueError):
                hold(bad)
        for raw in [b'{"schemaVersion":1,"schemaVersion":1}',b'{"x":NaN}',b'not json']:
            with self.assertRaises(ValueError):held_bytes(raw)
    def test_bound(self):
        with self.assertRaises(ValueError):held_bytes(b' '*(16*1024*1024+1))
    def test_builder_before_output_creation(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp)/"repo";root.mkdir()
            p=root/PATH;p.parent.mkdir();p.write_bytes(b"broken")
            out=Path(tmp)/"public"
            with self.assertRaises(ValueError):build(root,out,{"files":[PATH],"patterns":[]})
            self.assertFalse(out.exists())
            p.write_bytes(json.dumps(self.doc).encode())
            prior=p.read_bytes()
            build(root,out,{"files":[PATH],"patterns":[]})
            self.assertEqual((out/PATH).read_bytes(),held_bytes(prior))
            self.assertEqual(p.read_bytes(),prior)
    def test_builder_keeps_SEC_bytes(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp)/'repo';root.mkdir();p=root/PATH;p.parent.mkdir();p.write_bytes(json.dumps(self.doc).encode());sec='data/fundamentals-sec-v1.json';(root/sec).write_bytes(b'SEC fixture')
            out=Path(tmp)/'public';build(root,out,{'files':[PATH,sec],'patterns':[]})
            self.assertEqual((out/sec).read_bytes(),b'SEC fixture');self.assertEqual(json.loads((out/PATH).read_bytes())['companies'],[])
if __name__=='__main__':unittest.main()
