"""Offline research verifier. Assumes a controller-owned, quiescent snapshot; never authorizes execution."""
import hashlib
import os
from pathlib import Path
import re
import stat
import subprocess

ENV = dict(PATH='/usr/bin:/bin', HOME='/nonexistent', LANG='C.UTF-8',
           GIT_CONFIG_NOSYSTEM='1', GIT_CONFIG_GLOBAL='/dev/null',
           GIT_NO_REPLACE_OBJECTS='1', GIT_NO_LAZY_FETCH='1',
           GIT_TERMINAL_PROMPT='0', GIT_OPTIONAL_LOCKS='0')
OID = re.compile(r'[0-9a-f]{40}\Z')
ALLOWED_CONFIG = {'core.repositoryformatversion': {'0'}, 'core.bare': {'false'},
                  'core.filemode': {'true', 'false'}, 'core.logallrefupdates': {'true', 'false'}}


def _require(condition, reason):
    if not condition:
        raise ValueError(reason)


def _walk_error(error):
    raise error


def review_store(path, *, base, base_tree, head, head_tree):
    """Pins must originate outside the candidate. Strictly supports standalone SHA1 clones."""
    def result(decision, reason, **extra):
        return dict(decision=decision, reason=reason, authorizesExecution=False, **extra)

    try:
        _require(all(type(x) is str and OID.fullmatch(x) and x != '0'*40
                     for x in (base, base_tree, head, head_tree)) and base != head, 'invalid_pins')
        root = Path(path)
        _require(root.is_absolute() and root.resolve(strict=True) == root, 'untrusted_root')
        gd = root / '.git'
        _require(gd.is_dir() and not gd.is_symlink(), 'not_standalone')
        # Reject path redirection, external object stores and incomplete-history markers before Git reads.
        for name in ('commondir', 'gitdir', 'shallow', 'info/grafts', 'objects/info/alternates',
                     'objects/info/http-alternates', 'worktrees', 'refs/replace', 'config.worktree'):
            _require(not os.path.lexists(gd / name), 'unsupported_metadata')
        for directory, dirs, files in os.walk(gd, followlinks=False, onerror=_walk_error):
            for name in dirs + files:
                p = Path(directory) / name
                mode = p.lstat().st_mode
                _require(stat.S_ISDIR(mode) or stat.S_ISREG(mode), 'redirected_metadata')
                _require(not name.endswith(('.promisor', '.lock')), 'incomplete_or_mutating_store')
                if stat.S_ISREG(mode):
                    _require(p.stat().st_nlink == 1, 'shared_metadata_inode')

        def git(*args):
            return subprocess.run(['/usr/bin/git', '--no-replace-objects',
                 '-c', 'protocol.allow=never', '-c', 'core.hooksPath=/dev/null',
                 '-c', 'core.fsmonitor=false', *args], cwd=root, env=ENV,
                 stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                 check=True, timeout=120).stdout

        config = git('config', '--file', str(gd/'config'), '--no-includes', '--null', '--list')
        seen = set()
        for row in config.split(b'\0'):
            if not row:
                continue
            key, value = row.decode('utf-8').split('\n', 1)
            _require(key not in seen and value in ALLOWED_CONFIG.get(key, ()), 'untrusted_config')
            seen.add(key)
        _require({'core.repositoryformatversion', 'core.bare'} <= seen, 'untrusted_config')
        _require(git('rev-parse', '--show-object-format').strip() == b'sha1' and
                 git('rev-parse', '--is-shallow-repository').strip() == b'false', 'unsupported_store')
        _require(not git('for-each-ref', '--format=%(refname)', 'refs/replace').strip(), 'replacement_refs')
        # Full object integrity, not connectivity-only. Conservative failure on any corrupt object.
        git('fsck', '--full', '--strict', '--no-reflogs', base, head)
        for commit, tree in ((base, base_tree), (head, head_tree)):
            _require(git('cat-file', '-t', commit).strip() == b'commit' and
                     git('rev-parse', commit+'^{tree}').decode().strip() == tree, 'wrong_tree')
        git('merge-base', '--is-ancestor', base, head)
        _require(git('rev-parse', '--verify', 'HEAD').decode().strip() == head, 'wrong_checkout_head')
        # Read raw tracked bytes, not index/stat-cache or clean-filter output. Reject symlinks/submodules.
        expected = {}
        for row in git('ls-tree', '-rz', head).split(b'\0'):
            if not row:
                continue
            meta, raw = row.split(b'\t', 1)
            mode, kind, oid = meta.decode().split()
            name = raw.decode('utf-8')
            parts = name.split('/')
            _require(all(x not in ('', '.', '..', '.git') for x in parts) and
                     '\\' not in name and mode in ('100644', '100755') and kind == 'blob', 'unsupported_tree_entry')
            _require(name not in expected, 'duplicate_path')
            expected[name] = (mode, oid)
        index = {}
        for row in git('ls-files', '--stage', '-z').split(b'\0'):
            if not row:
                continue
            meta, raw = row.split(b'\t', 1)
            mode, oid, stage = meta.decode().split()
            name = raw.decode('utf-8')
            _require(stage == '0' and name not in index, 'unmerged_or_duplicate_index')
            index[name] = (mode, oid)
        _require(index == expected, 'index_tree_mismatch')
        actual = set()
        for directory, dirs, files in os.walk(root, followlinks=False, onerror=_walk_error):
            if Path(directory) == root:
                dirs.remove('.git')
            for name in dirs + files:
                p = Path(directory) / name
                mode = p.lstat().st_mode
                _require(stat.S_ISDIR(mode) or stat.S_ISREG(mode), 'unsupported_checkout_entry')
                if stat.S_ISDIR(mode):
                    _require(name.lower() != '.git', 'nested_git_directory')
                    continue
                rel = p.relative_to(root).as_posix()
                _require(rel in expected and p.stat().st_nlink == 1, 'unexpected_or_shared_checkout_file')
                want_mode, want_oid = expected[rel]
                with p.open('rb') as f:
                    h = hashlib.sha1(f'blob {p.stat().st_size}\0'.encode())
                    for block in iter(lambda: f.read(1024*1024), b''):
                        h.update(block)
                _require(h.hexdigest() == want_oid and bool(mode & stat.S_IXUSR) == (want_mode == '100755'), 'checkout_bytes_or_mode')
                actual.add(rel)
        _require(actual == set(expected), 'missing_checkout_file')
        _require(git('rev-parse', '--verify', 'HEAD').decode().strip() == head, 'checkout_changed')
        return result('verified_store_review', 'exact_quiescent_snapshot', head=head, tree=head_tree, files=len(actual))
    except (ValueError, OSError, UnicodeError, TypeError) as e:
        return result('hold', str(e) if type(e) is ValueError else 'filesystem_unavailable')
    except (subprocess.SubprocessError, KeyError):
        return result('hold', 'git_evidence_unavailable_or_invalid')
