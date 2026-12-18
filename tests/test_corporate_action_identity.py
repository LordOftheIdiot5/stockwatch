import sys
import unittest
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
from corporate_action_identity import validate_transition, selection_aliases

class CorporateActionIdentityTests(unittest.TestCase):
    def setUp(self):
        self.row = dict(ticker="CDLR.OL", isin="GB00BN49H029",
                        previousTicker="CADLR.OL", previousIsin="DK0061412772",
                        effectiveDate="2026-11-05", historyPolicy="separate_predecessor_security",
                        corporateActionSource="https://www.euronext.com/en/about/media/euronext-press-releases/cadeler-plc-lists-euronext")
    def test_selection_alias(self):
        self.assertEqual(selection_aliases([self.row], ["CDLR.OL"]), {"CADLR.OL":"CDLR.OL"})
    def test_distinct_security(self):
        with self.assertRaises(ValueError):
            validate_transition(dict(self.row, isin=self.row["previousIsin"]))
    def test_no_history_splice(self):
        with self.assertRaises(ValueError):
            validate_transition(dict(self.row, historyPolicy="merge"))
    def test_no_duplicate_active_listing(self):
        with self.assertRaises(ValueError):
            selection_aliases([self.row], ["CADLR.OL", "CDLR.OL"])
    def test_missing_successor(self):
        with self.assertRaises(ValueError):
            selection_aliases([self.row], [])
    def test_duplicate_predecessor(self):
        with self.assertRaises(ValueError):
            selection_aliases([self.row, self.row], ["CDLR.OL"])
    def test_invalid_date_and_source(self):
        for changes in (dict(effectiveDate="2026-02-30"), dict(corporateActionSource="http://example.test")):
            with self.assertRaises(ValueError):
                validate_transition(dict(self.row, **changes))
