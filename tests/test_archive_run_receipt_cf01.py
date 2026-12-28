import sys,unittest
from datetime import datetime,timezone
from pathlib import Path
from unittest.mock import patch
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"scripts"))
import archive_run_receipt_cf01 as m
NOW=datetime(2026,12,7,21,tzinfo=timezone.utc)
def rows(names):
    return [{"dataset":n,"storageStatus":"already_present","readbackVerified":True,"bytes":100,"publicPublication":False,"sha256":"a"*64,"privateValue":"do not copy"} for n in names]
class Receipt(unittest.TestCase):
    def fixtures(self):
        return rows(m.OBSERVATIONS)+[{"dataset":"scanner-observations","storageStatus":"permission_pending","publicPublication":False}],rows(m.STATISTICS)
    def build(self,a,b):
        return m.build(a,b,"123","1","b"*40,NOW)
    def test_complete_metadata_only(self):
        a,b=self.fixtures();d=self.build(a,b)
        self.assertEqual(d["verifiedObjects"],25)
        self.assertEqual(d["verifiedBytes"],2500)
        self.assertEqual(d["scannerRetentionStatuses"],["permission_pending"])
        self.assertNotIn("do not copy",str(d))
        self.assertFalse(d["publicPublication"])
        with patch.object(m,"verified_put",return_value="created") as put:
            receipt=m.store(object(),d)
            self.assertTrue(receipt["readbackVerified"])
            self.assertEqual(receipt["verifiedObjects"],25)
            self.assertTrue(put.call_args.args[2].startswith("archive-verification/v1/2026-12-07/"))
    def test_missing_duplicate_unverified_or_wrong_rights_refused(self):
        a,b=self.fixtures()
        for bad in (a[:-1],a+[a[0]], [dict(a[0],readbackVerified=False)]+a[1:],[dict(a[0],publicPublication=True)]+a[1:]):
            with self.assertRaises(ValueError):self.build(bad,b)
        with self.assertRaises(ValueError):self.build(a,[dict(b[0],sha256="bad")]+b[1:])
    def test_scanner_counts_and_retention_are_exclusive(self):
        a,b=self.fixtures()
        pending=a.pop()
        one=dict(pending,storageStatus="created",readbackVerified=True,bytes=900,day="2026-12-01",records=2)
        two=dict(one,storageStatus="already_present",day="2026-12-02",records=1)
        doc=self.build(a+[one,two],b)
        self.assertEqual(doc,self.build(a+[two,one],b))
        self.assertEqual([r["records"] for r in doc["datasets"] if r["dataset"]=="scanner-observations"],[2,1])
        bad=[[one,one],[pending,one],[dict(pending,storageStatus="no_valid_observations"),two],
             [dict(pending,records=0)],[dict(pending,readbackVerified=True)],[dict(one,day=None)],
             [{k:v for k,v in one.items() if k!="records"}],[dict(one,day="2026-12-08")]]
        for value in (0,-1,True,1.5,1000001,"1",None):
            bad.append([dict(one,records=value)])
        for rows_ in bad:
            with self.assertRaises(ValueError):
                self.build(a+rows_,b)

    def test_same_checkout_reconciliation_and_no_read_when_pending(self):
        a,b=self.fixtures()
        root=Path("unused")
        with patch.object(Path,"read_bytes",side_effect=AssertionError):
            m.verify_scanner_counts(self.build(a,b),root)
        pending=a.pop()
        empty=dict(pending,storageStatus="no_valid_observations")
        stored=dict(pending,storageStatus="created",readbackVerified=True,bytes=900,day="2026-12-01",records=1)
        stamp="2026-12-02T12:00:00Z"
        row=dict(name="A",ticker="A",exchange="X",currency="NOK",close=1,priceStatus="reported",
                 priceObservedAt=stamp,date=stored["day"])
        def check(rows_, entries):
            raw=m.payload(dict(generated=stamp,companies=rows_))
            with patch.object(Path,"read_bytes",return_value=raw):
                m.verify_scanner_counts(self.build(a+entries,b),root)
        check([], [empty])
        check([row,dict(row,priceStatus="retained")],[stored])
        for entries in ([empty],[dict(stored,records=2)],[dict(stored,day="2026-12-02")]):
            with self.assertRaises(ValueError):
                check([row],entries)
        with self.assertRaises(ValueError):
            check([], [stored])

    def test_parse_bounded_and_prefixed(self):
        self.assertEqual(m.parse_lines('N85_STAT_ARCHIVE {"dataset":"x"}',True),[{"dataset":"x"}])
        with self.assertRaises(ValueError):m.parse_lines("x"*131073)
class Missing(Exception):
    response={"ResponseMetadata":{"HTTPStatusCode":404}}
class MemoryClient:
    def __init__(self):self.objects={};self.writes=0
    def get_object(self,**kw):
        import io
        if kw["Key"] not in self.objects:raise Missing()
        return {"Body":io.BytesIO(self.objects[kw["Key"]])}
    def put_object(self,**kw):
        self.writes+=1;self.objects[kw["Key"]]=kw["Body"]

class PointerTests(unittest.TestCase):
    def manifest(self):
        a,b=Receipt().fixtures()
        return m.build(a,b,"123","1","b"*40,NOW)
    def test_create_replay_and_newer(self):
        c=MemoryClient();doc=self.manifest()
        self.assertEqual(m.promote_pointer(c,doc),"updated")
        self.assertEqual(m.read_pointer(c),m.pointer_for(doc))
        self.assertEqual(m.promote_pointer(c,doc),"already_current")
        self.assertEqual(c.writes,1)
        newer=dict(doc,checkedAt="2026-12-07T22:00:00+00:00")
        self.assertEqual(m.promote_pointer(c,newer),"updated")
        self.assertEqual(c.writes,2)
        with self.assertRaisesRegex(ValueError,"regression"):m.promote_pointer(c,doc)
    def test_conflict_and_invalid_prior_fail_closed(self):
        c=MemoryClient();doc=self.manifest()
        m.promote_pointer(c,doc)
        with self.assertRaisesRegex(ValueError,"timestamp conflict"):m.promote_pointer(c,dict(doc,attempt="2"))
        c.objects[m.POINTER]=b'{"bad":true}'
        with self.assertRaises(ValueError):m.promote_pointer(c,doc)
        self.assertEqual(c.writes,1)
    def test_missing_is_distinct_from_denial_and_readback(self):
        class Denied(MemoryClient):
            def get_object(self,**kw):raise PermissionError("private")
        c=Denied()
        with self.assertRaises(PermissionError):m.promote_pointer(c,self.manifest())
        self.assertEqual(c.writes,0)
        class Lost(MemoryClient):
            def put_object(self,**kw):self.writes+=1
        with self.assertRaisesRegex(ValueError,"readback mismatch"):m.promote_pointer(Lost(),self.manifest())
    def test_wrong_namespace_and_timestamp(self):
        doc=m.pointer_for(self.manifest())
        for patch in ({"receiptKey":"private/other"},{"checkedAt":"2026-12-07T21:00:00+02:00"},{"publicPublication":True}):
            with self.assertRaises(ValueError):m.checked_pointer(dict(doc,**patch))
if __name__=="__main__":unittest.main()
