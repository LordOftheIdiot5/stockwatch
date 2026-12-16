"""Reproduce the sector browser suite's runpy builder outside scripts/."""
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest


class IsolatedCompanyBuild(unittest.TestCase):
    def test_runpy_with_no_scripts_on_import_path(self):
        root = Path(__file__).resolve().parents[1]
        script = root / "scripts/build_public_pages_v122.py"
        manifest = {
            "files": ["data/company-directory-v1.json", "data/onboarding-registry.json",
                      "data/unlisted-news-reviewed-n41.json", "data/unlisted-news-latest-n41.json"],
            "patterns": [],
            "derived": ["data/company-history-v1.json"],
        }
        code = ("import json,runpy,sys; before=sys.path.copy(); "
                "runpy.run_path(sys.argv[1])['build'](sys.argv[2],sys.argv[3],json.loads(sys.argv[4])); "
                "assert before==sys.path")
        with tempfile.TemporaryDirectory() as work:
            out = Path(work) / "site"
            subprocess.run([sys.executable, "-I", "-c", code, str(script), str(root),
                            str(out), json.dumps(manifest)], cwd=work, check=True, timeout=30)
            result = json.loads((out / "data/company-history-v1.json").read_text(encoding="utf-8"))
            directory = json.loads((out / "data/company-directory-v1.json").read_text(encoding="utf-8"))
            self.assertEqual(result["generation"], directory["generation"])
            self.assertEqual(set(result["periods"]), {c["id"] for c in directory["companies"]})
            self.assertTrue(set(result["addedAt"]) <= result["periods"].keys())
            self.assertFalse((out / "scripts").exists())


if __name__ == "__main__":
    unittest.main()
