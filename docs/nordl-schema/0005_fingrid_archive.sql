-- C08 review-only additive DDL for the private research index (nordl-private-research-index).
-- Execute only after exact owner approval AND after the official-archive Worker that accepts the
-- 'fingrid-indexed' schema state is deployed (otherwise its port schema check rejects the new table).
CREATE TABLE IF NOT EXISTS nordl_fingrid_archive_objects_v1 (
 content_sha TEXT PRIMARY KEY CHECK(length(content_sha)=64 AND content_sha NOT GLOB '*[^0-9a-f]*'),
 kind TEXT NOT NULL CHECK(kind IN ('month','delta')),
 month TEXT NOT NULL CHECK(length(month)=7 AND month GLOB '[0-9][0-9][0-9][0-9]-[0-1][0-9]'),
 object_key TEXT NOT NULL UNIQUE CHECK(object_key='archive/fingrid/v1/'||kind||'s/'||month||'/'||content_sha||'.json'),
 revisions INTEGER NOT NULL CHECK(revisions BETWEEN 1 AND 2000000),
 total_revisions INTEGER NOT NULL CHECK(total_revisions>=revisions),
 byte_count INTEGER NOT NULL CHECK(byte_count BETWEEN 1 AND 268435456),
 first_time TEXT NOT NULL CHECK(length(first_time)=25),
 last_time TEXT NOT NULL CHECK(length(last_time)=25 AND last_time>=first_time),
 prev_sha TEXT CHECK(prev_sha IS NULL OR (length(prev_sha)=64 AND prev_sha NOT GLOB '*[^0-9a-f]*' AND prev_sha!=content_sha)),
 source_commit TEXT NOT NULL CHECK(length(source_commit)=40 AND source_commit NOT GLOB '*[^0-9a-f]*'),
 source_blob TEXT NOT NULL CHECK(length(source_blob)=40 AND source_blob NOT GLOB '*[^0-9a-f]*'),
 indexed_at TEXT NOT NULL CHECK(length(indexed_at)=24),
 CHECK(kind='delta' OR (prev_sha IS NULL AND total_revisions=revisions))
) STRICT;
CREATE INDEX IF NOT EXISTS nordl_fingrid_objects_month_v1 ON nordl_fingrid_archive_objects_v1(month,total_revisions,content_sha);
