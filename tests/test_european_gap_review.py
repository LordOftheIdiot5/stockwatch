import unittest
from european_gap_review import plan,execute
R={"id":"ref:XOSL:EQNR","mic":"XOSL","isin":"NO0010096985","figi":"BBG000NSV6T3"}
M={"id":"registry:XOSL:BBG000BGKF87","mic":"XOSL","isin":None,"figi":"BBG000BGKF87"}
C={"listingId":M["id"],"mic":"XOSL","isin":"NO0005806802","figi":M["figi"]}
Q={"queues":{"euronext":{"records":[R,M]},"other":{"records":[]}}}
class Review(unittest.TestCase):
    def test_inventory(self):
        p=plan(Q,"euronext")
        self.assertEqual(p["missingPrices"],2)
        self.assertEqual(p["knownExactPairs"],1)
        self.assertEqual(p["missingISINWithFIGI"],1)
    def test_stage_after_receipt(self):
        def resolve(group,retain_private,inspect_candidates):
            self.assertTrue(retain_private);inspect_candidates([C])
            return {"readbackVerified":True,"retainedCandidateRecords":1}
        def stage(q,c):
            self.assertEqual(c,[C])
            return {"ephemeralDatedObservations":2,"eligibleListings":2}
        r=execute(Q,"euronext",resolve,stage)
        self.assertEqual(r["ephemeralDatedObservations"],2)
        self.assertEqual(r["publishedPrices"],0)
    def test_unverified_receipt_stops(self):
        with self.assertRaises(ValueError):
            execute(Q,"euronext",lambda *a,**k:{"readbackVerified":False},lambda *a:self.fail("stage called"))
    def test_stage_failure_retains_identity_result(self):
        def resolve(group,retain_private,inspect_candidates):
            inspect_candidates([C])
            return {"readbackVerified":True,"retainedCandidateRecords":1}
        def fail(*a):raise ValueError("PRIVATE")
        r=execute(Q,"euronext",resolve,fail)
        self.assertEqual(r["tradeStage"],"unavailable")
        self.assertEqual(r["newIdentityCandidates"],1)
        self.assertNotIn("PRIVATE",str(r))
if __name__=="__main__":unittest.main()
