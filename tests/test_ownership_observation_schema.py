"""Offline SQLite tests for source-qualified ownership observations."""
import sqlite3
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
CORE = (ROOT / "database/0001_core.sql").read_text(encoding="utf-8")
ONBOARDING = (ROOT / "database/0005_company_onboarding.sql").read_text(encoding="utf-8")
BASELINE = (ROOT / "database/0006_onboarding_baseline.sql").read_text(encoding="utf-8")
ONBOARDING = (ROOT / "database/0005_company_onboarding.sql").read_text(encoding="utf-8")
BASELINE = (ROOT / "database/0006_onboarding_baseline.sql").read_text(encoding="utf-8")
EVENTS = (ROOT / "database/0007_classified_events.sql").read_text(encoding="utf-8")
OWNERSHIP = (ROOT / "database/0008_ownership_observations.sql").read_text(encoding="utf-8")


class OwnershipObservationSchema(unittest.TestCase):
    def setUp(self):
        self.db = sqlite3.connect(":memory:")
        self.db.execute("PRAGMA foreign_keys=ON")
        self.addCleanup(self.db.close)
        self.db.executescript(CORE)
        self.db.executescript(ONBOARDING)
        self.db.executescript(BASELINE)
        self.db.executescript(ONBOARDING)
        self.db.executescript(BASELINE)
        self.db.executescript(EVENTS)
        self.db.executescript(OWNERSHIP)
        self.assertEqual(self.db.execute("SELECT COUNT(*) FROM onboarding_baseline").fetchone()[0], 521)

    def insert(self, **overrides):
        row = {
            "observation_id": "obs-1", "issuer_id": "INSTA.OL", "issuer_listing_id": "listing:XOSL:INSTA",
            "share_class_id": "security:NO0010762792", "holder_entity_id": "entity:NO:910548352",
            "holder_lei": "5493003K0TBHWGDDY041", "holder_registration_country": "NO",
            "holder_registration_number": "910548352", "holder_name": "Example Holding AS",
            "holder_role": "direct_registered", "shares": 1000000, "ownership_percent": 2.0,
            "denominator_shares": 50000000, "currency": "NOK", "as_of_date": "2026-12-17",
            "published_at": "2026-12-18T08:00:00Z", "source_id": "issuer-register",
            "source_url": "https://issuer.example/shareholders", "source_record_id": "register-2026-12-17",
            "confidence": "verified_primary", "rights_policy_id": "public-register-terms",
            "collected_at": "2026-12-18T08:01:00Z", "supersedes_observation_id": None,
        }
        row.update(overrides)
        self.db.execute(
            """INSERT INTO ownership_observations VALUES (
            :observation_id,:issuer_id,:issuer_listing_id,:share_class_id,:holder_entity_id,
            :holder_lei,:holder_registration_country,:holder_registration_number,:holder_name,
            :holder_role,:shares,:ownership_percent,:denominator_shares,:currency,:as_of_date,
            :published_at,:source_id,:source_url,:source_record_id,:confidence,:rights_policy_id,
            :collected_at,:supersedes_observation_id)""", row
        )

    def test_primary_observation_roundtrips(self):
        self.insert()
        row = self.db.execute(
            "SELECT issuer_id,holder_entity_id,holder_role,shares,ownership_percent,as_of_date FROM ownership_observations"
        ).fetchone()
        self.assertEqual(row, ("INSTA.OL","entity:NO:910548352","direct_registered",1000000.0,2.0,"2026-12-17"))

    def test_nominee_is_not_promoted_to_beneficial_owner(self):
        self.insert(holder_role="nominee_custodian", holder_entity_id=None, holder_lei=None,
                    holder_registration_country=None, holder_registration_number=None,
                    holder_name="Nominee Custodian", shares=1000000, ownership_percent=None,
                    denominator_shares=None)
        self.assertEqual(self.db.execute("SELECT holder_role,ownership_percent FROM ownership_observations").fetchone(),
                         ("nominee_custodian",None))

    def test_unknown_and_provisional_values_are_explicit(self):
        self.insert(holder_role="unknown", holder_entity_id=None, holder_lei=None,
                    holder_registration_country=None, holder_registration_number=None,
                    holder_name="Unresolved holder", shares=None, ownership_percent=3.5,
                    denominator_shares=None, confidence="provisional")
        self.assertEqual(self.db.execute("SELECT holder_entity_id,confidence FROM ownership_observations").fetchone(),
                         (None,"provisional"))

    def test_rejects_invalid_percentage_role_and_non_https_source(self):
        for changes in ({"ownership_percent":101}, {"holder_role":"beneficial_guess"},
                        {"source_url":"http://issuer.example/register"}):
            with self.subTest(changes=changes):
                with self.assertRaises(sqlite3.IntegrityError):
                    self.insert(**changes)
                self.db.rollback()

    def test_observation_versions_can_supersede_without_overwrite(self):
        self.insert()
        self.insert(observation_id="obs-2",shares=1200000,ownership_percent=2.4,
                    as_of_date="2026-12-18",supersedes_observation_id="obs-1")
        self.assertEqual(self.db.execute("SELECT COUNT(*) FROM ownership_observations").fetchone()[0],2)


if __name__ == "__main__":
    unittest.main()
