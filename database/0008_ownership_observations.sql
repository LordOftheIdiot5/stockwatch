-- Additive, source-qualified ownership observations. Apply only after separate
-- owner approval, schema inventory/backup and isolated acceptance.
-- Registered nominee positions are not automatically beneficial ownership.
CREATE TABLE IF NOT EXISTS ownership_observations (
    observation_id TEXT PRIMARY KEY,
    issuer_id TEXT NOT NULL,
    issuer_listing_id TEXT,
    share_class_id TEXT,
    holder_entity_id TEXT,
    holder_lei TEXT,
    holder_registration_country TEXT,
    holder_registration_number TEXT,
    holder_name TEXT NOT NULL CHECK(length(holder_name) BETWEEN 1 AND 240),
    holder_role TEXT NOT NULL CHECK(holder_role IN (
        'direct_registered','indirect','nominee_custodian','beneficial_owner',
        'associated_entity','unknown'
    )),
    shares REAL CHECK(shares IS NULL OR shares >= 0),
    ownership_percent REAL CHECK(ownership_percent IS NULL OR (ownership_percent >= 0 AND ownership_percent <= 100)),
    denominator_shares REAL CHECK(denominator_shares IS NULL OR denominator_shares > 0),
    currency TEXT,
    as_of_date TEXT NOT NULL,
    published_at TEXT,
    source_id TEXT NOT NULL,
    source_url TEXT NOT NULL CHECK(substr(source_url,1,8)='https://'),
    source_record_id TEXT,
    confidence TEXT NOT NULL CHECK(confidence IN ('verified_primary','corroborated','provisional','unverified')),
    rights_policy_id TEXT NOT NULL,
    collected_at TEXT NOT NULL,
    supersedes_observation_id TEXT REFERENCES ownership_observations(observation_id),
    CHECK(shares IS NOT NULL OR ownership_percent IS NOT NULL)
);
CREATE INDEX IF NOT EXISTS ownership_by_issuer_date
    ON ownership_observations(issuer_id,as_of_date DESC,holder_entity_id);
CREATE INDEX IF NOT EXISTS ownership_by_holder_date
    ON ownership_observations(holder_entity_id,as_of_date DESC,issuer_id);
CREATE INDEX IF NOT EXISTS ownership_by_source_record
    ON ownership_observations(source_id,source_record_id);
CREATE INDEX IF NOT EXISTS ownership_by_share_class_date
    ON ownership_observations(share_class_id,as_of_date DESC);
