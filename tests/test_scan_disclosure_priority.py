"""Material ownership/PDMR notices must not be filtered as routine scan noise."""
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
from scan import is_routine


class MaterialDisclosurePriority(unittest.TestCase):
    def test_major_holding_and_pdmr_notices_bypass_generic_routine_markers(self):
        for title in (
            "Flagging notification - notification of major holdings",
            "Mandatory notification of trade by primary insider",
            "Flaggningsmeddelande",
            "Liputusilmoitus",
        ):
            with self.subTest(title=title):
                self.assertFalse(is_routine(title))

    def test_actual_routine_notices_remain_suppressed(self):
        for title in (
            "Weekly report on share buy-backs",
            "Financial calendar 2027",
            "Interest rate fixing",
        ):
            with self.subTest(title=title):
                self.assertTrue(is_routine(title))


class ScanQueueGate(unittest.TestCase):
    def test_preflight_before_provider_calls(self):
        import scan
        from unittest.mock import patch
        with patch("publish_data.refresh_scan_news", side_effect=ValueError("unsafe queue")), \
                patch.object(scan.sources, "chart", self.fail), patch.object(scan, "load_seen", self.fail):
            with self.assertRaisesRegex(ValueError, "unsafe queue"):
                scan.main()

    def test_no_fetch_outside_hosted_main_scan(self):
        import publish_data as pub
        import os
        from unittest.mock import patch
        env = dict(GITHUB_ACTIONS="true", GITHUB_JOB="scan", GITHUB_REPOSITORY="LordOftheIdiot5/stockwatch",
                   GITHUB_WORKFLOW_REF="LordOftheIdiot5/stockwatch/.github/workflows/scan.yml@refs/heads/main",
                   GITHUB_REF="refs/heads/main")
        with patch.object(pub, "git", self.fail):
            for key in env:
                with self.subTest(key=key), patch.dict(os.environ, {**env, key:"other"}, clear=True):
                    pub.refresh_scan_news()
            with patch.dict(os.environ, env, clear=True), self.assertRaises((ValueError, KeyError)):
                pub.refresh_scan_news()


if __name__ == "__main__":
    unittest.main()
