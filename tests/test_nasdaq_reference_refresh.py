import io
import json
import sys
import unittest
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"scripts"))
import nasdaq_reference_refresh as m

KEY="listing-identity/v1/receipts/"+"a"*64+".json"
class Missing(Exception):
    response={"ResponseMetadata":{"HTTPStatusCode":404}}
class Bucket:
    def __init__(self):self.body=None
    def get_object(self,**kwargs):
        if self.body is None:raise Missing()
        return {"ContentLength":len(self.body),"Body":io.BytesIO(self.body)}
    def put_object(self,**kwargs):self.body=kwargs["Body"]

class RefreshTests(unittest.TestCase):
    def setUp(self):
        self.summary={"sourceDate":"2026-11-28","candidateMatches":256,"downstreamProbe":{"candidateRows":251}}
        self.receipt={"schemaVersion":1,"sourceDate":"2026-11-28","candidateMatches":256,
            "mappingObservedAt":"2026-12-01T13:34:00+00:00","readbackVerified":True,
            "publicPublication":False,"currentStateEstablished":False}
    def test_receipt_requires_verified_coverage(self):
        self.assertEqual(m.pointer_payload(KEY,self.receipt,self.summary)["receiptKey"],KEY)
        for r in (self.receipt|{"readbackVerified":False},self.receipt|{"publicPublication":True}):
            with self.assertRaises(ValueError):m.pointer_payload(KEY,r,self.summary)
        with self.assertRaises(ValueError):
            m.pointer_payload(KEY,self.receipt,self.summary|{"downstreamProbe":{"candidateRows":10}})
    def test_write_and_no_regression(self):
        b=Bucket();p=m.pointer_payload(KEY,self.receipt,self.summary)
        self.assertEqual(m.write_pointer(b,p),"updated")
        self.assertEqual(m.write_pointer(b,p),"unchanged")
        self.assertEqual(m.write_pointer(b,p|{"sourceDate":"2026-11-21"}),"newer_pointer_preserved")
        self.assertEqual(json.loads(b.body),p)
    def test_priced_target_retained(self):
        r={"id":"ref:XHEL:NOKIA","mic":"XHEL","figi":"BBG000MHTVZ8","priceStatus":"scanner"}
        self.assertEqual(m.target_inventory([r],{r["id"]:"NOKIA"}),{r["id"]:(r["figi"],r["mic"])})

if __name__=="__main__":unittest.main()
