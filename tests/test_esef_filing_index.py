import sys,unittest
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"scripts"))
from esef_filing_index import inspect
LEI="549300W1OGQF5LZIH349"
def fixture():
    return {"meta":{"count":1},"included":[{"type":"entity","id":"1","attributes":{"identifier":LEI}}],"data":[{"type":"filing","id":"2","relationships":{"entity":{"data":{"id":"1"}}},"attributes":{"period_end":"2025-12-31","country":"NO","json_url":"/example.json","error_count":0}}]}
class GapReviewTests(unittest.TestCase):
    def setUp(self):
        import json
        from unittest.mock import patch
        from esef_filing_index import annual_gap_plan
        from test_esef_bulk_fundamentals import LEI as issuer
        self.index = fixture()
        self.index["included"][0]["attributes"]["identifier"] = issuer
        self.attrs = self.index["data"][0]["attributes"]
        self.attrs.update(fxo_id=f"{issuer}-2025-12-31-ESEF-NO-0", sha256="a"*64,
                          published="2026-02-28", date_added="2026-03-01 10:11:12",
                          json_url=f"/{issuer}/2025-12-31/ESEF/NO/0/a.json", inconsistency_count=0)
        queue = [dict(lei=issuer, id="primary", evidenceDate="2026-03-01"), dict(id="unmatched")]
        self.gaps = dict(exactIdentity=1, queue=queue)
        mock = patch("esef_filing_index.annual_preflight", return_value=self.gaps)
        mock.start()
        self.addCleanup(mock.stop)
        self.raw = lambda: json.dumps(self.index).encode()
        self.plan = lambda: annual_gap_plan(Path("."), "2026-06-30", self.raw())

    def test_exact_data25_id_and_independent_digests(self):
        import json, hashlib
        from test_esef_bulk_fundamentals import report
        from private_observation_archive import private_annual_gap_review
        raw = json.dumps(report()).encode()
        out = private_annual_gap_review(Path("."), "2026-06-30", self.raw(), lambda u: (u, raw))
        self.assertEqual(out["financialFactsPublished"], 0)
        self.assertEqual(out["indexSha256"], hashlib.sha256(self.raw()).hexdigest())
        item, = out["records"]
        self.assertEqual(item["filingSha256"], "a"*64)
        self.assertEqual(item["reportSha256"], hashlib.sha256(raw).hexdigest())
        self.assertEqual(item["listingIds"], ["primary"])
        self.assertTrue(item["reviewRequired"])
        self.assertFalse(item["consolidationVerified"] or item["publicPublication"])
        self.assertEqual(item["metrics"]["assets"], "100")
        self.assertEqual(item["metrics"]["netIncome"], "10")
        self.assertEqual((item["unit"], item["scale"]), ("EUR", 0))
        self.assertEqual(item["filings"][0]["available"], "2026-03-01")
        self.assertEqual(item["filings"][0]["published"], "2026-02-28")
        self.assertNotIn("facts", item)

    def test_no_download_for_uncertain_index(self):
        for field, value in [("published", None), ("published", "2026-03-04"),
                             ("published", "2025-02-01"), ("date_added", "2027-01-01"),
                             ("amended", True), ("withdrawn", True), ("sha256", "bad"),
                             ("json_url", self.attrs["json_url"].replace("a.json", "../a.json")),
                             ("json_url", self.attrs["json_url"].replace("/0/", "/1/")),
                             ("json_url", "https://elsewhere.invalid/report.json")]:
            before = self.attrs.copy()
            self.attrs[field] = value
            self.assertEqual(self.plan()["candidates"], [], field)
            if field == "published" and value is None:
                self.assertEqual(self.plan()["routes"], {"missing_date": 1})
            self.attrs.clear()
            self.attrs.update(before)
        self.gaps.update(exactIdentity=0, queue=[dict(id="unmatched")])
        self.assertEqual(self.plan()["candidates"], [])

    def test_hold_ambiguous_version_even_if_bad(self):
        import copy
        extra = copy.deepcopy(self.index["data"][0])
        extra["id"] = "3"
        extra["attributes"].update(fxo_id=self.attrs["fxo_id"][:-1]+"1", revoked=True)
        self.index["meta"]["count"] = 2
        self.index["data"].append(extra)
        self.assertEqual(self.plan()["routes"], {"multiple_filings": 1})
        self.assertFalse(self.plan()["candidates"])

    def test_no_inference_from_missing_wrong_or_disputed_facts(self):
        import json
        from test_esef_bulk_fundamentals import report
        from esef_filing_index import annual_gap_facts
        candidate, = self.plan()["candidates"]
        def read(raw):
            return annual_gap_facts(candidate, raw, "2026-06-30")
        for field, value in [("period", "2025-01-01T00:00:00"), ("entity", "lei:"+LEI),
                             ("segment", "x:A"), ("unit", "iso4217:NOK")]:
            r = report()
            r["facts"]["a"]["dimensions"][field] = value
            with self.assertRaises(ValueError):
                read(json.dumps(r).encode())
        for edit in (lambda r:r["facts"].pop("c"), lambda r:r.update(revoked=True),
                     lambda r:r["facts"]["b"].update(amended=True),
                     lambda r:r["facts"]["a"].update(scale=3),
                     lambda r:r["facts"]["a"].update(value="1_0"),
                     lambda r:r["facts"].update(other=dict(r["facts"]["d"],value="9"))):
            r = report()
            edit(r)
            with self.assertRaises(ValueError):
                read(json.dumps(r).encode())
        with self.assertRaises(ValueError):
            read(b'{"facts":{},"facts":{}}')
        r = report()
        r["facts"]["c"]["value"] = "0"
        self.assertEqual(read(json.dumps(r).encode())["metrics"]["netIncome"], "0")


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
