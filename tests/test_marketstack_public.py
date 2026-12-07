import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
import marketstack_public as mp  # noqa: E402

TRACKED = {"grid:XIST:ASTOR", "grid:XKRX:010120"}


def private(rows):
    return {"schemaVersion": 1, "checkedAt": "2026-12-05T22:40:00+00:00", "rows": rows}


class MarketstackPublicTests(unittest.TestCase):
    def test_projects_tracked_valid_closes_only(self):
        doc = mp.project(private([
            {"listingId": "grid:XIST:ASTOR", "symbol": "ASTOR.IS", "mic": "XIST", "date": "2026-12-04", "close": "112.5", "currency": "TRY"},
            {"listingId": "grid:XKRX:010120", "symbol": "010120.KS", "mic": "XKRX", "date": "bad", "close": "1"},
            {"listingId": "unknown", "symbol": "X", "mic": "X", "date": "2026-12-04", "close": "1"},
            {"listingId": "grid:XKRX:010120", "symbol": "010120.KS", "mic": "XKRX", "date": "2026-12-04", "close": "nan"},
        ]), None, TRACKED)
        self.assertEqual([r["listingId"] for r in doc["rows"]], ["grid:XIST:ASTOR"])
        self.assertEqual(doc["rows"][0]["close"], 112.5)
        self.assertEqual(doc["use"], "display_context_only_not_for_resale")
        self.assertNotIn("previous", doc["rows"][0])

    def test_newer_close_keeps_the_replaced_one_as_previous(self):
        first = mp.project(private([{"listingId": "grid:XIST:ASTOR", "symbol": "ASTOR.IS", "mic": "XIST", "date": "2026-11-06", "close": "100", "currency": "TRY"}]), None, TRACKED)
        second = mp.project(private([{"listingId": "grid:XIST:ASTOR", "symbol": "ASTOR.IS", "mic": "XIST", "date": "2026-12-04", "close": "110", "currency": "TRY"}]), first, TRACKED)
        self.assertEqual(second["rows"][0]["previous"], {"date": "2026-11-06", "close": 100.0})
        same = mp.project(private([{"listingId": "grid:XIST:ASTOR", "symbol": "ASTOR.IS", "mic": "XIST", "date": "2026-12-04", "close": "110", "currency": "TRY"}]), second, TRACKED)
        self.assertEqual(same["rows"][0]["previous"], {"date": "2026-11-06", "close": 100.0})  # unchanged day keeps it
        self.assertEqual(same["coverage"], {"listings": 1, "withPrevious": 1})

    def test_rejects_unexpected_private_shape_and_writes_on_change(self):
        with self.assertRaises(ValueError):
            mp.project({"rows": "x"}, None, TRACKED)
        with tempfile.TemporaryDirectory() as d:
            path = Path(d) / "c.json"
            doc = mp.project(private([]), None, TRACKED)
            self.assertTrue(mp.write_if_changed(doc, path))
            self.assertFalse(mp.write_if_changed(dict(doc, generated="later"), path))


if __name__ == "__main__":
    unittest.main()
