import copy,json,sys,unittest
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/"scripts"))
from securities_lifecycle_review import project

class LifecyclePilot(unittest.TestCase):
    def setUp(self):
        self.original=json.loads((ROOT/"data/listing-coverage-v1.json").read_text())["records"]
        self.expansion=json.loads((ROOT/"data/grid-listing-expansion-v1.json").read_text())["records"]
        self.packet=json.loads((ROOT/"docs/research/snapshots/securities-lifecycle-pilot-2026-12-10.json").read_text())
    def run_pilot(self,v="2026-12-10",k="2026-12-10",packet=None):
        return project(self.original,self.expansion,self.packet if packet is None else packet,valuation_day=v,knowledge_day=k)
    def rows(self,*args,**kwargs):
        return {x["listingId"]:x for x in self.run_pilot(*args,**kwargs)["reviewedEvents"]}
    def test_benchmark_and_no_mutation(self):
        before=copy.deepcopy((self.original,self.expansion,self.packet))
        result=self.run_pilot()
        self.assertEqual(result["benchmarkListings"],521)
        self.assertEqual(len(result["reviewedEvents"]),3)
        self.assertEqual((self.original,self.expansion,self.packet),before)
        self.assertTrue(all(not x["collectionAuthorized"] and not x["priceAdjustmentAuthorized"] for x in result["reviewedEvents"]))
    def test_akva_stays_suspended_not_delisted(self):
        key="registry:XOSL:BBG000QBN055"
        self.assertEqual(self.rows("2026-12-07")[key]["lifecycleState"],"unknown")
        for d in ("2026-12-08","2026-12-09","2026-12-10"):
            self.assertEqual(self.rows(d)[key]["lifecycleState"],"suspended")
        self.assertEqual(self.rows(k="2026-12-09")[key]["lifecycleState"],"unknown")
    def test_pending_redemption_is_not_suspension(self):
        x=self.rows()["registry:XHEL:BBG00MNZLFQ3"]
        self.assertEqual(x["actionState"],"pending-redemption")
        self.assertEqual(x["lifecycleState"],"unknown")
        self.assertIsNone(self.rows(k="2026-10-09")["registry:XHEL:BBG00MNZLFQ3"]["eventId"])
    def test_replacement_not_split_or_duplicate_listing(self):
        key="ref:XSWX:ROP"
        self.assertIsNone(self.rows("2026-03-16")[key]["successorIsin"])
        x=self.rows("2026-03-17")[key]
        self.assertEqual((x["predecessorIsin"],x["successorIsin"]),("CH0012032048","CH1499059983"))
        self.assertEqual(x["actionState"],"replacement-effective")
        self.assertFalse(x["priceAdjustmentAuthorized"])
    def test_order_invariant_and_invalid_records_fail(self):
        p=copy.deepcopy(self.packet);p["events"].reverse()
        self.assertEqual(self.run_pilot(),self.run_pilot(packet=p))
        for patch in ({"listingId":"unknown"},{"isin":"NO0000000000"},{"source":"https://example.invalid/"},{"finalDelistingDate":"2026-12-09"}):
            p=copy.deepcopy(self.packet);p["events"][0].update(patch)
            with self.assertRaises(ValueError):self.run_pilot(packet=p)
        p=copy.deepcopy(self.packet);p["events"][1]=p["events"][0]
        with self.assertRaises(ValueError):self.run_pilot(packet=p)
    def test_duplicate_benchmark_rejected(self):
        self.original[0]=self.original[1]
        with self.assertRaises(ValueError):self.run_pilot()

    def test_exact_evidence_even_at_direct_boundary(self):
        for patch in ({"source":"https://markets.euronext.com/invalid"},{"id":"unreviewed-id"},{"extra":"unreviewed"}):
            p=copy.deepcopy(self.packet);p["events"][0].update(patch)
            with self.assertRaisesRegex(ValueError,"unreviewed evidence revision"):self.run_pilot(packet=p)
    def test_direct_cohort_swap(self):
        self.original[0],self.expansion[0]=self.expansion[0],self.original[0]
        with self.assertRaisesRegex(ValueError,"frozen benchmark"):self.run_pilot()
