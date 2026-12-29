import io,sys,unittest
from pathlib import Path
from unittest.mock import patch
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"scripts"))
from listing_identity_r2 import prepare,archive
R={"listingId":"A","isin":"NO0010096985","mic":"XOSL","figi":"BBG000BXRMY9","lei":"5493001KJTIIGC8Y1R12","cfi":"ESVUFR","currency":"NOK","status":"exact_candidate_join","reviewRequired":True,"pricePublicationAllowed":False}
S={"group":"euronext","sourceDate":"2026-11-14","sourceParts":[{"name":"FULINS_E_20261114_01of01.zip","sha256":"a"*64,"rows":1}],"sourceRows":1,"candidateMatches":1,"currentStateEstablished":False,"publishedPrices":0}
T={"A":(R["figi"],R["mic"])}
class Client:
    def __init__(self):self.data={}
    def put(self,client,body,key,metadata,content_type):
        state="already_present" if key in self.data else "created";self.data[key]=body;return state
    def get_object(self,**kw):return {"Body":io.BytesIO(self.data[kw["Key"]])}
class Tests(unittest.TestCase):
    def test_valid_candidate(self):
        a=prepare(S,[R],T);self.assertEqual(a["candidateMatches"],1);self.assertFalse(a["publicPublication"])
    def test_bad_claim_and_conflict(self):
        for s,r,t in [({**S,"currentStateEstablished":True},R,T),(S,{**R,"pricePublicationAllowed":True},T),(S,R,{"A":("wrong","XOSL")})]:
            with self.assertRaises(ValueError):prepare(s,[r],t)
    def test_incomplete_source(self):
        with self.assertRaises(ValueError):prepare({**S,"sourceRows":2},[R],T)
    def test_archive_and_dedup(self):
        c=Client()
        with patch("listing_identity_r2.immutable_put",c.put):
            a=archive(c,S,[R],T,"2026-11-20T12:00:00+00:00");b=archive(c,S,[R],T,"2026-11-20T12:01:00+00:00")
        self.assertTrue(a["readbackVerified"]);self.assertEqual(b["storageStatus"],"already_present");self.assertEqual(len(c.data),3)


class IdentityCandidates(unittest.TestCase):
    def setUp(self):
        import listing_identity_r2 as r
        self.r = r
        self.alt = "registry:XSTO:ALT"
        listed = dict(id="A", kind="listed", listingIds=["A", self.alt], aliases=[R["isin"]])
        private = dict(id="B", kind="unlisted", members=["entity:NO:917082308"], country="NO")
        coverage = dict(total=2, listed=1, unlisted=1, generation=9)
        self.directory = dict(companies=[listed, private], coverage=coverage,
                              generation=9, payloadHash="a"*64)
        self.registry = dict(companyCoverage=coverage, signed=True, generation=9, payloadHash="a"*64)
        claim = dict(isin=R["isin"], listingIds=[self.alt], leis=[R["lei"]], status="matched")
        self.docs = dict(classes=[dict(anchor="A", alias=self.alt)],
                         listings=[dict(id=self.alt, isin=R["isin"], mic="XSTO", identityStatus="isin_and_mic")],
                         gleif=dict(source="ANNA/GLEIF", sourceDate="2026-12-25", records=[claim]),
                         esef=dict(asOf="2026-12-25", companies=[], dataset="esef-annual-fundamentals",
                                   source="https://filings.xbrl.org/"))

    def review(self, pins=None):
        if pins is None:
            pins = {k:self.r.sha(self.r.encode(v)) for k,v in self.docs.items()}
        return self.r.issuer_candidates(self.directory, self.registry, self.docs, pins, "2026-12-29")

    def test_scoped_secondary_and_registry(self):
        result = self.review()
        self.assertFalse(result["publicPublication"])
        self.assertEqual(result["rows"]["A"]["candidateLei"], R["lei"])
        self.assertEqual(result["rows"]["B"]["registryKey"], "RA000472:917082308")
        self.assertTrue(all(row["reviewRequired"] for row in result["rows"].values()))

    def test_ambiguous_class_and_duplicate_claim(self):
        self.docs["classes"] *= 2
        self.assertNotIn("candidateLei", self.review()["rows"]["A"])
        self.docs["classes"].pop()
        self.docs["gleif"]["records"] *= 2
        self.assertNotIn("candidateLei", self.review()["rows"]["A"])

    def test_conflict_cannot_be_resolved_by_source_order(self):
        self.docs["esef"]["companies"] = [dict(listingIds=["A"], issuerLei="549300N1SDN71ZZ8BO45",
                                                identityMatch="exact_isin_mic_figi_to_lei_unreviewed")]
        row = self.review()["rows"]["A"]
        self.assertEqual(row["status"], "conflict")
        self.assertNotIn("candidateLei", row)

    def test_empty_mapping_does_not_contradict_a_filing(self):
        self.docs["gleif"]["records"][0].update(status="unmatched", leis=[])
        claim = dict(listingIds=["A"], issuerLei=R["lei"], identityMatch="exact_isin_mic_figi_to_lei_unreviewed")
        self.docs["esef"]["companies"] = [claim]
        self.assertEqual(self.review()["rows"]["A"]["candidateLei"], R["lei"])
        claim["identityMatch"] = "name_only"
        self.assertNotIn("candidateLei", self.review()["rows"]["A"])

    def test_restricted_inputs_and_class_collision(self):
        self.docs["gleif"]["records"][0]["listingIds"].append("A")
        self.assertNotIn("candidateLei", self.review()["rows"]["A"])
        self.docs["esef"]["private"] = True
        with self.assertRaises(ValueError):
            self.review()
        del self.docs["esef"]["private"]
        self.docs["esef"]["source"] = "other"
        with self.assertRaises(ValueError):
            self.review()

    def test_wrong_class_and_authority(self):
        self.docs["gleif"]["records"][0]["listingIds"] = ["A"]
        self.directory["companies"][1]["country"] = "SE"
        rows = self.review()["rows"]
        self.assertNotIn("candidateLei", rows["A"])
        self.assertNotIn("registryKey", rows["B"])

    def test_incomplete_inputs(self):
        self.docs.pop("gleif")
        self.directory["companies"][1].update(members=[], name="Bane NOR SF")
        out = self.review()
        self.assertIn("gleif", out["missing"])
        self.assertTrue(all(r["status"] == "unresolved" for r in out["rows"].values()))

    def test_reject_mutation_or_generation_drift(self):
        with self.assertRaises(ValueError):
            self.review({"gleif":"a"*64})
        self.registry["generation"] += 1
        with self.assertRaises(ValueError):
            self.review()

    def test_invalid_or_stale_lei(self):
        self.docs["gleif"]["records"][0]["leis"] = ["0"*20]
        self.assertNotIn("candidateLei", self.review()["rows"]["A"])
        self.docs["gleif"]["sourceDate"] = "2024-01-01"
        with self.assertRaises(ValueError):
            self.review()


class ReviewStore:
    def __init__(self):
        self.items = {}

    def put_object(self, **args):
        prior = self.items.get(args["Key"])
        if prior and args.get("IfMatch") != prior["ETag"]:
            raise RuntimeError("concurrent write")
        if not prior and args.get("IfNoneMatch") != "*":
            raise ValueError("unguarded write")
        self.items[args["Key"]] = dict(args,ETag=str(len(self.items)))

    def get_object(self, **args):
        item = self.items.get(args["Key"])
        if not item:
            missing = KeyError("missing")
            missing.response = {"Error":{"Code":"NoSuchKey"}}
            raise missing
        return dict(item,Body=io.BytesIO(item["Body"]))


class PrivateReviewTests(unittest.TestCase):
    def setUp(self):
        import listing_identity_r2 as r
        from datetime import datetime, timezone
        from tempfile import TemporaryDirectory
        self.r = r
        self.store = ReviewStore()
        self.now = datetime(2026,12,22,10,tzinfo=timezone.utc)
        work = TemporaryDirectory()
        self.addCleanup(work.cleanup)
        self.root = Path(work.name)
        (self.root/"data").mkdir()
        firms = [dict(id="unlisted:reetec",name="REEtec",kind="unlisted",members=[],listingIds=[]),
                 dict(id="a",name="Examplar",kind="listed",mic="XCSE",listingIds=["a"],members=[])]
        coverage = dict(listed=1,unlisted=1,total=2,generation=9)
        self.save("company-directory-v1",dict(companies=firms,coverage=coverage,generation=9,payloadHash="a"*64))
        self.save("onboarding-registry",dict(signed=True,generation=9,payloadHash="a"*64,companyCoverage=coverage))
        self.save("listing-coverage-v1",dict(records=[]))
        self.save("fundamentals-esef-v1",dict(companies=[]))

    def save(self,name,doc):
        (self.root/"data"/(name+".json")).write_bytes(self.r.encode(doc))

    def fetch(self,url):
        if "reetec.no" in url:
            return "REEtec AS Org.nr. 928177165 RAW_PAGE_NOT_STORED"
        if "brreg.no" in url:
            return dict(organisasjonsnummer="928177165",navn="REEtec AS",organisasjonsform={"kode":"AS"},
                        konkurs=False,underAvvikling=False,registrertIForetaksregisteret=True)
        if "esma.europa.eu" in url:
            return {"response":{"numFound":0,"docs":[]}}
        self.fail("unexpected provider")

    def test_growth_gives_a_new_admission_one_turn_then_resumes_waiters(self):
        from datetime import timedelta
        import json
        r = self.r
        def add(firm):
            folder=self.root/"data"
            d=json.loads((folder/"company-directory-v1.json").read_bytes())
            revision=d["generation"]+1
            d.update(generation=revision,payloadHash=str(revision).zfill(64))
            d["companies"].append(firm)
            d["coverage"]["generation"]=revision
            d["coverage"]["total"]+=1
            d["coverage"][firm["kind"]]+=1
            self.save("company-directory-v1",d)
            self.save("onboarding-registry",dict(signed=True,generation=revision,
                      payloadHash=d["payloadHash"],companyCoverage=d["coverage"]))
        r.daily_review(self.store,self.root,self.now,self.fetch,1)
        incoming=dict(id="unlisted:new",name="New",kind="unlisted",members=[],listingIds=[])
        add(incoming)
        r.daily_review(self.store,self.root,self.now+timedelta(days=1),self.fetch,1)
        snapshot,_=r._read_progress(self.store)
        turn=snapshot["state"]
        self.assertIn("unlisted:new",turn["records"])
        self.assertEqual(turn["rotation"][0],"a")
        self.assertTrue(turn["visits"]["unlisted:new"]["gap"])
        self.assertNotIn("registration",str(turn["visits"]))
        add(dict(incoming,id="unlisted:newer",name="Newer"))
        r.daily_review(self.store,self.root,self.now+timedelta(days=2),self.fetch,1)
        later,_=r._read_progress(self.store)
        self.assertEqual(set(later["state"]["records"]),{"a"})
        self.assertEqual(later["state"]["visits"]["a"]["day"],"2026-12-24")

    def test_new_company_has_a_turn_without_displacing_fifo_forever(self):
        r = self.r
        state = dict(rotation=['old','held'],priorityNext=True,visits={'old':{},'held':{},'removed':{}})
        pool = ['old','new','held']
        self.assertEqual(r._review_turn(pool,state,self.now),['new','old','held'])
        outcome = dict(records={'new':{'status':'needs_evidence'}},fingerprint='new',rotation=['old','held'])
        r._checkpoint_turn(pool,state,outcome,self.now)
        self.assertTrue(outcome['visits']['new']['gap'])
        self.assertNotIn('removed',outcome['visits'])
        self.assertEqual(r._review_turn(pool+['newer'],outcome,self.now)[0],'old')

    def test_stale_then_gap_and_no_visit_on_timeout(self):
        from datetime import timedelta
        r = self.r
        def visit(age,gap):
            return dict(day=(self.now.date()-timedelta(days=age)).isoformat(),gap=gap)
        state = dict(priorityNext=True,visits=dict(recent=visit(1,False),gap=visit(1,True),old=visit(8,False)))
        pool = list(state['visits'])
        self.assertEqual(r._review_turn(pool,state,self.now)[0],'old')
        state['lookupAfter']={'old':(self.now+timedelta(hours=1)).isoformat()}
        self.assertEqual(r._review_turn(pool,state,self.now)[0],'gap')
        outcome = dict(records={},fingerprint='new',issue='reference_timeout')
        r._checkpoint_turn(pool,state,outcome,self.now)
        self.assertEqual(outcome['visits'],state['visits'])
        self.assertFalse(outcome['priorityNext'])

    def test_two_types_progress_cross_day_and_private_readback(self):
        from datetime import timedelta
        r = self.r
        self.assertEqual(r.daily_review(self.store,self.root,self.now,self.fetch,1),"checkpoint verified")
        initial,etag = r._read_progress(self.store)
        self.assertEqual(initial["state"]["rotation"],["a"])
        self.assertEqual(initial["state"]["records"]["unlisted:reetec"]["status"],"review_registration")
        r.daily_review(self.store,self.root,self.now+timedelta(days=1),self.fetch,1)
        later,_ = r._read_progress(self.store)
        self.assertEqual(later["state"]["records"]["a"]["status"],"needs_listing_identifier")
        self.assertTrue(all(b"RAW_PAGE_NOT_STORED" not in o["Body"] for o in self.store.items.values()))
        self.assertFalse(later["publicPublication"])
        with self.assertRaises(RuntimeError):
            r._save_progress(self.store,etag,dict(initial,checked="racing"))
        self.assertEqual(r._read_progress(self.store)[0],later)

    def test_bad_directory_and_corrupt_state_fail_closed(self):
        r = self.r
        r.daily_review(self.store,self.root,self.now,self.fetch)
        self.store.items[r.CHECKPOINT]["Body"] = b"{}"
        with self.assertRaises(ValueError):
            r.daily_review(self.store,self.root,self.now,self.fail)
        self.save("onboarding-registry",dict(signed=False))
        with self.assertRaises(ValueError):
            r.daily_review(self.store,self.root,self.now,self.fail)
        self.save("onboarding-registry",dict(signed=True,generation=10,payloadHash="a"*64))
        with self.assertRaises(ValueError):
            r.daily_review(self.store,self.root,self.now,self.fail)

    def test_global_pause_cannot_keep_promoting_a_failing_priority_lookup(self):
        from datetime import timedelta
        from urllib.error import HTTPError
        r = self.r
        r.daily_review(self.store,self.root,self.now,self.fetch,1)
        def busy(url):
            if "esma.europa.eu" in url:
                raise HTTPError(url,429,"",{"Retry-After":"6000"},None)
            return self.fetch(url)
        later = self.now+timedelta(days=1)
        self.assertEqual(r.daily_review(self.store,self.root,later,busy,1),"deferred")
        queued = r._read_progress(self.store)[0]["state"]
        self.assertEqual(queued["rotation"],["unlisted:reetec","a"])
        self.assertFalse(queued["visits"]["a"])
        self.assertEqual(r.daily_review(self.store,self.root,later,self.fail,1),"paused")
        self.assertEqual(r.daily_review(self.store,self.root,later+timedelta(days=1),busy,1),
                         "checkpoint verified")
        resumed = r._read_progress(self.store)[0]["state"]
        self.assertEqual(set(resumed["records"]),{"unlisted:reetec"})
        self.assertEqual(resumed["rotation"],["a"])

    def test_provider_allowlist_and_backoff(self):
        from urllib.error import HTTPError
        r = self.r
        for url in ("http://api.gleif.org/", "https://api.gleif.org.evil.invalid/",
                    "https://www.reetec.no/other","https://www.reetec.no/contact?key"):
            with self.assertRaises(ValueError):
                r._provider(url)
            with self.assertRaises(ValueError):
                r._provider(url,[{}])
        def busy(url):
            if "esma.europa.eu" in url:
                raise HTTPError(url,429,"",{"Retry-After":"6000"},None)
            return self.fetch(url)
        self.assertEqual(r.daily_review(self.store,self.root,self.now,busy),"deferred")
        self.assertEqual(r.daily_review(self.store,self.root,self.now,self.fail),"paused")
        self.assertEqual(r._read_progress(self.store)[0]["state"]["rotation"],["a"])

    def test_issuer_retry_after_persists_without_blocking_listings(self):
        from datetime import timedelta
        from urllib.error import HTTPError
        calls = []
        def limited(url):
            if "reetec.no" in url:
                calls.append(url)
                raise HTTPError(url,429,"",{"Retry-After":"90000"},None)
            return self.fetch(url)
        with patch("news_universe.private_research",side_effect=TimeoutError):
            with self.assertRaises(TimeoutError):
                self.r.daily_review(self.store,self.root,self.now,limited)
        for hours in (0,1,24):
            self.r.daily_review(self.store,self.root,self.now+timedelta(hours=hours),limited)
        self.assertEqual(len(calls),1)
        state = self.r._read_progress(self.store)[0]["state"]
        self.assertIn("a",state["records"])
        self.r.daily_review(self.store,self.root,self.now+timedelta(hours=26),limited)
        self.assertEqual(len(calls),2)
