"""Review-only exact D1 schema compatibility guard; no network or writes."""
import re
import sqlite3
from contextlib import closing
from pathlib import Path

QUERY = "SELECT type,name,tbl_name,sql FROM sqlite_master WHERE substr(name,1,7)!='sqlite_' AND substr(name,1,4)!='_cf_' ORDER BY name"
TOKEN = re.compile(r"'(?:''|[^'])*'|\"(?:\"\"|[^\"])*\"|[A-Za-z_][A-Za-z_0-9]*|\d+|\s+|[^\s]")


def fingerprint(rows):
    """Preserve literal case and spaces; normalize only SQL formatting."""
    result = []
    for r in rows:
        sql = r['sql']
        if not isinstance(sql, str) or not sql or len(sql) > 32768:
            raise ValueError('invalid schema SQL')
        tokens = [t if t[0] in "'\"" else t.lower() for t in TOKEN.findall(sql) if not t.isspace()]
        if tokens[:2] in (['create', 'table'], ['create', 'index']) and tokens[2:5] == ['if', 'not', 'exists']:
            del tokens[2:5]
        result.append((r['type'], r['name'], r['tbl_name'], tuple(tokens)))
    if len({r[1] for r in result}) != len(result):
        raise ValueError('duplicate schema object')
    return sorted(result)


def expected(root):
    root = Path(root)
    with closing(sqlite3.connect(':memory:')) as db:
        db.row_factory = sqlite3.Row
        db.executescript((root / 'docs/nordl-schema/0004_archive_verification.sql').read_text(encoding='utf-8'))
        legacy = fingerprint(db.execute(QUERY))
        db.executescript((root / 'deploy/cloudflare-migration/port-throughput-d1-fixture.sql').read_text(encoding='utf-8'))
        expanded = fingerprint(db.execute(QUERY))
        db.executescript((root / 'deploy/cloudflare-migration/port-source-schema-migration.review.sql').read_text(encoding='utf-8'))
        source_checked = fingerprint(db.execute(QUERY))
    if len(legacy) != 4 or len(expanded) != 6 or not set(legacy) < set(expanded):
        raise ValueError('unexpected reviewed schema definitions')
    if len(source_checked) != 8 or not set(expanded) < set(source_checked):
        raise ValueError('unexpected source-check schema definitions')
    return legacy, expanded, source_checked


def fingrid_indexed(root):
    """C08: source-checked schema plus the additive Fingrid archive index (0005), exactly."""
    root = Path(root)
    with closing(sqlite3.connect(':memory:')) as db:
        db.row_factory = sqlite3.Row
        for name in ('docs/nordl-schema/0004_archive_verification.sql',
                     'deploy/cloudflare-migration/port-throughput-d1-fixture.sql',
                     'deploy/cloudflare-migration/port-source-schema-migration.review.sql',
                     'docs/nordl-schema/0005_fingrid_archive.sql'):
            db.executescript((root / name).read_text(encoding='utf-8'))
        result = fingerprint(db.execute(QUERY))
    if len(result) != 10 or not set(expected(root)[2]) < set(result):
        raise ValueError('unexpected Fingrid index schema definitions')
    return result


def archive_indexed(root):
    """P01: Fingrid-indexed schema plus the shared archive object index (0006), exactly."""
    root = Path(root)
    with closing(sqlite3.connect(':memory:')) as db:
        db.row_factory = sqlite3.Row
        for name in ('docs/nordl-schema/0004_archive_verification.sql',
                     'deploy/cloudflare-migration/port-throughput-d1-fixture.sql',
                     'deploy/cloudflare-migration/port-source-schema-migration.review.sql',
                     'docs/nordl-schema/0005_fingrid_archive.sql',
                     'docs/nordl-schema/0006_archive_objects.sql'):
            db.executescript((root / name).read_text(encoding='utf-8'))
        result = fingerprint(db.execute(QUERY))
    if len(result) != 12 or not set(fingrid_indexed(root)) < set(result):
        raise ValueError('unexpected archive index schema definitions')
    return result


def classify(rows, root):
    actual = fingerprint(rows)
    legacy, expanded, source_checked = expected(root)
    if not actual:
        return 'empty'
    if actual == legacy:
        return 'legacy'
    if actual == expanded:
        return 'expanded'
    if actual == source_checked:
        return 'source-checked'
    if actual == fingrid_indexed(root):
        return 'fingrid-indexed'
    if actual == archive_indexed(root):
        return 'archive-indexed'
    raise ValueError('unexpected existing schema')


def require_stable(before, after, *, initial_creation=False):
    """No schema migration is performed here. Only the existing initial legacy creation is allowed."""
    if initial_creation:
        if (before, after) != ('empty', 'legacy'):
            raise ValueError('unexpected initial schema transition')
    elif before not in ('legacy', 'expanded', 'source-checked', 'fingrid-indexed', 'archive-indexed') or after != before:
        raise ValueError('unexpected schema transition')
    return after
