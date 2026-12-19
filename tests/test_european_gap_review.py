import unittest
from european_gap_review import plan,execute,selected_targets,failure_category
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

    def test_isolate_exchange(self):
        a={"id":"g","mic":"XETR","isin":None,"figi":"BBG000BBFBD7"}
        b={"id":"s","mic":"XSWX","isin":None,"figi":"BBG00HCYRYM6"}
        q={"queues":{"other":{"records":[a,b]}}}
        self.assertEqual(selected_targets(q,"other","XETR"),{"g":(a["figi"],"XETR")})
        self.assertEqual(plan(q,"other","XETR")["missingPrices"],1)
        def resolve(group,retain_private,inspect_candidates,targets_override):
            self.assertEqual(targets_override,{"g":(a["figi"],"XETR")})
            inspect_candidates([{"listingId":"g","figi":a["figi"],"mic":"XETR","isin":"DE0008404005"}])
            return {"readbackVerified":True,"retainedCandidateRecords":1}
        self.assertEqual(execute(q,"other",resolve,venue="XETR")["newIdentityCandidates"],1)
        with self.assertRaises(ValueError):selected_targets(q,"other","XOSL")
    def test_safe_error_categories(self):
        self.assertEqual(failure_category(ValueError("combined key cap exceeded; narrow venue group")),"combined_key_cap")
        self.assertEqual(failure_category(ValueError("private source message")),"unclassified_value_error")
if __name__=="__main__":unittest.main()
