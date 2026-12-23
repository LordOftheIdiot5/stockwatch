-- Review only; no production migration approval. Metadata only.
CREATE TABLE IF NOT EXISTS news_history_sources (sha TEXT PRIMARY KEY,url TEXT NOT NULL UNIQUE CHECK(substr(url,1,8)='https://'));
CREATE TABLE IF NOT EXISTS news_history_observations (sha TEXT NOT NULL REFERENCES news_history_sources(sha), archive TEXT NOT NULL, month TEXT NOT NULL, ordinal INTEGER NOT NULL, record_sha TEXT NOT NULL, ticker TEXT, record TEXT NOT NULL, PRIMARY KEY(sha,archive,month,ordinal,record_sha));
CREATE INDEX IF NOT EXISTS news_history_ticker_month ON news_history_observations(ticker,month);

CREATE TABLE IF NOT EXISTS news_history_identity (ticker TEXT NOT NULL, name TEXT NOT NULL, generation INTEGER NOT NULL, payload_hash TEXT NOT NULL, company_id TEXT, status TEXT NOT NULL, PRIMARY KEY(ticker,name,generation,payload_hash));
CREATE INDEX IF NOT EXISTS news_history_company ON news_history_identity(company_id,generation,payload_hash);
