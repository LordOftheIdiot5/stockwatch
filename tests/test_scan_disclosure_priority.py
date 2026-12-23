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


if __name__ == "__main__":
    unittest.main()
