import unittest,tempfile,hashlib
from pathlib import Path
from esef_retained_guard import verify_retained
class GuardTests(unittest.TestCase):
    def test_read_only(self):
        with tempfile.TemporaryDirectory() as d:
            p=Path(d)/'raw.json'; raw=b'{"companies":[{"metrics":{"assets":"1000"}}]}'
            p.write_bytes(raw); digest=hashlib.sha256(raw).hexdigest()
            self.assertEqual(verify_retained(p,digest),digest)
            self.assertEqual(p.read_bytes(),raw)
    def test_changed(self):
        with tempfile.TemporaryDirectory() as d:
            p=Path(d)/'raw'; p.write_bytes(b'changed')
            with self.assertRaises(ValueError): verify_retained(p,hashlib.sha256(b'original').hexdigest())
            self.assertEqual(p.read_bytes(),b'changed')
    def test_missing(self):
        with tempfile.TemporaryDirectory() as d:
            with self.assertRaises(ValueError): verify_retained(Path(d)/'missing')
    def test_symlink(self):
        with tempfile.TemporaryDirectory() as d:
            target=Path(d)/'target'; target.write_bytes(b'original')
            p=Path(d)/'link'; p.symlink_to(target)
            with self.assertRaises(ValueError): verify_retained(p,hashlib.sha256(b'original').hexdigest())
            self.assertEqual(target.read_bytes(),b'original')
unittest.main(verbosity=2)
