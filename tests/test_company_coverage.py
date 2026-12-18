import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
from company_coverage import reconcile


class Coverage(unittest.TestCase):
    def setUp(self):
        self.snapshot = dict(generation=1, baseline=dict(count=2),
            added=[dict(id="u",status="enabled",kind="unlisted"),
                   dict(id="l",status="enabled",kind="listed"),
                   dict(id="disabled",status="disabled",kind="listed")],
            links=[dict(registry="u",existing="original")])
        self.records = [dict(id="A",name="Share A"),dict(id="B",name="Share B")]
        self.groups = [dict(anchor="A",alias="B",names=["Share A","Share B"])]
        self.watch = [dict(ticker="A"),dict(ticker="C",onboarding="l")]
        self.profiles = [dict(id="original"),dict(id="independent")]

    def result(self):
        return reconcile(self.snapshot,self.watch,self.profiles,self.records,self.groups)

    def test_shared_classes_legacy_profiles_and_active_only(self):
        self.assertEqual(self.result(), dict(schema=1,generation=1,listed=2,unlisted=2,total=4))
        self.snapshot["added"].append(dict(id="new",status="enabled",kind="unlisted"))
        self.profiles.append(dict(id="p",onboarding="new"))
        self.assertEqual(self.result()["total"],5)

    def test_bad_links_never_become_extra_companies(self):
        self.snapshot["links"][0]["existing"]="missing"
        with self.assertRaises(ValueError):
            self.result()

    def test_share_class_change_needs_review(self):
        self.records[1]["name"]="Different business"
        with self.assertRaises(ValueError):
            self.result()


    def transition_fixture(self):
        row = dict(ticker="D", isin="GB00BN49H029", previousTicker="A",
                   previousIsin="DK0061412772", effectiveDate="2026-11-05",
                   historyPolicy="separate_predecessor_security",
                   corporateActionSource="https://example.org/action")
        self.groups = []
        self.watch[0] = row.copy()
        return row

    def test_reviewed_successor_preserves_count(self):
        row = self.transition_fixture()
        result = reconcile(self.snapshot,self.watch,self.profiles,self.records,self.groups,
                           reviewed_transitions=[row])
        self.assertEqual(result["total"],5)
        self.assertEqual(self.records[0]["id"],"A")

    def test_unreviewed_successor_rejected(self):
        self.transition_fixture()
        with self.assertRaises(ValueError):
            self.result()

    def test_successor_evidence_mismatch_rejected(self):
        row = self.transition_fixture()
        self.watch[0]["isin"] = "different"
        with self.assertRaises(ValueError):
            reconcile(self.snapshot,self.watch,self.profiles,self.records,self.groups,
                      reviewed_transitions=[row])
