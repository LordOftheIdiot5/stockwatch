"""P01/B miner revenue archive: synthetic candidate, real 0004-0006 schema in sqlite, fake R2."""
import hashlib
import json
import sqlite3
import sys
import unittest
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
sys.path.insert(0, str(ROOT / "deploy/cloudflare-migration"))
import mining_archive as M  # noqa: E402
from schema_guard import classify, QUERY  # noqa: E402

NOW = datetime(2026, 12, 15, 4, 0, tzinfo=timezone.utc)
SCHEMA_FILES = ("docs/nordl-schema/0004_archive_verification.sql",
                "deploy/cloudflare-migration/port-throughput-d1-fixture.sql",
                "deploy/cloudflare-migration/port-source-schema-migration.review.sql",
                "docs/nordl-schema/0005_fingrid_archive.sql",
                "docs/nordl-schema/0006_archive_objects.sql")


def candidate():
    """Two series over two years plus sources/evidence, shaped like the real candidate."""
    files, series, total = {}, {}, 0
    for name in ("fees", "revenue"):
        parts, n = [], 0
        for year in ("2013", "2014"):
            rows = [[year + "-01-0%d" % d, str(d * 1.5)] for d in range(1, 4 + (name == "fees"))]
            raw = json.dumps(rows).encode()
            files["partitions/%s-%s.json" % (name, year)] = raw
            parts.append({"file": "%s-%s.json" % (name, year), "sha256": hashlib.sha256(raw).hexdigest(), "count": len(rows)})
            n += len(rows)
        src = ("date,value\n%s\n" % name).encode()
        files["source-run-7/%s.csv" % name] = src
        series[name] = {"partitions": parts, "count": n, "sourceSha256": hashlib.sha256(src).hexdigest()}
        total += n
    files["source-run-7/report.json"] = b'{"ok":true}'
    files["README.md"] = b"# candidate\n"
    files["artifact-zip-sha256.txt"] = b"abc  x.zip\n"
    files["partitions/manifest.json"] = json.dumps({"sourceRun": 7, "sourceCheckedAt": "2026-12-05T18:34:50+00:00",
                                                    "totalObservations": total, "series": series}).encode()
    return files, {k: M.git_blob(v) for k, v in files.items()}, total


class FakeR2:
    def __init__(self):
        self.objects, self.puts = {}, 0

    def put_create_only(self, key, raw, ctype):
        if key in self.objects:
            if self.objects[key] != raw:
                raise ValueError("different bytes")
            return "already_present"
        self.objects[key], self.puts = raw, self.puts + 1
        return "created"

    def get(self, key):
        return self.objects[key]


class SqliteD1:
    def __init__(self, files=SCHEMA_FILES):
        self.db = sqlite3.connect(":memory:")
        self.db.row_factory = sqlite3.Row
        for f in files:
            self.db.executescript((ROOT / f).read_text(encoding="utf-8"))

    def state(self):
        return classify(self.db.execute(QUERY), ROOT)

    def insert(self, rows):
        marks = ",".join("?" for _ in range(M.NCOLS))
        self.db.executemany("INSERT INTO %s (%s) VALUES (%s) ON CONFLICT(dataset,content_sha) DO NOTHING"
                            % (M.TABLE, M.COLS, marks), rows)

    def select(self):
        return [tuple(r) for r in self.db.execute("SELECT %s FROM %s WHERE dataset=? ORDER BY name" % (M.COLS, M.TABLE), [M.DATASET])]


class MiningArchiveTest(unittest.TestCase):
    def setUp(self):
        self.files, self.blobs, self.total = candidate()
        self.manifest, self.sha = M.build(self.files, self.blobs)
        self.old = (M.EXPECTED_OBSERVATIONS, M.EXPECTED_FILES)
        M.EXPECTED_OBSERVATIONS, M.EXPECTED_FILES = self.total, len(self.files)

    def tearDown(self):
        M.EXPECTED_OBSERVATIONS, M.EXPECTED_FILES = self.old

    def test_operator_insert_and_select_use_bound_parameters(self):
        db = SqliteD1().db
        calls = []
        def request(op, **args):
            self.assertEqual(op, "sql")
            calls.append(args)
            return [dict(row) for row in db.execute(args["sql"], args["params"])]
        d1 = M.D1(request)
        self.assertEqual(d1.state(), "archive-indexed")
        rows = M.d1_rows(self.manifest["objects"], "2026-12-15T04:00:00.000Z")
        d1.insert(rows)
        d1.insert(rows)
        self.assertEqual([list(r) for r in d1.select()], rows)
        self.assertNotIn(M.LICENCE, calls[1]["sql"])

    def test_operator_put_conflict_requires_identical_readback(self):
        calls = []
        def request(op, **args):
            calls.append(op)
            if op == "create":
                return False
            return "YWJj"
        r2 = M.R2(request)
        key = self.manifest["objects"][0]["key"]
        self.assertEqual(r2.put_create_only(key, b"abc", "text/plain"), "already_present")
        with self.assertRaisesRegex(ValueError, "different bytes"):
            r2.put_create_only(key, b"xyz", "text/plain")
        self.assertEqual(calls, ["create", "get", "create", "get"])

    def run_write(self, d1=None, r2=None, approval=None):
        return M.write(approval or self.sha, d1 or SqliteD1(), r2 or FakeR2(), self.files, self.blobs, now=NOW, expected_sha=self.sha)

    def test_pinned_manifest_constant_shape(self):
        self.assertRegex(M.MANIFEST_SHA, r"^[0-9a-f]{64}$")
        self.assertRegex(M.SOURCE_COMMIT, r"^[0-9a-f]{40}$")

    def test_build_is_deterministic_and_keyed(self):
        self.assertEqual(M.build(self.files, self.blobs)[1], self.sha)
        kinds = {e["name"]: e["kind"] for e in self.manifest["objects"]}
        self.assertEqual(kinds["partitions/manifest.json"], "manifest")
        self.assertEqual(kinds["partitions/fees-2013.json"], "partition")
        self.assertEqual(kinds["source-run-7/fees.csv"], "source")
        self.assertEqual(kinds["source-run-7/report.json"], "evidence")
        self.assertEqual(kinds["README.md"], "evidence")
        for e in self.manifest["objects"]:
            self.assertEqual(e["key"], "archive/%s/v1/%s/%s/%s.%s" % (M.DATASET, e["kind"], e["period"], e["sha"], e["name"].rsplit(".", 1)[1]))

    def test_write_archives_and_verifies(self):
        d1, r2 = SqliteD1(), FakeR2()
        self.assertEqual(d1.state(), "archive-indexed")
        out = self.run_write(d1, r2)
        self.assertEqual(out["status"], "archived_verified")
        self.assertEqual(out["created"], len(self.files))
        self.assertEqual(out["d1RowsVerified"], len(self.files))
        self.assertEqual(out["observationsVerifiedFromR2"], self.total)
        self.assertFalse(out["publicPublication"])
        self.assertEqual(M.recovery_check(d1, r2)["status"], "recovery_verified")

    def test_rerun_is_idempotent(self):
        d1, r2 = SqliteD1(), FakeR2()
        self.run_write(d1, r2)
        out = M.write(self.sha, d1, r2, self.files, self.blobs, now=datetime(2026, 12, 16, tzinfo=timezone.utc), expected_sha=self.sha)
        self.assertEqual((out["created"], out["alreadyPresent"]), (0, len(self.files)))
        self.assertEqual(r2.puts, len(self.files))

    def test_gate(self):
        for bad in ("", "0" * 64, self.sha.upper()):
            with self.assertRaises(ValueError):
                self.run_write(approval=bad or "x")
        with self.assertRaises(ValueError):
            M.write(self.sha, SqliteD1(), FakeR2(), self.files, self.blobs, now=NOW)  # pinned constant differs

    def test_schema_must_be_archive_indexed(self):
        d1, r2 = SqliteD1(SCHEMA_FILES[:4]), FakeR2()
        self.assertEqual(d1.state(), "fingrid-indexed")
        with self.assertRaises(ValueError):
            self.run_write(d1, r2)
        self.assertEqual(r2.objects, {})

    def test_tampered_bytes_are_rejected(self):
        files = dict(self.files)
        files["partitions/fees-2013.json"] = files["partitions/fees-2013.json"].replace(b"1.5", b"1.6")
        with self.assertRaises(ValueError):
            M.build(files, self.blobs)
        blobs = dict(self.blobs, **{"partitions/fees-2013.json": M.git_blob(files["partitions/fees-2013.json"])})
        with self.assertRaises(ValueError):
            M.build(files, blobs)  # blob matches, but the manifest SHA-256 no longer does

    def test_existing_different_object_stops(self):
        r2 = FakeR2()
        first = self.manifest["objects"][0]
        r2.objects[first["key"]] = b"other"
        with self.assertRaises(ValueError):
            self.run_write(r2=r2)

    def test_r2_readback_mismatch_stops_before_d1(self):
        class Lossy(FakeR2):
            def get(self, key):
                return super().get(key)[:-1]
        d1 = SqliteD1()
        with self.assertRaises(ValueError):
            self.run_write(d1, Lossy())
        self.assertEqual(d1.select(), [])

    def test_recovery_detects_corruption(self):
        d1, r2 = SqliteD1(), FakeR2()
        self.run_write(d1, r2)
        key = self.manifest["objects"][-1]["key"]
        r2.objects[key] = r2.objects[key] + b" "
        with self.assertRaises(ValueError):
            M.recovery_check(d1, r2)

    def test_index_rejects_bad_rows(self):
        d1 = SqliteD1()
        row = M.d1_rows(self.manifest["objects"][:1], "2026-12-15T04:00:00.000Z")[0]
        for i, bad in ((0, "Bad_Name"), (2, "other"), (5, "archive/elsewhere/" + row[1] + ".json"), (16, "2026-12-15")):
            broken = list(row)
            broken[i] = bad
            with self.assertRaises(sqlite3.IntegrityError):
                d1.insert([broken])


if __name__ == "__main__":
    unittest.main()
