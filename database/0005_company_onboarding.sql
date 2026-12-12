-- Company onboarding: registry, research tasks, source approvals and audit.
-- Additive only (IF NOT EXISTS). The 521 benchmark listings are seeded by 0006 and never changed here.
-- Nothing is collected until a source approval (onboarding_entitlements) exists for a capability.

CREATE TABLE IF NOT EXISTS onboarding_state (
  singleton INTEGER PRIMARY KEY CHECK (singleton = 1),
  generation INTEGER NOT NULL CHECK (generation >= 0),
  last_transaction TEXT,
  registry_digest TEXT NOT NULL,
  baseline_digest TEXT NOT NULL,
  updated_at TEXT NOT NULL
);

-- Frozen 521-listing benchmark (500 inventory + 21 grid), used for duplicate checks only.
CREATE TABLE IF NOT EXISTS onboarding_baseline (
  id TEXT PRIMARY KEY,
  name TEXT NOT NULL,
  name_key TEXT NOT NULL,
  mic TEXT,
  symbol_key TEXT,
  isin TEXT,
  sector TEXT
);
CREATE INDEX IF NOT EXISTS onboarding_baseline_name ON onboarding_baseline(name_key);
CREATE INDEX IF NOT EXISTS onboarding_baseline_venue ON onboarding_baseline(mic, symbol_key);
CREATE INDEX IF NOT EXISTS onboarding_baseline_isin ON onboarding_baseline(isin);

CREATE TABLE IF NOT EXISTS onboarding_companies (
  id TEXT PRIMARY KEY,                       -- listing:MIC:SYMBOL or entity:CC:REGNO
  kind TEXT NOT NULL CHECK (kind IN ('listed', 'unlisted')),
  name TEXT NOT NULL,
  name_key TEXT NOT NULL,
  entity_id TEXT NOT NULL,
  security_id TEXT,
  mic TEXT,
  symbol TEXT,
  symbol_key TEXT,
  isin TEXT,
  country TEXT,
  registration_number TEXT,
  sector TEXT NOT NULL,
  venue TEXT,
  source_url TEXT NOT NULL,
  status TEXT NOT NULL CHECK (status IN ('admitted', 'enabled', 'paused')),
  admitted_generation INTEGER NOT NULL,
  admitted_by TEXT NOT NULL,
  admitted_at TEXT NOT NULL,
  enabled_by TEXT,
  enabled_at TEXT,
  updated_at TEXT NOT NULL
);
CREATE UNIQUE INDEX IF NOT EXISTS onboarding_companies_isin ON onboarding_companies(isin) WHERE isin IS NOT NULL;
CREATE UNIQUE INDEX IF NOT EXISTS onboarding_companies_venue ON onboarding_companies(mic, symbol_key) WHERE mic IS NOT NULL;
CREATE INDEX IF NOT EXISTS onboarding_companies_entity ON onboarding_companies(entity_id);
CREATE INDEX IF NOT EXISTS onboarding_companies_name ON onboarding_companies(name_key);

CREATE TABLE IF NOT EXISTS onboarding_tasks (
  id TEXT PRIMARY KEY,                       -- sha256 of [company_id, capability]
  company_id TEXT NOT NULL REFERENCES onboarding_companies(id),
  capability TEXT NOT NULL,
  scope TEXT NOT NULL CHECK (scope IN ('listing', 'issuer', 'security')),
  phase TEXT NOT NULL CHECK (phase IN ('backfill', 'refresh', 'not_applicable')),
  status TEXT NOT NULL CHECK (status IN ('not_applicable', 'await_entitlement', 'due', 'running', 'retry_wait', 'rights_revoked')),
  attempts INTEGER NOT NULL DEFAULT 0,
  last_attempt TEXT,
  last_success TEXT,
  next_eligible TEXT,
  lease_run TEXT,
  lease_until TEXT,
  watermark TEXT,
  reason TEXT,
  UNIQUE (company_id, capability)
);
CREATE INDEX IF NOT EXISTS onboarding_tasks_due ON onboarding_tasks(capability, status, next_eligible);

-- Owner-approved source per capability. Empty = nothing is collected.
CREATE TABLE IF NOT EXISTS onboarding_entitlements (
  capability TEXT PRIMARY KEY,
  source_id TEXT NOT NULL,
  adapter_id TEXT NOT NULL,
  collection_allowed INTEGER NOT NULL CHECK (collection_allowed IN (0, 1)),
  retention_allowed INTEGER NOT NULL CHECK (retention_allowed IN (0, 1)),
  approved_by TEXT NOT NULL,
  approved_at TEXT NOT NULL,
  note TEXT
);

-- Every change, with who made it (Cloudflare Access identity) and the generation it produced.
CREATE TABLE IF NOT EXISTS onboarding_audit (
  seq INTEGER PRIMARY KEY AUTOINCREMENT,
  transaction_id TEXT NOT NULL UNIQUE,
  action TEXT NOT NULL,
  subject TEXT,
  actor TEXT NOT NULL,
  generation INTEGER NOT NULL,
  request_digest TEXT NOT NULL,
  at TEXT NOT NULL
);

-- Collector results per task; one row per (run, task).
CREATE TABLE IF NOT EXISTS onboarding_receipts (
  run_id TEXT NOT NULL,
  task_id TEXT NOT NULL REFERENCES onboarding_tasks(id),
  collector TEXT NOT NULL,
  status TEXT NOT NULL CHECK (status IN ('completed', 'failed', 'no_change')),
  records INTEGER,
  from_date TEXT,
  through_date TEXT,
  result_digest TEXT,
  at TEXT NOT NULL,
  PRIMARY KEY (run_id, task_id)
);
