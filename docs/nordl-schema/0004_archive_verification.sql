-- CF01l candidate private metadata index. No production migration authorized.
CREATE TABLE IF NOT EXISTS nordl_archive_verification_runs (
 receipt_sha TEXT PRIMARY KEY CHECK(length(receipt_sha)=64),
 run_id TEXT NOT NULL, attempt TEXT NOT NULL, revision TEXT NOT NULL CHECK(length(revision)=40),
 checked_at TEXT NOT NULL, object_key TEXT NOT NULL UNIQUE,
 verified_objects INTEGER NOT NULL CHECK(verified_objects>=0),
 verified_bytes INTEGER NOT NULL CHECK(verified_bytes>=0),
 created_objects INTEGER NOT NULL CHECK(created_objects>=0),
 reused_objects INTEGER NOT NULL CHECK(reused_objects>=0),
 CHECK(verified_objects=created_objects+reused_objects),
 UNIQUE(run_id,attempt)
);
CREATE TABLE IF NOT EXISTS nordl_archive_verification_datasets (
 receipt_sha TEXT NOT NULL REFERENCES nordl_archive_verification_runs(receipt_sha),
 dataset TEXT NOT NULL, partition_day TEXT NOT NULL DEFAULT '',
 status TEXT NOT NULL CHECK(status IN ('created','already_present','permission_pending','no_valid_observations')),
 verified_bytes INTEGER CHECK(verified_bytes>0),
 records INTEGER CHECK(records>=0),
 observations INTEGER CHECK(observations>=0),
 series INTEGER CHECK(series>=0),
 source_date TEXT, object_sha TEXT CHECK(object_sha IS NULL OR length(object_sha)=64),
 PRIMARY KEY(receipt_sha,dataset,partition_day),
 CHECK((status IN ('created','already_present') AND verified_bytes IS NOT NULL)
    OR (status IN ('permission_pending','no_valid_observations') AND dataset='scanner-observations' AND verified_bytes IS NULL))
);
CREATE INDEX IF NOT EXISTS nordl_archive_runs_by_date ON nordl_archive_verification_runs(checked_at DESC,receipt_sha);
CREATE INDEX IF NOT EXISTS nordl_archive_datasets_lookup ON nordl_archive_verification_datasets(dataset,receipt_sha);
