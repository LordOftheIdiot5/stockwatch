import copy,json,sys,unittest
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/"scripts"))
from securities_lifecycle_packet import review_all

class FullLifecyclePacket(unittest.TestCase):
    def setUp(self):
        read=lambda p:json.loads((ROOT/p).read_text())
        self.original=read("data/listing-coverage-v1.json")["records"]
        self.expansion=read("data/grid-listing-expansion-v1.json")["records"]
        self.overlay=read("data/oslo-source-identities-n59c.json")
        base="docs/research/snapshots/"
        self.packets=[read(base+p) for p in ("securities-lifecycle-pilot-2026-12-10.json","securities-splits-review-2026-12-10.json","securities-other-actions-2026-12-10.json")]
    def run_review(self,v="2026-12-10",k="2026-12-10"):
        return review_all(self.original,self.expansion,self.overlay,*self.packets,valuation_day=v,knowledge_day=k)
    def rows(self,*a,**kw):
        return {x["listingId"]:x for x in self.run_review(*a,**kw)["reviewedEvents"]}
    def test_full_scope_and_exact_cohort(self):
        r=self.run_review()
        self.assertEqual(r["benchmarkListings"],521)
        self.assertEqual(len(r["reviewedEvents"]),12)
        self.assertEqual(sum(x["preEventRawPriceFactor"] is not None for x in r["reviewedEvents"]),4)
        self.assertTrue(all(not x["collectionAuthorized"] and not x["priceAdjustmentAuthorized"] for x in r["reviewedEvents"]))
        # Even a unique replacement outside the 12-case packet changes the cohort.
        self.original[0]["id"]="unreviewed:substitute"
        with self.assertRaisesRegex(ValueError,"frozen benchmark"):self.run_review()
    def test_martela_conversion_and_issues_never_split(self):
        key="registry:XHEL:BBG000LXHPB7"
        self.assertEqual(self.rows("2026-10-11")[key]["actionState"],"unknown")
        x=self.rows("2026-10-12")[key]
        self.assertEqual(x["actionState"],"class-combination-effective-review")
        self.assertEqual(x["details"]["registeredTotalShares"],20698114)
        self.assertIsNone(x["details"]["tradingEffectiveSession"])
        self.assertIsNone(x["preEventRawPriceFactor"])
    def test_lumi_name_change_not_segment_date(self):
        key="registry:XOSL:BBG00Z5NB325"
        self.assertEqual(self.rows("2026-05-17")[key]["actionState"],"unknown")
        x=self.rows("2026-05-18")[key]
        self.assertEqual(x["details"]["newName"],"Lumi Education Group AS")
        self.assertIsNone(x["details"]["segmentTransferDate"])
        self.assertIsNone(x["preEventRawPriceFactor"])
    def test_proposals_stay_pending_after_meeting(self):
        for key,ratio in (("KOEI",10),("KODT",40),("KODT2",40)):
            x=self.rows("2027-01-01","2027-01-01")["grid:XZAG:"+key]
            self.assertEqual(x["actionState"],"proposed-as-reviewed")
            self.assertEqual(x["details"]["proposedUnitsNew"],ratio)
            self.assertIsNone(x["details"]["tradingEffectiveSession"])
            self.assertIsNone(x["details"]["postActionIsin"])
            self.assertIsNone(x["preEventRawPriceFactor"])
        self.assertNotEqual(self.rows()["grid:XZAG:KODT"]["details"]["shareClass"],self.rows()["grid:XZAG:KODT2"]["details"]["shareClass"])
    def test_review_cutoff_no_leak(self):
        for x in self.rows(k="2026-12-09").values():
            self.assertIsNone(x["eventId"])
            self.assertIsNone(x["source"])
            self.assertIsNone(x["preEventRawPriceFactor"])
            self.assertEqual(x["actionState"],"unknown")
    def test_exact_evidence_hashes_and_order(self):
        before=copy.deepcopy((self.original,self.expansion,self.overlay,self.packets))
        r=self.run_review()
        self.assertEqual((self.original,self.expansion,self.overlay,self.packets),before)
        for p in self.packets:p["events"].reverse()
        self.assertEqual(self.run_review(),r)
        for i,field,value in ((0,"publishedDate","2026-01-01"),(1,"unitsNew",2),(2,"tradingEffectiveSession","2026-12-11")):
            saved=copy.deepcopy(self.packets)
            self.packets[i]["events"][0][field]=value
            with self.assertRaisesRegex(ValueError,"unreviewed evidence revision"):self.run_review()
            self.packets=saved
    def test_overlay_conflict(self):
        for x in self.overlay["records"]:
            if x["listingId"]=="registry:XOSL:BBG00Z5NB325":x["mic"]="XOSL"
        with self.assertRaisesRegex(ValueError,"Lumi overlay"):self.run_review()

    def test_cohort_swap_rejected(self):
        self.original[0],self.expansion[0]=self.expansion[0],self.original[0]
        with self.assertRaisesRegex(ValueError,"frozen benchmark"):self.run_review()
    def test_overlay_currency_and_source_rejected(self):
        for key in ("registry:XOSL:BBG00Z5NB325","registry:XOSL:BBG01BYCXZY9"):
            for field,value in (("currency","USD"),("source","https://live.euronext.com/invalid"),("symbol","WRONG")):
                saved=copy.deepcopy(self.overlay)
                next(x for x in self.overlay["records"] if x["listingId"]==key)[field]=value
                with self.assertRaisesRegex(ValueError,"overlay identity"):self.run_review()
                self.overlay=saved
