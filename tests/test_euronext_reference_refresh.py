import io,json,sys,unittest
from datetime import datetime,date,timezone
from pathlib import Path
from unittest.mock import patch
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"scripts"))
from euronext_reference_refresh import read_pointer,current_reference,review,promote,POINTER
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
if __name__=="__main__":unittest.main()
