import json
import tempfile
import unittest
from pathlib import Path
from local_backup_manifest import create, verify

class ManifestTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.root = Path(self.temp.name)
        (self.root / "database.sql").write_bytes(b"CREATE TABLE x(a);\n")
    def tearDown(self):
        self.temp.cleanup()
    def test_create_verify_and_no_overwrite(self):
        a = create(self.root, ["database.sql"])
        self.assertEqual(a["manifestSha256"], verify(self.root)["manifestSha256"])
        with self.assertRaises(FileExistsError):
            create(self.root, ["database.sql"])
    def test_same_size_tamper(self):
        create(self.root, ["database.sql"])
        p = self.root / "database.sql"
        p.write_bytes(p.read_bytes().replace(b"x", b"y"))
        with self.assertRaises(ValueError):
            verify(self.root)
    def test_missing(self):
        create(self.root, ["database.sql"])
        (self.root / "database.sql").unlink()
        with self.assertRaises(FileNotFoundError):
            verify(self.root)
    def test_invalid_and_duplicate_paths(self):
        for names in ([], ["../database.sql"], ["C:/database.sql"], ["database.sql","DATABASE.SQL"], ["manifest.json"], ["NUL.txt"]):
            with self.subTest(names=names), self.assertRaises(ValueError):
                create(self.root, names)
    def test_symlink(self):
        try:
            (self.root / "alias.sql").symlink_to(self.root / "database.sql")
        except OSError:
            self.skipTest("symlinks unavailable")
        with self.assertRaises(ValueError):
            create(self.root, ["alias.sql"])
    def test_tampered_manifest(self):
        create(self.root, ["database.sql"])
        p = self.root / "manifest.json"
        d = json.loads(p.read_text())
        d["files"][0]["path"] = "../database.sql"
        p.write_text(json.dumps(d))
        with self.assertRaises(ValueError):
            verify(self.root)
    def test_independent_expected_digest(self):
        original = create(self.root, ["database.sql"])
        self.assertTrue(verify(self.root, original["manifestSha256"])["expectedManifestMatched"])
        self.assertFalse(verify(self.root)["expectedManifestMatched"])
        # Replacing both data and manifest can pass a self-consistency check.
        (self.root / "manifest.json").unlink()
        (self.root / "database.sql").write_bytes(b"CREATE TABLE y(a);\\n")
        create(self.root, ["database.sql"])
        self.assertTrue(verify(self.root)["verified"])
        with self.assertRaisesRegex(ValueError, "manifest digest mismatch"):
            verify(self.root, original["manifestSha256"])
        with self.assertRaisesRegex(ValueError, "invalid expected"):
            verify(self.root, "bad")
    def test_duplicate_json_key_rejected(self):
        create(self.root, ["database.sql"])
        p = self.root / "manifest.json"
        raw = p.read_text()
        p.write_text(raw.replace('"schemaVersion": 1', '"schemaVersion": 2, "schemaVersion": 1'))
        with self.assertRaisesRegex(ValueError, "duplicate manifest key"):
            verify(self.root)
    def test_boolean_schema_version_rejected(self):
        create(self.root, ["database.sql"])
        p = self.root / "manifest.json"
        d = json.loads(p.read_text())
        d["schemaVersion"] = True
        p.write_text(json.dumps(d))
        with self.assertRaisesRegex(ValueError, "manifest contract"):
            verify(self.root)
    def test_empty(self):
        (self.root / "empty").touch()
        with self.assertRaises(ValueError):
            create(self.root, ["empty"])

if __name__ == "__main__":
    unittest.main()
