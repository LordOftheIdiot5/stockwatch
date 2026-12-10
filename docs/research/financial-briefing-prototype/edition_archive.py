"""Local review-only archive of the first exact financial briefing edition."""
import json
import os
from pathlib import Path
import stat
import tempfile
from edition_manifest import canonical, digest, create_review_edition, load_pinned, DAY
from financial_briefing import build

EDITION_PIN = 'c30ffebf33f54a2538eb873da955f77859158422ea81160e0aa983ed6826039b'
NAME = 'financial-review-' + DAY + '.json'
LIMIT = 65536


def pack(sec, brreg):
    raw = create_review_edition(sec, brreg)
    edition = load_pinned(raw, EDITION_PIN)
    report = build(sec, brreg, DAY)
    if digest(canonical(report)) != edition['reportSha256']:
        raise ValueError('report mismatch')
    return canonical(dict(schemaVersion=1, kind='local_review_archive',
                          edition=edition, report=report))


def replay(bundle, expected, sec, brreg):
    """Recompute with exact original input bytes; a self-hash is not provenance."""
    if type(bundle) is not bytes or len(bundle) > LIMIT or digest(bundle) != expected:
        raise ValueError('bundle identity mismatch')
    if bundle != pack(sec, brreg):
        raise ValueError('original inputs or report mismatch')
    return json.loads(bundle)['report']


def read_regular(path):
    fd = os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
    with os.fdopen(fd, 'rb') as stream:
        if not stat.S_ISREG(os.fstat(stream.fileno()).st_mode):
            raise ValueError('not regular archive file')
        data = stream.read(LIMIT + 1)
        if len(data) > LIMIT:
            raise ValueError('archive file too large')
        return data


def retain(directory, sec, brreg):
    """Trusted existing local scratch directory; never replace a stored edition."""
    def result(status, **extra):
        return dict(status=status, productionAuthorized=False,
                    publicationAuthorized=False, **extra)
    temp = None
    try:
        if not isinstance(directory, (str, Path)):
            return result('hold')
        root = Path(directory)
        if not root.is_absolute() or root.is_symlink() or not root.is_dir():
            return result('hold')
        payload = pack(sec, brreg)
        dest = root / NAME
        with tempfile.NamedTemporaryFile(dir=root, prefix='.review-', delete=False) as f:
            temp = Path(f.name)
            f.write(payload)
            f.flush()
            os.fsync(f.fileno())
        try:
            os.link(temp, dest)
            state = 'retained'
        except FileExistsError:
            state = 'already_retained'
        if read_regular(dest) != payload:
            return result('conflicting_edition_hold')
        fd = os.open(root, os.O_RDONLY | os.O_DIRECTORY)
        try:
            os.fsync(fd)
        finally:
            os.close(fd)
        return result(state, bundleSha256=digest(payload))
    except (ValueError, OSError, TypeError, KeyError, AttributeError):
        return result('archive_unavailable_or_invalid_hold')
    finally:
        if temp is not None:
            try:
                temp.unlink()
            except OSError:
                pass
