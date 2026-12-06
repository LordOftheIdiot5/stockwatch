"""Offline SQLite regression for exact constant-cost news archive counter."""
import sqlite3
import json
import subprocess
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
    def test_worker_batch_sql_exact_sqlite_replay(self):
        # Obtain the real Worker SQL and bound payload through its authenticated API.
        harness = r"""
import {readFileSync} from 'node:fs';
const source=readFileSync('worker/index.js','utf8');
const {default:worker}=await import('data:text/javascript;charset=utf-8,'+encodeURIComponent(source));
const statements=[];
const DB={prepare(sql){return {bind(body){statements.push([sql,body]);return {}}}},async batch(x){return x.map(()=>({success:true}))}};
const base={id:'a',ticker:'A',headline:'first',type:'news',url:'https://example.test/a',published:'2026-12-05T00:00:00Z'};
const items=[base,{...base,headline:'do not replace',match:'issuer_code'},{...base,id:'c',headline:'new'},{...base,id:'c',headline:'do not replace',match:'name_mentioned'}];
const response=await worker.fetch(new Request('https://example.test/api/news/ingest',{method:'POST',headers:{authorization:'Bearer secret'},body:JSON.stringify({items})}),{DB,NEWS_INGEST_TOKEN:'secret'});
if(response.status!==200)throw Error('Worker ingestion failed');
console.log(JSON.stringify({statements,body:await response.json()}));
"""
        output=subprocess.run(["node","--input-type=module","-e",harness],cwd=ROOT,check=True,capture_output=True,text=True)
        result=json.loads(output.stdout)
        self.assertEqual(result["body"],{"accepted":4})
        self.assertEqual(len(result["statements"]),1)
        for sql,body in result["statements"]:
            self.db.execute(sql,(body,))
        self.check(3)
        self.assertEqual(self.db.execute("SELECT headline,source_match FROM news_items WHERE id='a'").fetchone(),("Headline","issuer_code"))
        self.assertEqual(self.db.execute("SELECT headline,source_match FROM news_items WHERE id='c'").fetchone(),("new","name_mentioned"))
        before=self.db.total_changes
        for sql,body in result["statements"]:
            self.db.execute(sql,(body,))
        self.assertEqual(self.db.total_changes,before)
        self.check(3)
if __name__=="__main__":unittest.main()
