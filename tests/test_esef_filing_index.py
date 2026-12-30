import sys,unittest
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"scripts"))
from esef_filing_index import inspect
LEI="549300W1OGQF5LZIH349"
def fixture():
    return {"meta":{"count":1},"included":[{"type":"entity","id":"1","attributes":{"identifier":LEI}}],"data":[{"type":"filing","id":"2","relationships":{"entity":{"data":{"id":"1"}}},"attributes":{"period_end":"2025-12-31","country":"NO","json_url":"/example.json","error_count":0}}]}
class Tests(unittest.TestCase):
    def test_annual_references_hold_revisions_even_if_latest_invalid(self):
        from esef_filing_index import _annual_references
        import copy
        z=fixture()
        attr=z["data"][0]["attributes"]
        ident=LEI+"-2025-12-31-ESEF-NO-0"
        attr.update(fxo_id=ident,sha256="a"*64,date_added="2026-03-01 10:11:12",
                    json_url=f"/{LEI}/2025-12-31/ESEF/NO/0/a.json",inconsistency_count=0)
        def read():
            return _annual_references(z,{LEI},2025,"2026-06-30")
        self.assertIn(LEI,read())
        for flag in ("amended", "withdrawn", "restated", "superseded", "revoked", "void", "held"):
            attr[flag]=True
            self.assertNotIn(LEI,read())
            del attr[flag]
        z["data"][0]["status"]="REVOKED"
        self.assertNotIn(LEI,read())
        del z["data"][0]["status"]
        newer=copy.deepcopy(z["data"][0])
        newer["id"]="3"
        newer["attributes"].update(fxo_id=ident[:-1]+"1",error_count=1)
        z["data"].append(newer)
        z["meta"]["count"]=2
        self.assertNotIn(LEI,read())

    def test_private_index(self):
        from esef_filing_index import review_index
        import copy
        z=fixture()
        attr=z["data"][0]["attributes"]
        ident=LEI+"-2025-12-31-ESEF-NO-0"
        attr.update(fxo_id=ident,sha256="a"*64,date_added="2026-03-01 10:11:12",
                    json_url=f"/{LEI}/2025-12-31/ESEF/NO/0/a.json",inconsistency_count=0)
        def read():
            return review_index(z,{LEI},2025,"2026-06-30")
        item=read()[LEI][0]
        self.assertEqual(item["url"],"https://filings.xbrl.org/filing/"+ident)
        self.assertTrue(item["reviewRequired"])
        self.assertFalse(item["consolidationVerified"])
        for key,bad in (("fxo_id",ident+"evil"),("country","SE"),("sha256","bad"),
                        ("json_url","//bad"),("json_url",attr["json_url"].replace("a.json","../evil.json")),
                        ("date_added","2026-07-01"),("date_added","2025-10-10"),
                        ("error_count",False),("inconsistency_count",1)):
            old=attr[key];attr[key]=bad
            self.assertFalse(read().get(LEI),key)
            attr[key]=old
        extra=copy.deepcopy(z["data"][0])
        extra["id"]="3";z["data"].append(extra);z["meta"]["count"]=2
        with self.assertRaises(ValueError):read()
        extra["attributes"].update(fxo_id=ident[:-1]+"1",json_url=attr["json_url"].replace("/0/","/1/"),sha256="b"*64)
        self.assertEqual(len(read()[LEI]),2)

    def test_private_identity_snapshot(self):
        import json, tempfile, hashlib
        from esef_filing_index import targets
        r = dict(status="matched",gleifComparison="agree",esmaObservations=[{"lei":LEI}],
                 listingIds=["STO:A"],gleifLEIs=[LEI],mic="XSTO",isin="SE0000108656")
        with tempfile.TemporaryDirectory() as work:
            folder=Path(work)/"data/esma-equity-history"
            folder.mkdir(parents=True)
            data=json.dumps(dict(sourceDate="2026-03-01",records=[r])).encode()
            sha=hashlib.sha256(data).hexdigest()
            snap=folder/("2026-03-01-"+sha+".json")
            snap.write_bytes(data)
            (folder/"index.json").write_text(json.dumps(dict(snapshotSha256=sha,
                snapshot=snap.relative_to(work).as_posix())))
            links=[]
            self.assertEqual(targets(Path(work),evidence=links),{LEI:{"STO:A"}})
            self.assertEqual(links[0]["sourceDate"], "2026-03-01")
            snap.write_bytes(data+b" ")
            with self.assertRaisesRegex(ValueError,"checksum"):
                targets(Path(work),evidence=[])

    def test_exact_match_and_metadata(self):
        x=inspect(fixture(),{LEI:{"MOWI"}})
        self.assertEqual(x["matchedLEIs"],1);self.assertEqual(x["matchedFilingsWithJSON"],1);self.assertEqual(x["financialFactsPublished"],0)
        self.assertEqual(inspect(fixture(),{"other":set()})["matchedLEIs"],0)
    def test_incomplete_and_orphan(self):
        d=fixture();d["meta"]["count"]=2
        with self.assertRaises(ValueError):inspect(d,{})
        d=fixture();d["included"]=[]
        with self.assertRaises(ValueError):inspect(d,{})
