"""Fail-closed evidence preservation during the temporary ESEF publication hold."""
from hashlib import sha256
from pathlib import Path

RETAINED_SHA256 = "466f881f5927300612cce17b6f9e4733e16f0967dca3c7831fb7a3e8cc2c6436"

def verify_retained(path: Path, expected_sha256: str = RETAINED_SHA256) -> str:
    """Read only; reject a missing, modified, or symlinked retained corpus."""
    if path.is_symlink() or not path.is_file():
        raise ValueError("retained ESEF evidence unavailable or unsafe")
    digest = sha256(path.read_bytes()).hexdigest()
    if digest != expected_sha256:
        raise ValueError("retained ESEF evidence changed; review required")
    return digest
