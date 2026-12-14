"""Local explicit-file checksum manifest. No network, exports, encryption or SQL execution."""
import argparse
import hashlib
import json
import os
import re
import stat
from pathlib import Path

MAX_FILES = 1000
MAX_MANIFEST = 1024 * 1024
NAME = "manifest.json"
SAFE = re.compile(r"[A-Za-z0-9][A-Za-z0-9._-]{0,127}(?:/[A-Za-z0-9][A-Za-z0-9._-]{0,127}){0,7}")
HEX = re.compile(r"[0-9a-f]{64}")
RESERVED = re.compile(r"^(CON|PRN|AUX|NUL|COM[1-9]|LPT[1-9])(?:\.|$)", re.I)

def checked(path):
    s = path.lstat()
    if stat.S_ISLNK(s.st_mode) or getattr(s, "st_file_attributes", 0) & getattr(stat, "FILE_ATTRIBUTE_REPARSE_POINT", 0x400):
        raise ValueError("link or reparse point")
    return s

def root_path(root):
    p = Path(root).absolute()
    for part in [*reversed(p.parents), p]:
        if not stat.S_ISDIR(checked(part).st_mode):
            raise ValueError("directory required")
    return p

def target(root, name):
    if not isinstance(name, str) or not SAFE.fullmatch(name) or any(p in {".", ".."} or p.endswith(".") or RESERVED.match(p) for p in name.split("/")) or name.casefold() == NAME:
        raise ValueError("invalid relative filename")
    p = root
    for i, part in enumerate(name.split("/")):
        p = p / part
        s = checked(p)
        if i < len(name.split("/"))-1 and not stat.S_ISDIR(s.st_mode):
            raise ValueError("directory required")
    if not stat.S_ISREG(s.st_mode):
        raise ValueError("regular file required")
    return p

def digest(root, name):
    p = target(root, name)
    before = checked(p)
    h = hashlib.sha256()
    count = 0
    with p.open("rb") as handle:
        initial = os.fstat(handle.fileno())
        if not os.path.samestat(before, initial):
            raise ValueError("file changed")
        for block in iter(lambda: handle.read(1024*1024), b""):
            h.update(block)
            count += len(block)
        final = os.fstat(handle.fileno())
    after = checked(p)
    if not os.path.samestat(initial, after) or any((s.st_size, s.st_mtime_ns) != (count, initial.st_mtime_ns) for s in (before, initial, final, after)) or count == 0:
        raise ValueError("empty or changed file")
    return {"path": name, "bytes": count, "sha256": h.hexdigest()}

def validated_names(names):
    if not isinstance(names, list) or not 1 <= len(names) <= MAX_FILES or any(not isinstance(n, str) for n in names) or len({n.casefold() for n in names}) != len(names):
        raise ValueError("invalid or duplicate file list")
    return sorted(names)

def create(root, names):
    root = root_path(root)
    doc = {"schemaVersion": 1, "scope": "local-explicit-files-only", "files": [digest(root, n) for n in validated_names(names)]}
    raw = json.dumps(doc, sort_keys=True, indent=2).encode("utf-8") + b"\n"
    if len(raw) > MAX_MANIFEST:
        raise ValueError("manifest size")
    with (root / NAME).open("xb") as handle:
        handle.write(raw)
    return {"files": len(doc["files"]), "bytes": sum(r["bytes"] for r in doc["files"]), "manifestSha256": hashlib.sha256(raw).hexdigest(), "scope": doc["scope"]}

def unique_object(pairs):
    out = {}
    for key, value in pairs:
        if key in out:
            raise ValueError("duplicate manifest key")
        out[key] = value
    return out

def verify(root, expected_sha256=None):
    if expected_sha256 is not None and (not isinstance(expected_sha256, str) or not HEX.fullmatch(expected_sha256)):
        raise ValueError("invalid expected manifest digest")
    root = root_path(root)
    path = root / NAME
    s = checked(path)
    if not stat.S_ISREG(s.st_mode) or not 0 < s.st_size <= MAX_MANIFEST:
        raise ValueError("invalid manifest")
    with path.open("rb") as f:
        raw = f.read(MAX_MANIFEST+1)
    if len(raw) != s.st_size:
        raise ValueError("manifest changed")
    manifest_sha = hashlib.sha256(raw).hexdigest()
    if expected_sha256 is not None and manifest_sha != expected_sha256:
        raise ValueError("manifest digest mismatch")
    doc = json.loads(raw, object_pairs_hook=unique_object)
    if not isinstance(doc, dict) or set(doc) != {"schemaVersion", "scope", "files"} or type(doc["schemaVersion"]) is not int or doc["schemaVersion"] != 1 or doc["scope"] != "local-explicit-files-only" or not isinstance(doc["files"], list):
        raise ValueError("manifest contract")
    rows = doc["files"]
    if any(not isinstance(r, dict) or set(r) != {"path","bytes","sha256"} or type(r["bytes"]) is not int or r["bytes"] < 1 or not isinstance(r["sha256"], str) or not HEX.fullmatch(r["sha256"]) for r in rows):
        raise ValueError("manifest row")
    names = validated_names([r["path"] for r in rows])
    expected = {r["path"]:r for r in rows}
    if any(digest(root, n) != expected[n] for n in names):
        raise ValueError("checksum mismatch")
    return {"files": len(rows), "bytes": sum(r["bytes"] for r in rows), "manifestSha256": manifest_sha, "scope": doc["scope"], "verified": True, "expectedManifestMatched": expected_sha256 is not None}

def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("mode", choices=["create","verify"])
    p.add_argument("--root", required=True)
    p.add_argument("--file", action="append")
    p.add_argument("--expected-manifest-sha256", help="Separately retained trusted manifest digest (verify only)")
    a = p.parse_args()
    if a.mode == "create" and a.expected_manifest_sha256 is not None:
        p.error("--expected-manifest-sha256 is only for verify")
    if a.mode == "verify" and a.file:
        p.error("--file is only for create")
    try:
        out = create(a.root, a.file) if a.mode == "create" else verify(a.root, a.expected_manifest_sha256)
    except (OSError, ValueError, TypeError) as e:
        print(json.dumps({"status":"failed","errorType":type(e).__name__}))
        return 1
    print(json.dumps(out, sort_keys=True))
    return 0

if __name__ == "__main__":
    raise SystemExit(main())
