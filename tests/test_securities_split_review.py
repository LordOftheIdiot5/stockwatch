import copy,json,sys,unittest
from pathlib import Path
from fractions import Fraction
ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/"scripts"))
from securities_split_review import review_splits

class SplitReview(unittest.TestCase):
    def setUp(self):
        read=lambda p:json.loads((ROOT/p).read_text())
        self.original=read("data/listing-coverage-v1.json")["records"]
        self.expansion=read("data/grid-listing-expansion-v1.json")["records"]
        self.overlay=read("data/oslo-source-identities-n59c.json")
        self.packet=read("docs/research/snapshots/securities-splits-review-2026-12-10.json")
    def run_review(self,v="2026-12-10",k="2026-12-10"):
        return review_splits(self.original,self.expansion,self.overlay,self.packet,valuation_day=v,knowledge_day=k)
    def rows(self,*a,**kw):
        return {x["listingId"]:x for x in self.run_review(*a,**kw)["reviewedEvents"]}
    def test_exact_factors_synthetic_only(self):
        rows=self.rows()
        for key,raw,post in (("registry:XOSL:BBG01BYCXZY9",2,500),
                             ("registry:XSTO:BBG00MJLWLZ4",1,1000),
                             ("grid:XNAS:POWL",300,100),("grid:XKRX:010120",500,100)):
            x=rows[key]
            f=x["preEventRawPriceFactor"];q=x["preEventRawQuantityFactor"]
            self.assertEqual(Fraction(raw)*Fraction(f["numerator"],f["denominator"]),post)
            self.assertEqual(Fraction(f["numerator"],f["denominator"])*Fraction(q["numerator"],q["denominator"]),1)
            self.assertFalse(x["priceAdjustmentAuthorized"])
            self.assertFalse(x["collectionAuthorized"])
    def test_trading_not_legal_or_record_date(self):
        for key,before,after in (("registry:XOSL:BBG01BYCXZY9","2025-12-01","2025-12-02"),
                                 ("registry:XSTO:BBG00MJLWLZ4","2025-07-11","2025-07-14"),
                                 ("grid:XNAS:POWL","2026-04-02","2026-04-06"),
                                 ("grid:XKRX:010120","2026-04-10","2026-04-13")):
            self.assertIsNone(self.rows(before)[key]["preEventRawPriceFactor"])
            self.assertIsNotNone(self.rows(after)[key]["preEventRawPriceFactor"])
    def test_review_knowledge_gate(self):
        self.assertTrue(all(x["eventId"] is None and x["preEventRawPriceFactor"] is None for x in self.rows(k="2026-12-09").values()))
    def test_fractional_terms_not_price_factor(self):
        rows=self.rows()
        self.assertEqual(rows["registry:XOSL:BBG01BYCXZY9"]["fractionalTreatment"],"round-down-no-compensation")
        self.assertEqual(rows["registry:XSTO:BBG00MJLWLZ4"]["fractionalTreatment"],"extra-shares-for-divisibility")
    def test_exact_event_validation(self):
        original=copy.deepcopy(self.packet)
        for field,value in (("unitsOld",1),("firstAdjustedSession","2025-12-03"),("mic","XOSL"),("source","https://example.invalid"),("successorIsin","NO0012697715")):
            self.packet=copy.deepcopy(original);self.packet["events"][0][field]=value
            with self.assertRaises(ValueError):self.run_review()
        self.packet=original
        self.packet["events"][1]=self.packet["events"][0]
        with self.assertRaises(ValueError):self.run_review()
    def test_overlay_conflict_fails(self):
        for x in self.overlay["records"]:
            if x["listingId"]=="registry:XOSL:BBG01BYCXZY9":x["mic"]="XOSL"
        with self.assertRaises(ValueError):self.run_review()
    def test_benchmark_unchanged_and_order_independent(self):
        before=copy.deepcopy((self.original,self.expansion,self.overlay,self.packet))
        result=self.run_review()
        self.assertEqual(result["benchmarkListings"],521)
        self.assertEqual((self.original,self.expansion,self.overlay,self.packet),before)
        self.packet["events"].reverse()
        self.assertEqual(self.run_review(),result)
        self.original[0]=self.original[1]
        with self.assertRaises(ValueError):self.run_review()

    def test_direct_boundary_rejects_extra_evidence(self):
        self.packet["events"][0]["extra"]="unreviewed"
        with self.assertRaisesRegex(ValueError,"unreviewed evidence revision"):self.run_review()
    def test_direct_cohort_swap(self):
        self.original[0],self.expansion[0]=self.expansion[0],self.original[0]
        with self.assertRaisesRegex(ValueError,"frozen benchmark"):self.run_review()
