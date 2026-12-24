import json
import sqlite3
import unittest
from pathlib import Path
from schema_guard import QUERY, classify, require_stable, fingerprint

ROOT = Path(__file__).resolve().parents[2]
LEGACY = (ROOT / 'docs/nordl-schema/0004_archive_verification.sql').read_text(encoding='utf-8')
EXPANSION = (ROOT / 'deploy/cloudflare-migration/port-throughput-d1-fixture.sql').read_text(encoding='utf-8')

SOURCE = (ROOT / 'deploy/cloudflare-migration/port-source-schema-migration.review.sql').read_text(encoding='utf-8')
FINGRID = (ROOT / 'docs/nordl-schema/0005_fingrid_archive.sql').read_text(encoding='utf-8')
ARCHIVE = (ROOT / 'docs/nordl-schema/0006_archive_objects.sql').read_text(encoding='utf-8')

class GuardTests(unittest.TestCase):
    def setUp(self):
        self.db = sqlite3.connect(':memory:')
        self.db.row_factory = sqlite3.Row
        self.addCleanup(self.db.close)

    def state(self):
        return classify(self.db.execute(QUERY), ROOT)

    def test_empty(self):
        self.assertEqual(self.state(), 'empty')

    def test_legacy(self):
        self.db.executescript(LEGACY)
        self.assertEqual(self.state(), 'legacy')

    def test_expanded(self):
        self.db.executescript(LEGACY + EXPANSION)
        self.assertEqual(self.state(), 'expanded')

    def test_source_checked_and_fixture_parity(self):
        self.db.executescript(LEGACY + EXPANSION + SOURCE)
        self.assertEqual(self.state(), 'source-checked')
        with sqlite3.connect(':memory:') as other:
            other.row_factory = sqlite3.Row
            other.executescript(LEGACY + EXPANSION)
            for name in ('port-throughput-source-receipt-fixture.sql', 'port-throughput-source-check-fixture.sql'):
                other.executescript((ROOT / 'deploy/cloudflare-migration' / name).read_text(encoding='utf-8'))
            self.assertEqual(fingerprint(other.execute(QUERY)), fingerprint(self.db.execute(QUERY)))

    def test_source_partial_or_tampered(self):
        self.db.executescript(LEGACY + EXPANSION + SOURCE)
        self.db.execute('DROP TABLE nordl_port_check_attempts_v1')
        with self.assertRaises(ValueError): self.state()
        self.db.execute('CREATE TABLE nordl_port_check_attempts_v1(scheduled_at TEXT PRIMARY KEY)')
        with self.assertRaises(ValueError): self.state()

    def test_partial(self):
        self.db.executescript(LEGACY + EXPANSION)
        self.db.execute('DROP INDEX nordl_port_versions_through_v2')
        with self.assertRaises(ValueError): self.state()

    def test_unknown(self):
        self.db.executescript(LEGACY + EXPANSION + 'CREATE TABLE unexpected(x);')
        with self.assertRaises(ValueError): self.state()

    def test_modified_legacy(self):
        self.db.executescript(LEGACY.replace('verified_objects>=0', 'verified_objects>=-1') + EXPANSION)
        with self.assertRaises(ValueError): self.state()

    def test_literal_case(self):
        self.db.executescript(LEGACY + EXPANSION.replace('CC BY 4.0', 'cc by 4.0'))
        with self.assertRaises(ValueError): self.state()

    def test_literal_spacing(self):
        self.db.executescript(LEGACY + EXPANSION.replace('attribution required', 'attribution  required'))
        with self.assertRaises(ValueError): self.state()

    def test_formatting(self):
        self.db.executescript(LEGACY.replace('CREATE TABLE', 'create  table') + EXPANSION.replace('CREATE INDEX', 'create  index'))
        self.assertEqual(self.state(), 'expanded')

    def test_expansion_without_legacy(self):
        self.db.executescript(EXPANSION)
        with self.assertRaises(ValueError): self.state()

    def test_fingrid_indexed(self):
        self.db.executescript(LEGACY + EXPANSION + SOURCE + FINGRID)
        self.assertEqual(self.state(), 'fingrid-indexed')
        self.assertEqual(require_stable('fingrid-indexed', 'fingrid-indexed'), 'fingrid-indexed')
        with self.assertRaises(ValueError): require_stable('source-checked', 'fingrid-indexed')
        with self.assertRaises(ValueError): require_stable('fingrid-indexed', 'source-checked')

    def test_fingrid_without_source_check_is_rejected(self):
        self.db.executescript(LEGACY + EXPANSION + FINGRID)
        with self.assertRaises(ValueError): self.state()

    def test_fingrid_js_schema_parity(self):
        js = (ROOT / 'deploy/cloudflare-migration/port-throughput-storage-schema.mjs').read_text(encoding='utf-8')
        block = js.split('export const FINGRID_SCHEMA=[', 1)[1].split('];', 1)[0]
        statements = json.loads('[' + block + ']')
        with sqlite3.connect(':memory:') as a, sqlite3.connect(':memory:') as b:
            a.row_factory = b.row_factory = sqlite3.Row
            a.executescript(FINGRID)
            b.executescript(';\n'.join(statements) + ';')
            self.assertEqual(fingerprint(a.execute(QUERY)), fingerprint(b.execute(QUERY)))
        self.assertIn('return "fingrid-indexed"', js)

    def test_archive_indexed(self):
        self.db.executescript(LEGACY + EXPANSION + SOURCE + FINGRID + ARCHIVE)
        self.assertEqual(self.state(), 'archive-indexed')
        self.assertEqual(require_stable('archive-indexed', 'archive-indexed'), 'archive-indexed')
        with self.assertRaises(ValueError): require_stable('fingrid-indexed', 'archive-indexed')
        with self.assertRaises(ValueError): require_stable('archive-indexed', 'fingrid-indexed')

    def test_archive_without_fingrid_is_rejected(self):
        self.db.executescript(LEGACY + EXPANSION + SOURCE + ARCHIVE)
        with self.assertRaises(ValueError): self.state()

    def test_archive_modified_is_rejected(self):
        self.db.executescript(LEGACY + EXPANSION + SOURCE + FINGRID + ARCHIVE.replace('268435456', '268435457'))
        with self.assertRaises(ValueError): self.state()

    def test_archive_js_schema_parity(self):
        js = (ROOT / 'deploy/cloudflare-migration/port-throughput-storage-schema.mjs').read_text(encoding='utf-8')
        block = js.split('export const ARCHIVE_SCHEMA=[', 1)[1].split('];', 1)[0]
        statements = json.loads('[' + block + ']')
        with sqlite3.connect(':memory:') as a, sqlite3.connect(':memory:') as b:
            a.row_factory = b.row_factory = sqlite3.Row
            a.executescript(ARCHIVE)
            b.executescript(';\n'.join(statements) + ';')
            self.assertEqual(fingerprint(a.execute(QUERY)), fingerprint(b.execute(QUERY)))
        self.assertIn('return "archive-indexed"', js)

    def test_transitions(self):
        for state in ('legacy', 'expanded', 'source-checked', 'fingrid-indexed', 'archive-indexed'):
            self.assertEqual(require_stable(state, state), state)
        self.assertEqual(require_stable('empty', 'legacy', initial_creation=True), 'legacy')
        for before, after in [('legacy','expanded'), ('expanded','source-checked'), ('source-checked','expanded'), ('expanded','legacy'), ('empty','legacy'), ('empty','empty')]:
            with self.assertRaises(ValueError): require_stable(before, after)
        with self.assertRaises(ValueError): require_stable('empty','expanded',initial_creation=True)

    def test_duplicate(self):
        self.db.executescript(LEGACY)
        rows = list(self.db.execute(QUERY))
        with self.assertRaises(ValueError): fingerprint(rows + [rows[0]])

if __name__ == '__main__': unittest.main()
