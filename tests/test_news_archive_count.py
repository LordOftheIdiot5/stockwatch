"""Offline SQLite regression for exact constant-cost news archive counter."""
import sqlite3
import unittest
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1]
MIGRATION=(ROOT/"database/0004_news_archive_count.sql").read_text()
INSERT="""INSERT INTO news_items(id,ticker,company_name,kind,headline,original_url,published_at,recorded_at,source_match)
VALUES(?, 'A','A','news','Headline','https://example.test/', '2026-12-05','2026-12-05',?)
ON CONFLICT(id) DO UPDATE SET source_match=excluded.source_match
WHERE source_match='unverified' AND excluded.source_match!='unverified'"""
class NewsCounter(unittest.TestCase):
    def setUp(self):
        self.db=sqlite3.connect(":memory:")
        self.addCleanup(self.db.close)
        self.db.executescript((ROOT/"database/0001_core.sql").read_text())
        self.db.executemany(INSERT,[("a","unverified"),("b","unverified")])
        self.db.commit()
        self.db.executescript(MIGRATION)
    def count(self):
        return self.db.execute("SELECT articles FROM news_archive_count WHERE singleton=1").fetchone()[0]
    def check(self,n):
        self.assertEqual(self.count(),n)
        self.assertEqual(self.db.execute("SELECT COUNT(*) FROM news_items").fetchone()[0],n)
    def test_existing_rows_and_idempotent_migration(self):
        self.check(2)
        self.db.executescript(MIGRATION)
        self.check(2)
    def test_insert_duplicate_upgrade_delete(self):
        self.db.execute(INSERT,("a","unverified"));self.check(2)
        self.db.execute(INSERT,("a","issuer_code"));self.check(2)
        self.db.execute(INSERT,("c","unverified"));self.check(3)
        self.db.execute("DELETE FROM news_items WHERE id='b'");self.check(2)
    def test_rollback_keeps_counter_consistent(self):
        self.db.execute(INSERT,("c","unverified"));self.check(3)
        self.db.rollback();self.check(2)
    def test_point_lookup_query_plan(self):
        p=self.db.execute("EXPLAIN QUERY PLAN SELECT articles FROM news_archive_count WHERE singleton=1").fetchall()
        self.assertTrue(any("SEARCH" in r[3] and "INTEGER PRIMARY KEY" in r[3] for r in p),p)
        self.assertFalse(any("news_items" in r[3] for r in p),p)
if __name__=="__main__":unittest.main()
