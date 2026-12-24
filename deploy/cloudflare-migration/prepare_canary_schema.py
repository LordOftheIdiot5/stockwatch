"""Generate an exact-base canary integration candidate without changing runtime files."""
import hashlib
from pathlib import Path

BASE_BLOB = '006cf828af608e002bad9ac833789ba87cff43f6'


def prepare(source):
    if not isinstance(source, bytes):
        raise ValueError('source bytes required')
    digest = hashlib.sha1(f'blob {len(source)}\0'.encode() + source).hexdigest()
    if digest != BASE_BLOB:
        raise ValueError('canary source changed; re-review required')
    text = source.decode('utf-8')
    replacements = (
        ('from lseg_current_n75 import storage_client\n',
         'from lseg_current_n75 import storage_client\n'
         'sys.path.insert(0,str(ROOT/"deploy/cloudflare-migration"))\n'
         'from schema_guard import classify as classify_schema, require_stable\n'),
        ('    expected=expected_schema()\n'
         '    before=normal_schema(query([q(SCHEMA_QUERY)])[0]["results"])\n'
         '    if before and before!=expected:raise ValueError("unexpected existing schema")\n'
         '    migrated=False\n'
         '    if not before:\n',
         '    before=classify_schema(query([q(SCHEMA_QUERY)])[0]["results"],ROOT)\n'
         '    migrated=False\n'
         '    if before=="empty":\n'),
        ('    if normal_schema(query([q(SCHEMA_QUERY)])[0]["results"])!=expected:raise ValueError("schema readback")\n',
         '    after=classify_schema(query([q(SCHEMA_QUERY)])[0]["results"],ROOT)\n'
         '    require_stable(before,after,initial_creation=migrated)\n'),
    )
    for old, new in replacements:
        if text.count(old) != 1:
            raise ValueError('unexpected integration anchor')
        text = text.replace(old, new)
    compile(text, 'candidate_canary.py', 'exec')
    return text


if __name__ == '__main__':
    import sys
    root = Path(__file__).resolve().parents[2]
    sys.stdout.write(prepare((root / 'scripts/d1_archive_canary_cf01.py').read_bytes()))
