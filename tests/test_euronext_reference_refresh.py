import io,json,sys,unittest
from datetime import datetime,date,timezone
from pathlib import Path
from unittest.mock import patch
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"scripts"))
from euronext_reference_refresh import read_pointer,current_reference,review,promote,POINTER,renewal_targets,AKVA,comparison_baseline
class Missing(Exception):
    response={"ResponseMetadata":{"HTTPStatusCode":404}}
class Bucket:
    def __init__(self):self.objects={}
    def get_object(self,Bucket,Key):
        if Key not in self.objects:raise Missing()
        raw=self.objects[Key];return {"ContentLength":len(raw),"Body":io.BytesIO(raw)}
    def put_object(self,Bucket,Key,Body,ContentType):self.objects[Key]=Body
class Renewal(unittest.TestCase):
    def setUp(self):
        self.b=Bucket();self.now=datetime(2026,12,3,12,tzinfo=timezone.utc)
        self.p={"schemaVersion":1,"group":"euronext","receiptKey":"listing-identity/v1/receipts/"+"a"*64+".json","sourceDate":"2026-11-28","mappingObservedAt":"2026-12-03T11:00:00+00:00"}
        self.c={"listingId":"registry:XOSL:BBG000BPVNF0","mic":"XOSL","figi":"BBG000BPVNF0","isin":"NO0010096985","status":"exact_candidate_join","reviewRequired":True,"pricePublicationAllowed":False}
        self.queue={"queues":{"euronext":{"records":[{"id":self.c["listingId"],"mic":"XOSL","figi":self.c["figi"],"isin":None,"identityStatus":"figi_and_mic"}]}}}
    def test_pointer_roundtrip_and_regression(self):
        self.assertIsNone(read_pointer(self.b));promote(self.b,self.p);self.assertEqual(read_pointer(self.b),self.p)
        with self.assertRaises(ValueError):promote(self.b,{**self.p,"sourceDate":"2026-11-21"})
    def test_readback_receipt_identity(self):
        with patch("euronext_reference_refresh.read_reference",return_value={"verified":True}) as read:
            self.assertEqual(current_reference(self.b,"b"*64,self.now),{"verified":True});read.assert_called_with(self.b,"euronext","b"*64)
            promote(self.b,self.p)
            with patch("euronext_reference_refresh.get",return_value=json.dumps(self.p).encode()):
                current_reference(self.b,"b"*64,self.now);read.assert_called_with(self.b,"euronext","a"*64)
            with patch("euronext_reference_refresh.get",return_value=b'{}'):
                with self.assertRaises(ValueError):current_reference(self.b,"b"*64,self.now)
    def test_no_silent_identity_regression(self):
        result=review(self.queue,{"records":[self.c]},[self.c],self.now.date())
        self.assertEqual(result["osloCandidates"],1);self.assertEqual(result["priorCandidatesPreserved"],1)
        with self.assertRaises(ValueError):review(self.queue,{"records":[self.c]},[],self.now.date())
        with self.assertRaises(ValueError):review(self.queue,{"records":[self.c]},[{**self.c,"isin":"NO0005052605"}],self.now.date())
    def test_known_isin_still_needs_fresh_private_reference(self):
        old = {"records":[self.c]}
        self.queue["queues"]["euronext"]["records"][0]["isin"] = self.c["isin"]
        self.assertIn(self.c["listingId"],renewal_targets(self.queue,old))
        result = review(self.queue,old,[self.c],self.now.date())
        self.assertEqual((result["osloCandidates"],result["missingQueueMatches"]),(1,0))
        for rows in ([],[dict(self.c,currency="USD")],[dict(self.c,lei="changed")]):
            with self.assertRaises(ValueError):
                review(self.queue,old,rows,self.now.date(),source_pairs={("other","XOSL")})

    def test_only_reviewed_missing_venue_is_held(self):
        other = dict(self.c,listingId=AKVA,figi=AKVA.split(":")[-1],isin="NO0005052605")
        self.queue["queues"]["euronext"]["records"].append(
            dict(self.queue["queues"]["euronext"]["records"][0],id=AKVA,figi=other["figi"]))
        old = {"records":[self.c,other]}
        pairs = {(self.c["isin"],"XOSL")}
        result = review(self.queue,old,[self.c],self.now.date(),source_pairs=pairs)
        self.assertEqual(result["sourceGapsHeldForReview"],1)
        self.assertEqual(result["priorCandidatesPreserved"],1)
        for seen in [None,set(),pairs | {(other["isin"],"XOSL")}]:
            with self.assertRaises(ValueError):
                review(self.queue,old,[self.c],self.now.date(),source_pairs=seen)
        with self.assertRaises(ValueError):
            review(self.queue,old,[other],self.now.date(),source_pairs={(other["isin"],"XOSL")})
        with self.assertRaises(ValueError):
            review(self.queue,old,[self.c,dict(other,isin="NO0010096985")],self.now.date(),source_pairs=pairs)

    def test_following_week_still_checks_the_missing_identity(self):
        other = dict(self.c,listingId=AKVA,figi=AKVA.split(":")[-1],isin="NO0005052605",currency="NOK")
        self.queue["queues"]["euronext"]["records"].append(
            dict(self.queue["queues"]["euronext"]["records"][0],id=AKVA,figi=other["figi"]))
        gap = {"records":[self.c]}
        with patch("euronext_reference_refresh.read_reference",return_value={"records":[other]}) as read:
            old = comparison_baseline(self.b,gap,"b"*64)
            read.assert_called_once_with(self.b,"euronext","b"*64)
            self.assertIs(comparison_baseline(self.b,old,"b"*64),old)
        self.assertEqual(gap["records"],[self.c])
        pairs = {(self.c["isin"],"XOSL")}
        check = lambda rows: review(self.queue,old,rows,self.now.date(),source_pairs=pairs)
        self.assertEqual(check([self.c])["sourceGapsHeldForReview"],1)
        pairs.add((other["isin"],"XOSL"))
        with self.assertRaises(ValueError): check([self.c])
        with self.assertRaises(ValueError): check([self.c,dict(other,currency="USD")])
        self.assertEqual(check([self.c,other])["priorCandidatesPreserved"],2)
        with patch("euronext_reference_refresh.read_reference",return_value=gap):
            with self.assertRaises(ValueError): comparison_baseline(self.b,gap,"b"*64)

    def test_retired_oslo_security_keeps_evidence_but_never_reenters_automatically(self):
        day = date(2026, 12, 15)
        akva = dict(self.c, listingId=AKVA, figi=AKVA.split(":")[-1],
                    isin="NO0003097503", currency="NOK")
        old = {"records": [self.c, akva]}
        rows = self.queue["queues"]["euronext"]["records"]
        pairs = {(self.c["isin"], "XOSL"), (akva["isin"], "DUSB")}
        def verify():
            return review(self.queue, old, [self.c], day, source_pairs=pairs)
        self.assertEqual(verify()["retiredListings"], 1)
        self.assertEqual(verify()["sourceGapsHeldForReview"], 0)
        self.assertEqual(verify()["priorCandidatesPreserved"], 1)
        self.assertEqual(len(old["records"]), 2)
        rows.append(dict(rows[0], id=AKVA, figi=akva["figi"]))
        self.assertIn(AKVA, renewal_targets(self.queue, old, date(2026, 12, 14)))
        self.assertNotIn(AKVA, renewal_targets(self.queue, old, day))
        self.assertEqual(verify()["retiredListings"], 1)
        for missing in (None, set(), pairs | {(akva["isin"], "XOSL")}):
            with self.assertRaises(ValueError):
                review(self.queue, old, [self.c], day, source_pairs=missing)
        with self.assertRaises(ValueError):
            review(self.queue, old, [self.c, akva], day, source_pairs=pairs)
        for field in ("isin", "mic", "figi", "currency"):
            with self.subTest(field=field), self.assertRaises(ValueError):
                review(self.queue, {"records":[self.c, dict(akva, **{field:"bad"})]},
                       [self.c], day, source_pairs=pairs)
        rows[-1]["mic"] = "XOAS"
        with self.assertRaises(ValueError):
            verify()

    def test_removed_or_conflicting_listing_stops_before_mapping(self):
        for rows in ([],[dict(id=self.c["listingId"],mic="XOAS",figi=self.c["figi"])]):
            self.queue["queues"]["euronext"]["records"] = rows
            with self.assertRaises(ValueError):
                renewal_targets(self.queue,{"records":[self.c]})

if __name__=="__main__":unittest.main()
