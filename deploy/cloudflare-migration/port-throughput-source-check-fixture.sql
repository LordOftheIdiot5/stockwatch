-- Isolated candidate only. No remote schema change authorized.
CREATE TABLE IF NOT EXISTS nordl_port_check_attempts_v1 (
 scheduled_at TEXT PRIMARY KEY NOT NULL CHECK(length(scheduled_at)=24),
 content_sha TEXT NOT NULL CHECK(length(content_sha)=64 AND content_sha NOT GLOB '*[^0-9a-f]*'),
 generation INTEGER NOT NULL CHECK(generation>=1),
 claimed_at TEXT NOT NULL CHECK(length(claimed_at)=24)
) STRICT;
