-- Review-only additive DDL; execute only after exact owner approval and compatible deployments.
CREATE TABLE nordl_port_source_checks_v1 (
 content_sha TEXT NOT NULL CHECK(length(content_sha)=64 AND content_sha NOT GLOB '*[^0-9a-f]*'),
 generation INTEGER NOT NULL CHECK(generation>=1),
 checked_at TEXT NOT NULL CHECK(length(checked_at)=24),
 receipt_json TEXT NOT NULL CHECK(length(receipt_json)<=2048 AND json_valid(receipt_json)),
 PRIMARY KEY(content_sha,generation,checked_at),
 CHECK(json_extract(receipt_json,'$.contentSha') IS content_sha),
 CHECK(json_extract(receipt_json,'$.generation') IS generation),
 CHECK(json_extract(receipt_json,'$.checkedAt') IS checked_at)
) STRICT;

CREATE TABLE nordl_port_check_attempts_v1 (
 scheduled_at TEXT PRIMARY KEY NOT NULL CHECK(length(scheduled_at)=24),
 content_sha TEXT NOT NULL CHECK(length(content_sha)=64 AND content_sha NOT GLOB '*[^0-9a-f]*'),
 generation INTEGER NOT NULL CHECK(generation>=1),
 claimed_at TEXT NOT NULL CHECK(length(claimed_at)=24)
) STRICT;
