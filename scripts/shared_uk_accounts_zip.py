"""Offline Companies House ZIP catalogue inspector.

Reads only archive metadata and a bounded archive fingerprint. Never extracts
members, follows member paths, downloads data or publishes financial records.
"""
from datetime import datetime
from hashlib import sha256
import re
import stat
import struct
from zipfile import ZipFile, ZIP_STORED, ZIP_DEFLATED

MIB = 1024 * 1024
MAX_ARCHIVE = 256 * MIB
MAX_DIRECTORY = 8 * MIB
MAX_MEMBERS = 20000
MAX_MEMBER = 16 * MIB
MAX_EXPANSION = 1024 * MIB
MAX_RATIO = 200
NAME = re.compile(
    r"Prod[0-9]{1,6}_[0-9]{1,10}_([0-9]{8}|[A-Z]{2}[0-9]{6})_"
    r"([0-9]{8})(_CIC)?(?:_revised_([0-9]{14}))?\.(xml|html|zip)"
)


def inspect_uk_accounts_zip(stream):
    """Strict non-ZIP64, single-volume, comment-free pilot; seekable bytes."""
    stream.seek(0, 2)
    size = stream.tell()
    if not 22 <= size <= MAX_ARCHIVE:
        raise ValueError("archive size outside pilot limit")

    # Bound central directory before ZipFile constructs its in-memory list.
    stream.seek(size - 22)
    signature, disk, cd_disk, on_disk, count, cd_size, cd_offset, comment = (
        struct.unpack("<4s4H2LH", stream.read(22))
    )
    if (signature != b"PK\x05\x06" or disk or cd_disk or comment
            or on_disk != count or count == 0 or count > MAX_MEMBERS
            or cd_size > MAX_DIRECTORY or cd_size < count * 46
            or cd_offset + cd_size != size - 22):
        raise ValueError("unsupported ZIP directory layout")

    stream.seek(0)
    if stream.read(4) != b"PK\x03\x04":
        raise ValueError("unexpected archive prefix")

    entries, seen = [], set()
    expanded = ignored = nested = 0
    with ZipFile(stream, mode="r") as archive:
        members = archive.infolist()
        if len(members) != count:
            raise ValueError("directory member count mismatch")
        for member in members:
            name = member.orig_filename
            # All members, including unselected ones, must pass safety gates.
            if (name != member.filename or len(name) > 180
                    or not re.fullmatch(r"[A-Za-z0-9_.-]+", name)
                    or name in (".", "..") or name.startswith(".")):
                raise ValueError("unsafe member name")
            folded = name.casefold()
            if folded in seen:
                raise ValueError("duplicate member name")
            seen.add(folded)
            mode = (member.external_attr >> 16) & 0xffff
            if (member.is_dir() or member.external_attr & 0x10
                    or stat.S_IFMT(mode) not in (0, stat.S_IFREG)):
                raise ValueError("nonregular member")
            if member.flag_bits & 0x2041:
                raise ValueError("encrypted member")
            if member.compress_type not in (ZIP_STORED, ZIP_DEFLATED):
                raise ValueError("unsupported compression")
            if not 0 <= member.header_offset < cd_offset:
                raise ValueError("invalid local header offset")
            if member.file_size > MAX_MEMBER:
                raise ValueError("member size limit")
            if member.file_size > MAX_RATIO * max(1, member.compress_size):
                raise ValueError("member expansion ratio limit")
            expanded += member.file_size
            if expanded > MAX_EXPANSION:
                raise ValueError("cumulative expansion limit")

            match = NAME.fullmatch(name)
            if not match:
                ignored += 1
                continue
            company, balance, cic, revision, extension = match.groups()
            try:
                period = datetime.strptime(balance, "%Y%m%d").date().isoformat()
                stamp = (datetime.strptime(revision, "%Y%m%d%H%M%S").isoformat()
                         if revision else None)
            except ValueError as exc:
                raise ValueError("invalid member date") from exc
            if extension == "zip":
                nested += 1
            entries.append({
                "member": name, "companyNumber": company,
                "balanceSheetDate": period, "communityInterestMarker": bool(cic),
                "revisionTimestampUnzoned": stamp,
                "format": extension,
                "status": "nested-not-opened" if extension == "zip" else "catalogue-only",
                "compressedBytes": member.compress_size,
                "declaredUncompressedBytes": member.file_size,
            })

    # Exact archive fingerprint, without retaining or extracting its contents.
    stream.seek(0)
    digest = sha256()
    remaining = size
    while remaining:
        chunk = stream.read(min(MIB, remaining))
        if not chunk:
            raise ValueError("archive truncated during hashing")
        digest.update(chunk)
        remaining -= len(chunk)
    if stream.read(1):
        raise ValueError("archive size changed")
    return {
        "schemaVersion": 1, "sha256": digest.hexdigest(),
        "archiveBytes": size, "declaredMemberCount": count,
        "declaredExpansionBytes": expanded,
        "recognizedMembers": sorted(entries, key=lambda e: e["member"]),
        "ignoredMembers": ignored, "nestedMembersNotOpened": nested,
        "notice": "Metadata only; member bytes, CRC, local headers, company "
                  "identity, taxonomy and rights are not accepted or verified.",
    }
