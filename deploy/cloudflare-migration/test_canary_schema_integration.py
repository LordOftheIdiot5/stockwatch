import sqlite3
import sys
import types
import unittest
from pathlib import Path
from unittest.mock import patch
from prepare_canary_schema import prepare

ROOT = Path(__file__).resolve().parents[2]
SOURCE = (ROOT / 'scripts/d1_archive_canary_cf01.py').read_bytes()
LEGACY = (ROOT / 'docs/nordl-schema/0004_archive_verification.sql').read_text(encoding='utf-8')
EXPANSION = (ROOT / 'deploy/cloudflare-migration/port-throughput-d1-fixture.sql').read_text(encoding='utf-8')
SOURCE_CHECK = (ROOT / 'deploy/cloudflare-migration/port-source-schema-migration.review.sql').read_text(encoding='utf-8')
ENV = {'GITHUB_REF':'refs/heads/main','GITHUB_EVENT_NAME':'push','CLOUDFLARE_ACCOUNT_ID':'a'*32,'CLOUDFLARE_D1_READ_TOKEN':'read','CLOUDFLARE_D1_WRITE_TOKEN':'write'}
IDENT = '00000000-0000-0000-0000-000000000001'
TARGET = 'nordl-private-research-index'
PLAN = {'run':['a'*64,'123','1','b'*40,'2026-12-08T15:00:00+00:00','fixture.json',1,10,1,0], 'rows':[['a'*64,'worldbank-port-traffic','','created',10,None,225,15,'2024-12-31',None]]}


def blocked(*a, **k):
    raise AssertionError('unexpected network or storage contact')


def module(name, **fields):
    m = types.ModuleType(name)
    m.__dict__.update(fields)
    return m


def candidate():
    stubs = {
        'archive_index_rehearsal_cf01':module('archive_index_rehearsal_cf01',ROOT=ROOT,read_current=blocked),
        'd1_placement_preflight_cf01':module('d1_placement_preflight_cf01',PROPOSED=TARGET,NoRedirect=blocked,fetch=blocked,classify=lambda _: {'status':'inventory_verified','proposedTarget':'present'}),
        'lseg_current_n75':module('lseg_current_n75',storage_client=blocked),
    }
    m = types.ModuleType('candidate_canary')
    with patch.dict(sys.modules, stubs):
        exec(compile(SOURCE,'candidate_canary.py','exec'),m.__dict__)
    return m


def inventory(account, token):
    assert token == 'read'
    return {'result':[{'name':TARGET,'uuid':IDENT}]}


class Fake:
    def __init__(self, schema='', transition=False):
        self.db = sqlite3.connect(':memory:')
        self.db.row_factory = sqlite3.Row
        self.db.execute('PRAGMA foreign_keys=ON')
        self.db.executescript(schema)
        self.writes = 0
        self.schema_reads = 0
        self.transition = transition

    def __call__(self, account, ident, token, body=None):
        assert ident == IDENT
        if body is None:
            assert token == 'write'
            return {'uuid':IDENT,'name':TARGET}
        out = []
        with self.db:
            for q in body['batch']:
                sql = q['sql']
                if sql.startswith('SELECT'):
                    assert token == 'read'
                    if 'sqlite_master' in sql:
                        self.schema_reads += 1
                        if self.transition and self.schema_reads == 2:
                            self.db.executescript(EXPANSION)
                else:
                    assert token == 'write'
                    self.writes += 1
                out.append({'success':True,'results':[dict(r) for r in self.db.execute(sql,q.get('params',[])).fetchall()]})
        return out


class Integration(unittest.TestCase):
    def setUp(self):
        self.m = candidate()

    def run_on(self, fake, **kw):
        return self.m.migrate_and_index(ENV,PLAN,inventory,fake,**kw)

    def fake(self, schema='', **kw):
        f = Fake(schema, **kw)
        self.addCleanup(f.db.close)
        return f

    def test_applied_guard_and_generator_rejects_reapplication(self):
        self.assertEqual(self.m.classify_schema.__module__, 'schema_guard')
        with self.assertRaisesRegex(ValueError,'source changed'): prepare(SOURCE)

    def test_legacy_and_expanded_index_and_replay(self):
        for schema in (LEGACY, LEGACY+EXPANSION, LEGACY+EXPANSION+SOURCE_CHECK):
            with self.subTest(expanded=schema.endswith(EXPANSION)):
                f = self.fake(schema)
                before = list(map(tuple,f.db.execute(self.m.SCHEMA_QUERY)))
                result = self.run_on(f)
                self.assertEqual(f.writes,2)
                self.assertFalse(result['schemaCreated'])
                self.assertTrue(result['receiptReadbackVerified'])
                self.assertEqual(list(map(tuple,f.db.execute(self.m.SCHEMA_QUERY))),before)
                self.assertFalse(self.run_on(f)['productionD1Written'])
                self.assertEqual(f.writes,2)

    def test_incremental_source_checked_index_and_replay(self):
        f = self.fake(LEGACY+EXPANSION+SOURCE_CHECK)
        env = {**ENV,'GITHUB_EVENT_NAME':'schedule','GITHUB_RUN_ID':'123','GITHUB_RUN_ATTEMPT':'1','ARCHIVE_REVISION':'b'*40}
        self.assertTrue(self.m.migrate_and_index(env,PLAN,inventory,f,incremental=True)['productionD1Written'])
        self.assertFalse(self.m.migrate_and_index(env,PLAN,inventory,f,incremental=True)['productionD1Written'])
        self.assertEqual(f.writes,2)

    def test_empty_creates_legacy_only(self):
        f = self.fake()
        self.assertTrue(self.run_on(f)['schemaCreated'])
        self.assertEqual(f.writes,6)
        self.assertEqual(len(f.db.execute(self.m.SCHEMA_QUERY).fetchall()),4)

    def test_unknown_partial_and_tampered_rejected(self):
        for schema in (LEGACY+'CREATE TABLE extra(x);',LEGACY+EXPANSION.split('CREATE INDEX')[0],LEGACY+EXPANSION.replace('CC BY 4.0','cc by 4.0')):
            f = self.fake(schema)
            with self.assertRaises(ValueError): self.run_on(f)
            self.assertEqual(f.writes,0)

    def test_schema_change_between_reads_rejected(self):
        f = self.fake(LEGACY,transition=True)
        with self.assertRaisesRegex(ValueError,'unexpected schema transition'): self.run_on(f)
        self.assertEqual(f.writes,0)

    def test_incremental_replay_preserved(self):
        f = self.fake(LEGACY+EXPANSION)
        env = {**ENV,'GITHUB_EVENT_NAME':'schedule','GITHUB_RUN_ID':'123','GITHUB_RUN_ATTEMPT':'1','ARCHIVE_REVISION':'b'*40}
        self.assertTrue(self.m.migrate_and_index(env,PLAN,inventory,f,incremental=True)['productionD1Written'])
        self.assertFalse(self.m.migrate_and_index(env,PLAN,inventory,f,incremental=True)['productionD1Written'])
        self.assertEqual(f.writes,2)

if __name__ == '__main__': unittest.main()
