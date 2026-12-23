import hashlib
import json
import unittest
from unittest.mock import patch
from datetime import datetime, timezone
from io import BytesIO

import fingrid_archive as a

LIC = a.LICENSE


def row(n, month="2026-11", ds=192, retrieved="2026-12-01T00:00:00+00:00"):
    t = f"{month}-{(n % 28) + 1:02d}T{n % 24:02d}:00:00+00:00"
    return {"id": str(ds), "datasetId": ds, "name": "x", "unit": "MW", "time": t, "endTime": t, "value": n,
            "revision": hashlib.sha256(f"{month}{ds}{n}".encode()).hexdigest(), "firstRetrievedAt": retrieved}


def doc(rows, month):
    return {"schema_version": 1, "provider": "fingrid", "attribution": "Fingrid", "license": LIC, "month": month, "rows": rows}


def pins_and_reader(nov, dec):
    files = {"2026-11": json.dumps(doc(nov, "2026-11")).encode(), "2026-12": json.dumps(doc(dec, "2026-12")).encode()}
    pins = tuple({"month": m, "kind": k, "commit": "1" * 40, "blob": a.git_blob(files[m])}
                 for m, k in (("2026-11", "month"), ("2026-12", "delta")))

    def opener(url, timeout):
        month = url.rsplit("/", 1)[1][:7]
        resp = BytesIO(files[month])
        resp.__enter__ = lambda *x: resp
        resp.__exit__ = lambda *x: None
        return _Ctx(files[month])
    return pins, lambda pin: a.read_pin(pin, opener)


class _Ctx:
    def __init__(self, raw): self.raw = raw
    def __enter__(self): return self
    def __exit__(self, *x): return False
    def read(self, n): return self.raw[:n]


class FakeD1:
    def __init__(self, state="fingrid-indexed"):
        self.s, self.rows, self.inserts = state, {}, 0
    def state(self): return self.s
    def insert(self, rows):
        self.inserts += 1
        for r in rows: self.rows.setdefault(r[0], tuple(r))
    def select(self, shas): return [self.rows[s] for s in shas if s in self.rows]


class FingridArchiveTests(unittest.TestCase):
    def setUp(self):
        self.nov = [row(i) for i in range(40)]
        self.dec = [row(i, "2026-12") for i in range(25)]
        self.pins, self.read = pins_and_reader(self.nov, self.dec)

    def plan(self):
        return a.plan(self.read, self.pins)

    def env(self, sha):
        return {"GITHUB_EVENT_NAME": "workflow_dispatch", "GITHUB_REF": "refs/heads/main", "GITHUB_RUN_ATTEMPT": "1",
                "C08_MODE": "fingrid-c08", "C08_APPROVAL": sha}

    def test_plan_is_deterministic_and_content_addressed(self):
        m1, s1, p1, _ = self.plan()
        self.assertEqual(s1, self.plan()[1])
        e1, raw1 = a.build_object("delta", "2026-12", self.dec, self.pins[1])
        e2, raw2 = a.build_object("delta", "2026-12", list(reversed(self.dec)), self.pins[1])
        self.assertEqual((e1, raw1), (e2, raw2))
        for e in m1["objects"]:
            self.assertEqual(hashlib.sha256(p1[e["sha"]]).hexdigest(), e["sha"])
            self.assertTrue(e["key"].startswith(a.PREFIX + e["kind"] + "s/" + e["month"] + "/"))
            self.assertEqual(e["totalRevisions"], e["revisions"])
        self.assertEqual([e["revisions"] for e in m1["objects"]], [40, 25])

    def test_blob_mismatch_rejected(self):
        bad = tuple(dict(p, blob="0" * 40) for p in self.pins)
        with self.assertRaises(ValueError): a.plan(self.read, bad)

    def test_row_outside_month_and_duplicates_rejected(self):
        for rows in ([row(1, "2026-12")], [row(1), row(1)]):
            with self.assertRaises(ValueError): a.validated_rows(doc(rows, "2026-11"), "2026-11")

    def test_delta_is_append_only(self):
        new = self.dec + [row(99, "2026-12")]
        self.assertEqual([r["value"] for r in a.delta_rows(self.dec, new)], [99])
        changed = [dict(self.dec[0], value=-1)] + self.dec[1:]
        with self.assertRaises(ValueError): a.delta_rows(self.dec, changed)
        with self.assertRaises(ValueError): a.delta_rows(self.dec, self.dec[1:])

    def test_month_object_cannot_have_previous(self):
        with self.assertRaises(ValueError): a.build_object("month", "2026-11", self.nov, self.pins[0], prev_sha="a" * 64)

    def test_gate_blocks_before_any_storage_or_d1(self):
        _, sha, _, _ = self.plan()
        calls = []
        for env in ({}, dict(self.env(sha), GITHUB_RUN_ATTEMPT="2"), dict(self.env(sha), GITHUB_REF="refs/heads/x"),
                    self.env("f" * 64)):
            with self.assertRaises(ValueError):
                a.write(env, FakeD1(), lambda: calls.append("client"), lambda *x: calls.append("put"), self.read, pins=self.pins)
        self.assertEqual(calls, [])

    def test_wrong_schema_state_blocks_before_storage(self):
        _, sha, _, _ = self.plan()
        calls = []
        original = a.MANIFEST_SHA
        a.MANIFEST_SHA = sha
        try:
            with self.assertRaises(ValueError):
                a.write(self.env(sha), FakeD1("source-checked"), lambda: calls.append("client"),
                        lambda *x: calls.append("put"), self.read, pins=self.pins)
        finally:
            a.MANIFEST_SHA = original
        self.assertEqual(calls, [])

    def test_write_happy_path_and_rerun(self):
        _, sha, payloads, _ = self.plan()
        original, a.MANIFEST_SHA = a.MANIFEST_SHA, sha
        try:
            store, d1 = {}, FakeD1()

            def put(client, raw, key, meta, ctype):
                if key in store:
                    if store[key] != raw: raise ValueError("conflict")
                    return "already_present"
                store[key] = raw
                return "created"
            now = datetime(2026, 12, 14, 4, 0, tzinfo=timezone.utc)
            r1 = a.write(self.env(sha), d1, lambda: object(), put, self.read, now, self.pins)
            self.assertEqual([o["storage"] for o in r1["objects"]], ["created", "created"])
            self.assertEqual(r1["baselineVerifiedInR2"], {"2026-11": 40, "2026-12": 25})
            self.assertEqual(r1["d1RowsVerified"], 2)
            r2 = a.write(self.env(sha), d1, lambda: object(), put, self.read, now.replace(hour=5), pins=self.pins)
            self.assertEqual([o["storage"] for o in r2["objects"]], ["already_present"] * 2)
            self.assertEqual(len(d1.rows), 2)
            self.assertTrue(all(len(r[12]) == 24 for r in d1.rows.values()))
        finally:
            a.MANIFEST_SHA = original

    def test_unknown_storage_outcome_stops(self):
        _, sha, _, _ = self.plan()
        original, a.MANIFEST_SHA = a.MANIFEST_SHA, sha
        try:
            d1 = FakeD1()
            with self.assertRaises(ValueError):
                a.write(self.env(sha), d1, lambda: object(), lambda *x: "maybe", self.read, pins=self.pins)
            self.assertEqual(d1.inserts, 0)
        finally:
            a.MANIFEST_SHA = original

    def test_d1_rows_satisfy_schema(self):
        import sqlite3
        from pathlib import Path
        m, _, _, _ = self.plan()
        db = sqlite3.connect(":memory:")
        db.executescript((Path(__file__).resolve().parents[1] / "docs/nordl-schema/0005_fingrid_archive.sql").read_text(encoding="utf-8"))
        rows = a.d1_rows(m["objects"], "2026-12-14T04:00:00.000Z")
        db.executemany(f"INSERT INTO {a.TABLE} ({a.COLS}) VALUES ({','.join('?' * 13)})", rows)
        self.assertEqual(db.execute(f"SELECT count(*) FROM {a.TABLE}").fetchone()[0], 2)

    def test_pinned_manifest_constant_is_hex(self):
        self.assertRegex(a.MANIFEST_SHA, r"^[0-9a-f]{64}$")


class ChainD1:
    """In-memory stand-in for the D1 index, enforcing the 0005 schema with real SQLite."""

    def __init__(self, state="fingrid-indexed"):
        import sqlite3
        from pathlib import Path
        self.s = state
        self.db = sqlite3.connect(":memory:")
        self.db.row_factory = sqlite3.Row
        self.db.executescript((Path(__file__).resolve().parents[1] / "docs/nordl-schema/0005_fingrid_archive.sql").read_text(encoding="utf-8"))
        self.inserts = 0
        self.on_month_rows = None

    def state(self): return self.s

    def insert(self, rows):
        self.inserts += 1
        self.db.executemany(f"INSERT INTO {a.TABLE} ({a.COLS}) VALUES ({','.join('?' * 13)}) ON CONFLICT(content_sha) DO NOTHING", rows)

    def select(self, shas):
        return [tuple(r) for r in self.db.execute(f"SELECT {a.COLS} FROM {a.TABLE} WHERE content_sha IN ({','.join('?' * len(shas))})", shas)]

    def month_rows(self, month):
        if self.on_month_rows: self.on_month_rows(self, month)
        return [dict(r) for r in self.db.execute(f"SELECT {a.COLS} FROM {a.TABLE} WHERE month=? ORDER BY total_revisions", [month])]


class DeltaTests(unittest.TestCase):
    NOW = datetime(2026, 12, 14, 23, 45, tzinfo=timezone.utc)
    HEAD = "2" * 40

    def setUp(self):
        self.store, self.d1 = {}, ChainD1()
        self.nov = [row(i) for i in range(30)]
        self.dec = [row(i, "2026-12") for i in range(20)]
        # baseline exactly as C08c stored it: Nov month object + Dec first delta
        for kind, month, rows in (("month", "2026-11", self.nov), ("delta", "2026-12", self.dec)):
            raw = json.dumps(doc(rows, month)).encode()
            entry, obj = a.build_object(kind, month, rows, {"commit": "1" * 40, "blob": a.git_blob(raw)})
            self.store[entry["key"]] = obj
            self.d1.insert(a.d1_rows([entry], "2026-12-14T03:10:49.000Z"))
        self.files = {m: json.dumps(doc(r, m)).encode() for m, r in (("2026-11", self.nov), ("2026-12", self.dec))}
        self.calls = []

    def env(self, **extra):
        return dict({"GITHUB_REF": "refs/heads/main", "GITHUB_EVENT_NAME": "schedule", "FINGRID_ARCHIVE_DELTAS": "on",
                     "C08_MODE": "fingrid-delta"}, **extra)

    def test_only_enabled_main_deltas_use_incremental_resolver(self):
        for overrides in ({}, {"GITHUB_REF": "refs/heads/other"}, {"C08_MODE": "other"},
                          {"FINGRID_ARCHIVE_DELTAS": "off"}, {"GITHUB_EVENT_NAME": "pull_request"}):
            env = self.env(**overrides)
            with self.subTest(overrides=overrides), patch("d1_archive_canary_cf01.resolve", return_value=("a","b","c","d")) as resolve:
                a.D1Index(env)
                resolve.assert_called_once_with(env, incremental=not overrides)

    def read(self, commit, month):
        raw = self.files.get(month)
        return None if raw is None else (json.loads(raw), a.git_blob(raw))

    def put(self, client, raw, key, meta, ctype):
        self.calls.append(key)
        if key in self.store:
            if self.store[key] != raw: raise ValueError("conflict")
            return "already_present"
        self.store[key] = raw
        return "created"

    def fetcher(self, client):
        return lambda key, n: self.store[key][: n + 1]

    def run_(self, env=None, now=None):
        return a.run_deltas(self.env() if env is None else env, self.d1, lambda: object(), self.put, self.fetcher,
                            head=lambda: self.HEAD, read=self.read, now=now or self.NOW)

    def test_gate_requires_switch_main_and_mode(self):
        for env in (self.env(FINGRID_ARCHIVE_DELTAS="off"), self.env(GITHUB_REF="refs/heads/x"),
                    self.env(C08_MODE="ordinary"), self.env(GITHUB_EVENT_NAME="push"), {}):
            with self.assertRaises(ValueError): self.run_(env)
        self.assertEqual((self.calls, self.d1.inserts), ([], 2))

    def test_wrong_schema_blocks(self):
        self.d1.s = "source-checked"
        with self.assertRaises(ValueError): self.run_()
        self.assertEqual(self.calls, [])

    def test_unchanged_months_write_nothing(self):
        r = self.run_()
        self.assertEqual(r["months"], {"2026-11": {"status": "unchanged"}, "2026-12": {"status": "unchanged"}})
        self.assertEqual(self.calls, [])

    def test_new_revisions_append_chained_delta_and_rerun_is_unchanged(self):
        self.files["2026-12"] = json.dumps(doc(self.dec + [row(i, "2026-12", 193) for i in range(5)], "2026-12")).encode()
        r = self.run_()
        m = r["months"]["2026-12"]
        self.assertEqual((m["status"], m["revisions"], m["totalRevisions"], m["verifiedInR2"]), ("appended", 5, 25, 25))
        chain = self.d1.month_rows("2026-12")
        self.assertEqual([c["prev_sha"] for c in chain], [None, chain[0]["content_sha"]])
        self.assertEqual(chain[1]["source_commit"], self.HEAD)
        self.assertEqual(r["months"]["2026-11"], {"status": "unchanged"})
        self.calls.clear()
        self.assertEqual(self.run_()["months"]["2026-12"], {"status": "unchanged"})
        self.assertEqual(self.calls, [])

    def test_changed_or_removed_archived_revision_stops_before_write(self):
        for rows in ([dict(self.dec[0], value=-5)] + self.dec[1:], self.dec[1:] + [row(99, "2026-12")]):
            self.files["2026-12"] = json.dumps(doc(rows, "2026-12")).encode()
            with self.assertRaises(ValueError): self.run_()
        self.assertEqual(self.calls, [])

    def test_blob_change_without_new_revisions_writes_nothing(self):
        self.files["2026-12"] = json.dumps(doc(list(reversed(self.dec)), "2026-12")).encode()
        self.assertEqual(self.run_()["months"]["2026-12"], {"status": "no-new-revisions"})
        self.assertEqual(self.calls, [])

    def test_new_month_starts_its_own_chain_and_absent_month_is_skipped(self):
        jan = datetime(2027, 1, 1, 23, 45, tzinfo=timezone.utc)
        self.assertEqual(a.scope_months(jan), ["2026-12", "2027-01"])
        self.assertEqual(self.run_(now=jan)["months"]["2027-01"], {"status": "absent"})
        self.files["2027-01"] = json.dumps(doc([row(i, "2027-01") for i in range(3)], "2027-01")).encode()
        m = self.run_(now=jan)["months"]["2027-01"]
        self.assertEqual((m["status"], m["totalRevisions"]), ("appended", 3))
        self.assertIsNone(self.d1.month_rows("2027-01")[0]["prev_sha"])

    def test_tampered_archive_object_stops(self):
        key = self.d1.month_rows("2026-12")[0]["object_key"]
        self.store[key] = self.store[key].replace(b'"value":1', b'"value":7', 1)
        self.files["2026-12"] = json.dumps(doc(self.dec + [row(77, "2026-12", 181)], "2026-12")).encode()
        with self.assertRaises(ValueError): self.run_()
        self.assertEqual(self.calls, [])

    def test_broken_chain_in_index_stops(self):
        self.d1.db.execute(f"UPDATE {a.TABLE} SET total_revisions=total_revisions+1 WHERE month='2026-12'")
        self.files["2026-12"] = json.dumps(doc(self.dec + [row(77, "2026-12", 181)], "2026-12")).encode()
        with self.assertRaises(ValueError): self.run_()

    def test_chain_moving_during_run_stops_before_index_insert(self):
        self.files["2026-12"] = json.dumps(doc(self.dec + [row(77, "2026-12", 181)], "2026-12")).encode()
        seen = []

        def intruder(db, month):
            seen.append(month)
            if month == "2026-12" and seen.count("2026-12") == 2:
                db.db.execute(f"DELETE FROM {a.TABLE} WHERE month='2026-12'")
        self.d1.on_month_rows = intruder
        with self.assertRaises(ValueError): self.run_()
        self.assertEqual(self.d1.inserts, 2)


if __name__ == "__main__":
    unittest.main()
