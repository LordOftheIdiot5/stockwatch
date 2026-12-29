"""Offline synthetic ZIP catalogue safety tests."""
import io
import stat
import unittest
import warnings
from hashlib import sha256
from unittest.mock import patch
from zipfile import ZipFile, ZipInfo, ZIP_DEFLATED, ZIP_STORED
from scripts.shared_uk_accounts_zip import inspect_uk_accounts_zip

NORMAL = "Prod223_0123_01234567_20251231.xml"
REVISED = "Prod223_0123_01234567_20251231_revised_20261120023654.html"


def fixture(entries, compression=ZIP_STORED, comment=b""):
    buf = io.BytesIO()
    with warnings.catch_warnings():
        warnings.simplefilter("ignore", UserWarning)
        with ZipFile(buf, "w", compression=compression) as archive:
            for name, data in entries:
                archive.writestr(name, data)
            archive.comment = comment
    buf.seek(0)
    return buf


class TestUkAccountsZip(unittest.TestCase):
    def reject(self, stream, reason):
        with self.assertRaisesRegex(ValueError, reason):
            inspect_uk_accounts_zip(stream)

    def test_catalogue_and_digest(self):
        stream = fixture([(NORMAL, b"synthetic")])
        result = inspect_uk_accounts_zip(stream)
        self.assertEqual(result["sha256"], sha256(stream.getvalue()).hexdigest())
        member = result["recognizedMembers"][0]
        self.assertEqual(member["companyNumber"], "01234567")
        self.assertEqual(member["balanceSheetDate"], "2025-12-31")
        self.assertEqual(member["status"], "catalogue-only")

    def test_original_and_revision_retained(self):
        result = inspect_uk_accounts_zip(fixture([(NORMAL, b"a"), (REVISED, b"b")]))
        members = result["recognizedMembers"]
        self.assertEqual(len(members), 2)
        self.assertIsNone(members[0]["revisionTimestampUnzoned"])
        self.assertEqual(members[1]["revisionTimestampUnzoned"], "2026-11-20T02:36:54")

    def test_nested_not_opened(self):
        name = NORMAL.replace(".xml", ".zip")
        result = inspect_uk_accounts_zip(fixture([(name, b"not a ZIP")]))
        self.assertEqual(result["nestedMembersNotOpened"], 1)
        self.assertEqual(result["recognizedMembers"][0]["status"], "nested-not-opened")

    def test_unknown_names_ignored(self):
        result = inspect_uk_accounts_zip(fixture([("readme.txt", b"fixture")]))
        self.assertEqual(result["ignoredMembers"], 1)
        self.assertEqual(result["recognizedMembers"], [])

    def test_traversal_and_absolute_paths(self):
        for name in ("../bad.xml", "/bad.xml", "C:\\bad.xml", "sub/bad.xml"):
            self.reject(fixture([(name, b"a")]), "unsafe member name")

    def test_symlink(self):
        link = ZipInfo("link.xml")
        link.create_system = 3
        link.external_attr = (stat.S_IFLNK | 0o777) << 16
        self.reject(fixture([(link, b"a")]), "nonregular member")

    def test_duplicates_case_insensitive(self):
        self.reject(fixture([(NORMAL, b"a"), (NORMAL.lower(), b"b")]),
                    "duplicate member name")

    def test_expansion_ratio(self):
        self.reject(fixture([(NORMAL, b"a" * 100000)], ZIP_DEFLATED),
                    "expansion ratio")

    def test_member_cap(self):
        with patch("scripts.shared_uk_accounts_zip.MAX_MEMBER", 3):
            self.reject(fixture([(NORMAL, b"1234")]), "member size limit")

    def test_aggregate_cap(self):
        with patch("scripts.shared_uk_accounts_zip.MAX_EXPANSION", 3):
            self.reject(fixture([(NORMAL, b"12"), (REVISED, b"34")]),
                        "cumulative expansion limit")

    def test_member_count_cap(self):
        with patch("scripts.shared_uk_accounts_zip.MAX_MEMBERS", 1):
            self.reject(fixture([(NORMAL, b"a"), (REVISED, b"b")]), "directory layout")

    def test_directory_cap(self):
        with patch("scripts.shared_uk_accounts_zip.MAX_DIRECTORY", 1):
            self.reject(fixture([(NORMAL, b"a")]), "directory layout")

    def test_archive_cap(self):
        with patch("scripts.shared_uk_accounts_zip.MAX_ARCHIVE", 22):
            self.reject(fixture([(NORMAL, b"a")]), "archive size")

    def test_invalid_date(self):
        self.reject(fixture([(NORMAL.replace("20251231", "20250230"), b"a")]),
                    "invalid member date")

    def test_comments_and_trailing_data_rejected(self):
        self.reject(fixture([(NORMAL, b"a")], comment=b"comment"), "directory layout")
        raw = fixture([(NORMAL, b"a")]).getvalue() + b"trailing"
        self.reject(io.BytesIO(raw), "directory layout")

    def test_no_member_reads(self):
        stream = fixture([(NORMAL, b"a")])
        with patch.object(ZipFile, "open", side_effect=AssertionError("member opened")):
            result = inspect_uk_accounts_zip(stream)
        self.assertEqual(len(result["recognizedMembers"]), 1)

    def test_empty_archive_rejected(self):
        self.reject(fixture([]), "directory layout")


if __name__ == "__main__":
    unittest.main()
