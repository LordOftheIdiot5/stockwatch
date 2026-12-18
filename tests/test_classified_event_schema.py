"""Offline SQLite acceptance for additive classified-event persistence migration."""
import sqlite3
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
CORE = (ROOT / "database/0001_core.sql").read_text(encoding="utf-8")
ONBOARDING = (ROOT / "database/0005_company_onboarding.sql").read_text(encoding="utf-8")
BASELINE = (ROOT / "database/0006_onboarding_baseline.sql").read_text(encoding="utf-8")
MIGRATION = (ROOT / "database/0007_classified_events.sql").read_text(encoding="utf-8")


class ClassifiedEventSchema(unittest.TestCase):
    def setUp(self):
        self.db = sqlite3.connect(":memory:")
        self.db.execute("PRAGMA foreign_keys=ON")
        self.addCleanup(self.db.close)
        self.db.executescript(CORE)
        self.db.executescript(ONBOARDING)
        self.db.executescript(BASELINE)
        self.db.executescript(MIGRATION)

    def add_news(self, ident="news-1"):
        self.db.execute(
            """INSERT INTO news_items
            (id,ticker,company_name,kind,headline,original_url,published_at,recorded_at,source_match)
            VALUES(?, 'INSTA.OL','Instabank','disclosure','Instabank block sale',
                   'https://issuer.example/news','2026-12-16T16:30:00Z',
                   '2026-12-16T16:31:00Z','issuer_code')""",
            (ident,),
        )

    def add_event(self, event_id="news-1:block_sale", news_id="news-1"):
        self.db.execute(
            """INSERT INTO classified_events
            (event_id,news_item_id,ticker,event_type,classifier_version,evidence_basis,classified_at)
            VALUES(?,?,'INSTA.OL','block_sale',1,'headline phrase: block sale','2026-12-16T16:31:00Z')
            ON CONFLICT(event_id) DO NOTHING""",
            (event_id, news_id),
        )

    def test_migration_is_additive_and_repeatable(self):
        self.db.executescript(MIGRATION)
        tables = {r[0] for r in self.db.execute("SELECT name FROM sqlite_master WHERE type='table'")}
        self.assertIn("news_items", tables)
        self.assertIn("corporate_events", tables)
        self.assertIn("classified_events", tables)
        self.assertIn("onboarding_companies", tables)
        self.assertEqual(self.db.execute("SELECT COUNT(*) FROM onboarding_baseline").fetchone()[0], 521)
        self.assertEqual(self.db.execute("SELECT COUNT(*) FROM news_items").fetchone()[0], 0)

    def test_event_links_to_existing_news_and_replay_is_idempotent(self):
        self.add_news()
        self.add_event()
        self.add_event()
        self.assertEqual(self.db.execute("SELECT COUNT(*) FROM classified_events").fetchone()[0], 1)
        row = self.db.execute("SELECT news_item_id,event_type,lifecycle_status FROM classified_events").fetchone()
        self.assertEqual(row, ("news-1", "block_sale", "observed"))

    def test_rejects_unknown_event_type(self):
        self.add_news()
        with self.assertRaises(sqlite3.IntegrityError):
            self.db.execute(
                """INSERT INTO classified_events
                (event_id,news_item_id,ticker,event_type,classifier_version,evidence_basis,classified_at)
                VALUES('e','news-1','INSTA.OL','unverified_claim',1,'headline','2026-12-16T16:31:00Z')"""
            )

    def test_foreign_key_prevents_orphan_event(self):
        with self.assertRaises(sqlite3.IntegrityError):
            self.add_event(news_id="missing-news")

    def test_correction_reference_must_point_to_existing_news(self):
        self.add_news("original")
        self.add_news("correction")
        self.db.execute(
            """INSERT INTO classified_events
            (event_id,news_item_id,ticker,event_type,classifier_version,evidence_basis,
             corrects_news_item_id,classified_at)
            VALUES('correction:block_sale','correction','INSTA.OL','block_sale',1,
                   'headline phrase: correction','original','2026-12-17T09:00:00Z')"""
        )
        self.assertEqual(self.db.execute(
            "SELECT corrects_news_item_id FROM classified_events"
        ).fetchone()[0], "original")


if __name__ == "__main__":
    unittest.main()
