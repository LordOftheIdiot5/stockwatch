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
