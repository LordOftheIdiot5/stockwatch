import hashlib, unittest, tempfile, contextlib, io
from pathlib import Path
from unittest.mock import patch
from preserve import propose, RAW_SHA, BASE
P=Path(__file__).resolve().parent/'inputs/esef_public_fundamentals.py'
class Preserve(unittest.TestCase):
    def setUp(self):
        self.raw=P.read_bytes();self.assertEqual(hashlib.sha1(b'blob '+str(len(self.raw)).encode()+b'\0'+self.raw).hexdigest(),BASE)
        self.ns={'__file__':str(P),'__name__':'candidate'};exec(compile(propose(self.raw),str(P),'exec'),self.ns)
    def test_exact_base_and_noop_with_stub_hash(self):
        # Actual retained ESEF bytes not recovered this turn. Stub hash only for positive branch.
        with tempfile.TemporaryDirectory() as d:
            p=Path(d)/'retained.json';p.write_bytes(b'fixture');self.ns['OUT']=p
            class H:
                def hexdigest(self):return RAW_SHA
            with patch('hashlib.sha256',return_value=H()),contextlib.redirect_stdout(io.StringIO()) as out:self.ns['main']()
            self.assertIn('"changed": false',out.getvalue());self.assertEqual(p.read_bytes(),b'fixture');self.assertEqual(P.read_bytes(),self.raw)
    def test_changed_bytes_held_without_write(self):
        with tempfile.TemporaryDirectory() as d:
            p=Path(d)/'retained.json';p.write_bytes(b'changed');self.ns['OUT']=p
            self.assertRaises(ValueError,self.ns['main']);self.assertEqual(p.read_bytes(),b'changed')
    def test_missing_evidence_fails(self):
        with tempfile.TemporaryDirectory() as d:
            self.ns['OUT']=Path(d)/'missing';self.assertRaises(FileNotFoundError,self.ns['main']);self.assertFalse(self.ns['OUT'].exists())
    def test_wrong_base_rejected(self):self.assertRaises(ValueError,propose,self.raw+b'\n')
if __name__=='__main__':unittest.main()
