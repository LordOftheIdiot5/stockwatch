-- P01 review-only additive DDL for the private research index (nordl-private-research-index): one shared index
-- for permanent archive objects of any dataset (PRESERVATION-PLAN approval C). The Fingrid table stays as it is.
-- Execute only after exact owner approval AND after the official-archive Worker that accepts the
-- 'archive-indexed' schema state is deployed (otherwise its port schema check rejects the new table).
CREATE TABLE IF NOT EXISTS nordl_archive_objects_v1 (
 dataset TEXT NOT NULL CHECK(length(dataset) BETWEEN 3 AND 48 AND dataset GLOB '[a-z]*' AND dataset NOT GLOB '*[^a-z0-9-]*'),
 content_sha TEXT NOT NULL CHECK(length(content_sha)=64 AND content_sha NOT GLOB '*[^0-9a-f]*'),
 kind TEXT NOT NULL CHECK(kind IN ('baseline','delta','snapshot','partition','manifest','source','evidence')),
 period TEXT NOT NULL CHECK(length(period) BETWEEN 4 AND 10 AND period GLOB '[0-9][0-9][0-9][0-9]*' AND period NOT GLOB '*[^0-9-]*'),
 name TEXT NOT NULL CHECK(length(name) BETWEEN 1 AND 200),
 object_key TEXT NOT NULL UNIQUE CHECK(length(object_key)<=400
   AND substr(object_key,1,length('archive/'||dataset||'/v1/'||kind||'/'||period||'/'||content_sha||'.'))='archive/'||dataset||'/v1/'||kind||'/'||period||'/'||content_sha||'.'
   AND length(object_key)<=length('archive/'||dataset||'/v1/'||kind||'/'||period||'/'||content_sha||'.')+5),
 byte_count INTEGER NOT NULL CHECK(byte_count BETWEEN 1 AND 268435456),
 row_count INTEGER CHECK(row_count IS NULL OR row_count>=0),
 first_time TEXT CHECK(first_time IS NULL OR length(first_time) BETWEEN 4 AND 25),
 last_time TEXT CHECK(last_time IS NULL OR (length(last_time) BETWEEN 4 AND 25 AND first_time IS NOT NULL AND last_time>=first_time)),
 prev_sha TEXT CHECK(prev_sha IS NULL OR (length(prev_sha)=64 AND prev_sha NOT GLOB '*[^0-9a-f]*' AND prev_sha!=content_sha)),
 source_repo TEXT NOT NULL CHECK(length(source_repo) BETWEEN 3 AND 100),
 source_commit TEXT NOT NULL CHECK(length(source_commit)=40 AND source_commit NOT GLOB '*[^0-9a-f]*'),
 source_path TEXT NOT NULL CHECK(length(source_path) BETWEEN 1 AND 300),
 source_blob TEXT CHECK(source_blob IS NULL OR (length(source_blob)=40 AND source_blob NOT GLOB '*[^0-9a-f]*')),
 licence TEXT NOT NULL CHECK(length(licence) BETWEEN 3 AND 300),
 indexed_at TEXT NOT NULL CHECK(length(indexed_at)=24),
 PRIMARY KEY(dataset,content_sha)
) STRICT;
CREATE INDEX IF NOT EXISTS nordl_archive_objects_period_v1 ON nordl_archive_objects_v1(dataset,period,content_sha);
