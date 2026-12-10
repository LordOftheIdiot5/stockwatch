"""Current hold workflow must not have any provider or publication authority."""
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
WF = ROOT / ".github/workflows/esef-public-fundamentals.yml"

class PushGateTests(unittest.TestCase):
    def test_hold_workflow_read_only(self):
        text = WF.read_text()
        for forbidden in ("contents: write", "actions: write", "secrets.", "GH_TOKEN", "git push", "git commit", "gh workflow run", "boto3", "pip install"):
            with self.subTest(forbidden=forbidden):
                self.assertNotIn(forbidden, text)
        self.assertEqual(text.count("persist-credentials: false"), 2)
        self.assertIn("run: python scripts/esef_public_fundamentals.py", text)
        self.assertIn("run: python tests/test_esef_retained_guard.py", text)
        self.assertIn("40 5 * * *", text)

if __name__ == "__main__":
    unittest.main()
