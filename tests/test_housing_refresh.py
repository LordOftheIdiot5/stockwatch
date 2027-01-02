import json
import sys
import tempfile
import unittest
from datetime import date, datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
import housing_refresh as hr  # noqa: E402

NOW = datetime(2026, 12, 24, tzinfo=timezone.utc)


def doc(*series, at="2026-12-05T10:00:00+00:00"):
    return {"retrievedAt": at, "series": [{"geo": g, "observations": [list(o) for o in rows]} for g, rows in series]}


class HousingRefresh(unittest.TestCase):
    def test_new_and_corrected_figures_are_taken_and_counted(self):
        before = doc(("NL", [("2026-Q2", 156.5, "")]))
        after = hr.finish(doc(("NL", [("2026-Q2", 169.0, ""), ("2026-Q3", 150.0, "p")])), before, NOW)
        self.assertEqual(after["renewal"], {"previous": before["retrievedAt"], "added": 1, "removed": 0, "corrected": 1})
        self.assertEqual((after["observationCount"], after["retrievedAt"]), (2, "2026-12-24T00:00:00+00:00"))

    def test_an_answer_with_holes_is_refused(self):
        rows = [(str(y), 1.0, "") for y in range(2010, 2026)]
        for bad in (doc(("NO", rows)), doc(("NO", rows), ("SE", rows[:4]))):
            with self.assertRaises(ValueError):
                hr.finish(bad, doc(("NO", rows), ("SE", rows)), NOW)

    def test_a_failed_source_keeps_the_file_and_is_reported(self):
        with tempfile.TemporaryDirectory() as tmp:
            for name in hr.FILES.values():
                (Path(tmp) / f"{name}.json").write_bytes((ROOT / "data" / f"{name}.json").read_bytes())
            def down(url, query=None):
                raise OSError("down")
            self.assertEqual(len(hr.renew(NOW, Path(tmp), down)), 7)
            for name in hr.FILES.values():
                self.assertEqual((Path(tmp) / f"{name}.json").read_bytes(), (ROOT / "data" / f"{name}.json").read_bytes())

    def test_old_figures_and_a_missed_renewal_are_problems(self):
        fresh = doc(("NO", [("2026-10", 1.0, "")]), at="2026-12-05T10:00:00+00:00")
        self.assertEqual(hr.problems("rents", fresh, date(2026, 12, 24)), [])
        self.assertEqual(hr.problems("rents", fresh, date(2027, 2, 10)), ["rents: newest figure is 2026-10", "rents: last renewed 2026-12-05"])

    def test_period_starts(self):
        self.assertEqual([hr.start(p) for p in ("2025", "2026-10", "2026M03", "2026-Q3")],
                         [date(2025, 1, 1), date(2026, 10, 1), date(2026, 3, 1), date(2026, 7, 1)])

    def test_committed_files_are_whole(self):
        for name, file in hr.FILES.items():
            d = hr.read(name, ROOT / "data")
            self.assertEqual(len(hr.cells(d)), d["observationCount"], file)
            self.assertEqual(d["normalizedSha256"], hr.digest(hr.encode(d["series"])), file)


if __name__ == "__main__":
    unittest.main()
