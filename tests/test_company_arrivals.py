import copy
from datetime import datetime, timezone
import json
from pathlib import Path
import sys
import unittest

root = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(root / "scripts"))
from company_arrivals import read_receipts, record, published


class ArrivalTests(unittest.TestCase):
    def test_retained_dates_and_existing_links(self):
        reg = json.loads((root / "data/onboarding-registry.json").read_text())
        directory = json.loads((root / "data/company-directory-v1.json").read_text())
        receipts = read_receipts()
        dates = published(receipts, reg, directory)
        linked = {x["registry"] for x in reg["links"]}
        expected = {x["id"] for x in reg["added"] if x["status"] == "enabled"} - linked
        self.assertEqual(expected, {m for c in directory["companies"] if c["id"] in dates for m in c["members"]})
        self.assertEqual(record(receipts, reg, reg), receipts)

    def test_pause_resume_replay_and_unknown_history(self):
        for kind in ("listed", "unlisted"):
            with self.subTest(kind=kind):
                current = {"links": [], "added": [dict(id="fixture", kind=kind, status="enabled", admittedGeneration=2)]}
                directory = {"companies": [dict(id="id", members=["fixture"]),dict(id="legacy", members=[])]}
                at = datetime(2026, 12, 1, tzinfo=timezone.utc)
                dates = record({}, {"added": []}, current, at)
                expected = {"id": "2026-12-01T00:00:00Z"}
                self.assertEqual(published(dates, current, directory), expected)
                self.assertEqual(record({}, current, current), {})
                paused = copy.deepcopy(current)
                paused["added"][0]["status"] = "paused"
                self.assertFalse(published(dates, paused, directory))
                self.assertEqual(record(dates, paused, current), dates)
                current["links"] = [{"registry": "fixture"}]
                self.assertFalse(published(dates, current, directory))
                self.assertFalse(record({}, {"added":[]}, current))


if __name__ == "__main__":
    unittest.main()
