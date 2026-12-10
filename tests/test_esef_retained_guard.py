import contextlib
import hashlib
import io
import json
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
from esef_retained_guard import verify_retained, RETAINED_SHA256
import esef_public_fundamentals as publisher

class RetainedGuardTests(unittest.TestCase):
    def test_fixture_read_only(self):
        with tempfile.TemporaryDirectory() as tmp:
            p = Path(tmp) / "raw.json"
            raw = b'{"companies":[{"metrics":{"assets":"1000"}}]}'
            p.write_bytes(raw)
            digest = hashlib.sha256(raw).hexdigest()
            self.assertEqual(verify_retained(p, digest), digest)
            self.assertEqual(p.read_bytes(), raw)
            with self.assertRaises(ValueError):
                verify_retained(p)
            p.write_bytes(b"changed")
            with self.assertRaises(ValueError):
                verify_retained(p, digest)
    def test_missing_and_symlink(self):
        with tempfile.TemporaryDirectory() as tmp:
            p = Path(tmp) / "missing"
            with self.assertRaises(ValueError):
                verify_retained(p)
            target = Path(tmp) / "target"
            target.write_bytes(b"original")
            p.symlink_to(target)
            with self.assertRaises(ValueError):
                verify_retained(p, hashlib.sha256(b"original").hexdigest())
    def test_actual_retained_publisher_no_write(self):
        p = ROOT / "data" / "fundamentals-esef-v1.json"
        raw = p.read_bytes()
        self.assertEqual(verify_retained(p), RETAINED_SHA256)
        d = json.loads(raw)
        self.assertEqual(len(d["companies"]), 96)
        self.assertEqual(sum(len(x["metrics"]) for x in d["companies"]), 825)
        output = io.StringIO()
        with contextlib.redirect_stdout(output):
            publisher.main()
        self.assertIn("ESEF_PUBLIC_HELD", output.getvalue())
        self.assertEqual(p.read_bytes(), raw)
        with self.assertRaises(ValueError):
            publisher.write_if_changed({"companies": []}, p)
        self.assertEqual(p.read_bytes(), raw)
    def test_publisher_rejects_changed_input(self):
        with tempfile.TemporaryDirectory() as tmp:
            p = Path(tmp) / "changed.json"
            p.write_bytes(b"changed")
            with patch.object(publisher, "OUT", p), self.assertRaises(ValueError):
                publisher.main()
            self.assertEqual(p.read_bytes(), b"changed")

if __name__ == "__main__":
    unittest.main()
