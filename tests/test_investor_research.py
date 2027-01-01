"""Synthetic only. No private investors, citations or research are needed."""
import copy
from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
from investor_research import review


class InvestorResearchTests(unittest.TestCase):
    def setUp(self):
        self.row = dict(id="INV001", name="Sølv group", country="NO")
        self.roster = dict(schemaVersion=1, investors=[self.row])
        self.intake = dict(self.row, vehicle_candidates=["Fjell Å AS"], status="unverified",
                           collection_enabled=False)
        self.registry = dict(version=1, investors=[self.intake])
        self.source = dict(id="INV001", candidate="Fjell Å AS", role="manager", date="2025-12-31",
                           title="Fjell – annual report", url="https://example.org/doc.pdf?VersionId=Ab-1_2#page=3",
                           hold=None, next="Check the mandate.")
        self.sidecar = dict(version=1, evidence=[self.source])

    def check(self):
        return review(registry=self.registry, roster=self.roster, sidecar=self.sidecar, as_of="2026-01-10")

    def test_independent_queues_and_no_public_output(self):
        before = copy.deepcopy((self.registry, self.roster, self.sidecar))
        result = self.check()
        self.assertEqual(result["counts"], dict(groups=1, withSources=1, citations=1, withoutVehicle=0, dated=1))
        case, = result["cases"]
        self.assertTrue(result["privateReviewOnly"])
        self.assertFalse(result["publicationEligible"] or case["collectionEnabled"] or case["publicationEligible"])
        self.assertEqual(case["holds"], ["unknown_rights"])
        self.assertEqual(case["rights"], "unknown")
        self.assertIn(self.source["next"], case["next"])
        case["evidence"][0]["title"] = "Different"
        case["candidates"].clear()
        self.assertEqual(before, (self.registry, self.roster, self.sidecar))

    def test_every_group_including_private_addition_and_missing_vehicle(self):
        for n in range(2, 32):
            row = dict(self.row, id="INV%03d" % n, name="Example %d" % n)
            self.registry["investors"].append(dict(self.intake, **row, vehicle_candidates=[]))
            if n <= 30:
                self.roster["investors"].append(row)
        result = self.check()
        self.assertEqual(result["counts"]["groups"], 31)
        self.assertEqual(result["counts"]["withoutVehicle"], 30)
        self.assertEqual(result["cases"][-1]["holds"], ["not_in_public_roster", "no_vehicle", "missing_source"])
        self.assertTrue(all(c["next"] and c["holds"] for c in result["cases"]))

    def test_role_never_becomes_personal_ownership(self):
        for role in ("family", "vehicle", "manager", "fund", "owner", "foundation", "historical"):
            self.source["role"] = role
            case, = self.check()["cases"]
            self.assertEqual(case["evidence"][0]["role"], role)
            self.assertNotIn("positions", case)
            self.assertFalse(case["publicationEligible"])

    def test_hold_without_date_or_group_link(self):
        self.source.update(date=None, candidate=None, role="unresolved", hold="No mandate.")
        case, = self.check()["cases"]
        self.assertEqual(case["holds"], ["undated", "unresolved_role", "source_hold", "unknown_rights"])
        self.assertIsNone(case["evidence"][0]["date"])

    def test_duplicate_id_document_and_identity_conflicts(self):
        for rows in (self.registry["investors"], self.roster["investors"]):
            rows.append(rows[0])
            with self.assertRaises(ValueError):
                self.check()
            rows.pop()
        self.sidecar["evidence"].append(dict(self.source, url=self.source["url"][:-1]+"8"))
        with self.assertRaises(ValueError):
            self.check()
        self.sidecar["evidence"].pop()
        for row, changes in ((self.row, dict(name="Another", country="DK", id="INV111")),
                             (self.intake, dict(vehicle_candidates=["AS", "as"], collection_enabled=True,
                                                status="active")),
                             (self.source, dict(id="INV999", date="2025-02-29", candidate="Other", role="investor",
                                                title=" ", next="", rights="licensed"))):
            for k, v in changes.items():
                before = row.copy()
                row[k] = v
                with self.subTest(key=k), self.assertRaises(ValueError):
                    self.check()
                row.clear()
                row.update(before)

    def test_dates_and_links(self):
        self.source["date"] = "2026-01-11"
        with self.assertRaises(ValueError):
            self.check()
        self.source["date"] = "2026-01-10"
        for url in ("http://example.org/x", "https://localhost/x", "https://x@example.org/",
                    "https://example.org/doc?api_key=value", "https://example.org/\\x",
                    "https://example.org/#page=unknown", "https://example.org/%0d"):
            self.source["url"] = url
            with self.subTest(url=url), self.assertRaises(ValueError):
                self.check()
