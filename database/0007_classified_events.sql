-- Additive structured event persistence. Apply only after separate owner approval,
-- backup/schema identity verification and isolated acceptance.
-- Existing news_items remains the source metadata record; event rows reference it.
CREATE TABLE IF NOT EXISTS classified_events (
    event_id TEXT PRIMARY KEY,
    news_item_id TEXT NOT NULL REFERENCES news_items(id) ON DELETE CASCADE,
    ticker TEXT NOT NULL,
    event_type TEXT NOT NULL CHECK(event_type IN (
        'accelerated_bookbuild','major_holding_notification','major_holder_exit','block_sale','placement',
        'pdmr_trade','pdmr_associated_entity_trade','bond_at1','bond_t2',
        'disclosure_correction','analyst_rating_revision','analyst_target_revision'
    )),
    classifier_version INTEGER NOT NULL CHECK(classifier_version > 0),
    evidence_basis TEXT NOT NULL CHECK(length(evidence_basis) BETWEEN 1 AND 500),
    lifecycle_status TEXT NOT NULL DEFAULT 'observed'
        CHECK(lifecycle_status IN ('observed','identity_matched','classified','corroborated','updated','corrected','closed')),
    corrects_news_item_id TEXT REFERENCES news_items(id),
    classified_at TEXT NOT NULL,
    UNIQUE(news_item_id,event_type,classifier_version)
);
CREATE INDEX IF NOT EXISTS classified_events_by_ticker_time
    ON classified_events(ticker,classified_at DESC,event_type);
CREATE INDEX IF NOT EXISTS classified_events_by_type_time
    ON classified_events(event_type,classified_at DESC,ticker);
CREATE INDEX IF NOT EXISTS classified_events_by_news_item
    ON classified_events(news_item_id);
