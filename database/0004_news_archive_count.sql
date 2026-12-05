-- M00: single-row exact counter, not a per-request full table scan.
-- Apply once to the existing database after daily quota recovery.
-- Existing ingestion uses INSERT ... ON CONFLICT DO UPDATE, not REPLACE.
CREATE TABLE IF NOT EXISTS news_archive_count (
    singleton INTEGER PRIMARY KEY CHECK(singleton=1),
    articles INTEGER NOT NULL CHECK(articles>=0)
);
INSERT INTO news_archive_count(singleton,articles)
SELECT 1,(SELECT COUNT(*) FROM news_items)
WHERE NOT EXISTS (SELECT 1 FROM news_archive_count WHERE singleton=1);
CREATE TRIGGER IF NOT EXISTS news_archive_count_insert
AFTER INSERT ON news_items
BEGIN
    UPDATE news_archive_count SET articles=articles+1 WHERE singleton=1;
END;
CREATE TRIGGER IF NOT EXISTS news_archive_count_delete
AFTER DELETE ON news_items
BEGIN
    UPDATE news_archive_count SET articles=articles-1 WHERE singleton=1;
END;
