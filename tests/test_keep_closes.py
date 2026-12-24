import json
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
import keep_closes as kc  # noqa: E402


def row(day="2026-12-22", close=10.0, listing="A.ST", **kw):
    return {"listingId": listing, "mic": "XSTO", "currency": "SEK", "date": day, "open": 9.0, "high": 11.0, "low": 8.0, "close": close, **kw}


def snap(*rows, retained=()):
    return {"source": "Cboe Europe", "sourceUrl": "https://example.test", "notice": "Named source.", "rows": list(rows), "retained": list(retained)}


class KeepCloses(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.dir = Path(tmp.name)

    def month(self, name="2026-12"):
        return json.loads((self.dir / f"{name}.json").read_text(encoding="utf-8"))

    def test_the_next_session_does_not_remove_the_one_before(self):
        kc.keep(snap(row()), self.dir)
        kc.keep(snap(row("2026-12-23", 12.0)), self.dir)
        self.assertEqual(self.month()["days"], {"2026-12-22": [["A.ST", 9.0, 11.0, 8.0, 10.0]], "2026-12-23": [["A.ST", 9.0, 11.0, 8.0, 12.0]]})
        self.assertEqual(self.month()["listings"], {"A.ST": ["XSTO", "SEK"]})

    def test_the_same_file_twice_changes_nothing(self):
        kc.keep(snap(row()), self.dir)
        before = (self.dir / "2026-12.json").read_bytes()
        self.assertEqual(kc.keep(snap(retained=[row()]), self.dir)["added"], 0)
        self.assertEqual((self.dir / "2026-12.json").read_bytes(), before)

    def test_a_later_value_is_noted_and_the_first_one_stays(self):
        kc.keep(snap(row()), self.dir)
        for _ in range(2):
            kc.keep(snap(row(close=10.5)), self.dir)
        self.assertEqual(self.month()["days"]["2026-12-22"][0][-1], 10.0)
        self.assertEqual(self.month()["changed"], [["2026-12-22", "A.ST", 9.0, 11.0, 8.0, 10.5]])

    def test_each_close_goes_to_the_month_of_its_own_date(self):
        kc.keep(snap(row("2027-01-04"), retained=[row("2026-12-30", listing="B.ST")]), self.dir)
        self.assertEqual([list(self.month(m)["days"]) for m in ("2026-12", "2027-01")], [["2026-12-30"], ["2027-01-04"]])

    def test_invalid_rows_and_a_changed_currency_are_refused(self):
        kc.keep(snap(row()), self.dir)
        bad = [row(close=0), row(close="10"), row(day="23 Dec"), row(day=None), row(close=float("nan")), row("2026-12-23", currency="EUR")]
        self.assertEqual(kc.keep(snap(*bad), self.dir), {"added": 0, "changed": 0, "refused": len(bad)})

    def test_a_damaged_month_is_never_overwritten(self):
        folder = self.dir / "cboe-eod"
        folder.mkdir()
        (folder / "2026-12.json").write_text("{", encoding="utf-8")
        source = self.dir / "cboe-eod-closes-v1.json"
        source.write_text(json.dumps(snap(row())), encoding="utf-8")
        self.assertEqual(kc.run([source], self.dir)[1], ["cboe-eod: JSONDecodeError"])
        self.assertEqual((folder / "2026-12.json").read_text(encoding="utf-8"), "{")

    def test_kept_files_are_complete_and_hold_no_yahoo_data(self):
        files = sorted((ROOT / "data" / "close-history").rglob("*.json"))
        self.assertTrue(files)
        for path in files:
            doc = json.loads(path.read_text(encoding="utf-8"))
            self.assertIn(path.parent.name, kc.SOURCES)
            self.assertNotIn("yahoo", json.dumps([doc["source"], doc["sourceUrl"], doc["notice"]]).lower())
            for day, rows in doc["days"].items():
                self.assertEqual(day[:7], path.stem)
                names = [r[0] for r in rows]
                self.assertEqual(names, sorted(set(names)))
                self.assertTrue(set(names) <= set(doc["listings"]))
            self.assertEqual(kc.dump(doc), path.read_text(encoding="utf-8"))

    def test_the_daily_job_keeps_the_closes(self):
        text = (ROOT / ".github/workflows/cboe-daily-recovery.yml").read_text(encoding="utf-8")
        self.assertIn("python scripts/keep_closes.py", text)
        self.assertIn("git add data/cboe-eod-closes-v1.json data/close-history", text)


if __name__ == "__main__":
    unittest.main()
