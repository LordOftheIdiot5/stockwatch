import copy
import json
import sys
import unittest
from pathlib import Path
ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
from securities_lifecycle_composed import review_composed

class ComposedLifecycle(unittest.TestCase):
    def setUp(self):
        read = lambda p: json.loads((ROOT / p).read_text())
        self.original = read("data/listing-coverage-v1.json")["records"]
        self.expansion = read("data/grid-listing-expansion-v1.json")["records"]
        self.overlay = read("data/oslo-source-identities-n59c.json")
        base = "docs/research/snapshots/"
        self.packets = [read(base+p) for p in (
            "securities-lifecycle-pilot-2026-12-10.json",
            "securities-splits-review-2026-12-10.json",
            "securities-other-actions-2026-12-10.json")]
        self.supplement = read(base+"securities-lifecycle-supplement-r2-2026-12-10.json")
    def run_review(self, k="2026-12-10"):
        return review_composed(self.original,self.expansion,self.overlay,*self.packets,self.supplement,
                               valuation_day="2026-12-10",knowledge_day=k)
    def event(self, prefix):
        return next(e for p in self.packets for e in p["events"] if e["id"].startswith(prefix))
    def test_composed_scope(self):
        result=self.run_review()
        self.assertEqual((result["benchmarkListings"],result["parentEventCount"],len(result["supplement"]["events"])),(521,12,10))
        self.assertNotIn("reviewedEvents",result)
        for doc in (result,result["supplement"]):
            self.assertFalse(any(doc[k] for k in ("collectionAuthorized","priceAdjustmentAuthorized","productionAuthorized")))
    def test_parent_delisting_mutation(self):
        self.event("akva-")["finalDelistingDate"]="2026-12-09"
        with self.assertRaisesRegex(ValueError,"unreviewed evidence revision"):self.run_review()
    def test_parent_ratio_mutation(self):
        self.event("energeia-")["unitsOld"]=1
        with self.assertRaisesRegex(ValueError,"unreviewed evidence revision"):self.run_review()
    def test_uncovered_identity_substitution(self):
        e=self.event("roche-")
        e["id"]="unreviewed-substitute"
        e["listingId"]="unreviewed:unique"
        with self.assertRaisesRegex(ValueError,"unreviewed evidence revision"):self.run_review()
    def test_dual_isin_conflict(self):
        e=self.event("energeia-")
        e["isin"]=e["successorIsin"]
        e["successorIsin"]=e["predecessorIsin"]
        with self.assertRaisesRegex(ValueError,"unreviewed evidence revision"):self.run_review()
    def test_cohort_swap(self):
        self.original[0],self.expansion[0]=self.expansion[0],self.original[0]
        with self.assertRaisesRegex(ValueError,"frozen benchmark"):self.run_review()
    def test_overlay_provenance(self):
        next(x for x in self.overlay["records"] if x["listingId"]=="registry:XOSL:BBG00Z5NB325")["currency"]="USD"
        with self.assertRaisesRegex(ValueError,"overlay identity"):self.run_review()
    def test_supplement_mutation(self):
        self.supplement["events"][0]["facts"]["receiptTimestamp"]="2026-12-08T08:28:06+01:00"
        with self.assertRaisesRegex(ValueError,"unreviewed supplement revision"):self.run_review()
    def test_cutoff(self):
        r=self.run_review("2026-12-09")
        self.assertEqual(r["supplement"]["events"],[])
        self.assertEqual(r["supplement"]["sources"],{})
    def test_order_and_nonmutation(self):
        before=copy.deepcopy((self.original,self.expansion,self.overlay,self.packets,self.supplement))
        expected=self.run_review()
        self.assertEqual((self.original,self.expansion,self.overlay,self.packets,self.supplement),before)
        for p in self.packets:p["events"].reverse()
        self.assertEqual(self.run_review(),expected)
