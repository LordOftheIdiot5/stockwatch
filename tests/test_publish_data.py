"""Unit checks for two GitHub workflows updating separate data sets on main."""
import json
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
import publish_data


class PublishDataTests(unittest.TestCase):
    def setUp(self):
        self.remote = json.dumps({"generated":"2026-11-13T18:00:00Z","datasets":[
            {"path":"data/economic-feeds.json","records":4},
            {"path":"data/shipping-open.json","records":0},
            {"path":"data/news-latest.json","records":100},
            {"path":"data/source-health.json","records":138},
        ]}).encode()
        self.incoming = json.dumps({"generated":"2026-11-13T18:01:00Z","datasets":[
            {"path":"data/economic-feeds.json","records":6},
            {"path":"data/shipping-open.json","records":340},
            {"path":"data/news-latest.json","records":90},
        ]}).encode()

    def test_official_refresh_preserves_newest_scanner_entries(self):
        merged=json.loads(publish_data.merge_catalog(self.remote,self.incoming,"official"))
        records={x["path"]:x["records"] for x in merged["datasets"]}
        self.assertEqual(records["data/economic-feeds.json"],6)
        self.assertEqual(records["data/shipping-open.json"],340)
        self.assertEqual(records["data/news-latest.json"],100)
        self.assertEqual(records["data/source-health.json"],138)

    def test_scanner_refresh_preserves_latest_official_sources(self):
        merged=json.loads(publish_data.merge_catalog(self.remote,self.incoming,"scan"))
        records={x["path"]:x["records"] for x in merged["datasets"]}
        self.assertEqual(records["data/economic-feeds.json"],4)
        self.assertEqual(records["data/shipping-open.json"],0)
        self.assertEqual(records["data/news-latest.json"],90)
        self.assertEqual(records["data/source-health.json"],138)

    def test_worldbank_port_refresh_is_official_only(self):
        remote=json.dumps({"datasets":[
            {"path":"data/shipping-ports.json","records":4},
            {"path":"data/news-latest.json","records":100},
        ]}).encode()
        incoming=json.dumps({"datasets":[
            {"path":"data/shipping-ports.json","records":240},
            {"path":"data/news-latest.json","records":10},
        ]}).encode()
        official=json.loads(publish_data.merge_catalog(remote,incoming,"official"))
        scanner=json.loads(publish_data.merge_catalog(remote,incoming,"scan"))
        self.assertEqual({x["path"]:x["records"] for x in official["datasets"]},
                         {"data/shipping-ports.json":240,"data/news-latest.json":100})
        self.assertEqual({x["path"]:x["records"] for x in scanner["datasets"]},
                         {"data/shipping-ports.json":4,"data/news-latest.json":10})

    def test_unctad_connectivity_treated_as_official_source(self):
        remote=json.dumps({"datasets":[
            {"path":"data/shipping-connectivity.json","records":20},
            {"path":"data/news-latest.json","records":100},
        ]}).encode()
        incoming=json.dumps({"datasets":[
            {"path":"data/shipping-connectivity.json","records":350},
            {"path":"data/news-latest.json","records":1},
        ]}).encode()
        official=json.loads(publish_data.merge_catalog(remote,incoming,"official"))
        scanned=json.loads(publish_data.merge_catalog(remote,incoming,"scan"))
        self.assertEqual({x["path"]:x["records"] for x in official["datasets"]},
                         {"data/shipping-connectivity.json":350,"data/news-latest.json":100})
        self.assertEqual({x["path"]:x["records"] for x in scanned["datasets"]},
                         {"data/shipping-connectivity.json":20,"data/news-latest.json":1})

    def test_invalid_catalog_falls_back_safely(self):
        result=json.loads(publish_data.merge_catalog(b"not-json",self.incoming,"official"))
        self.assertEqual(len(result["datasets"]),2)
        self.assertEqual({x["path"] for x in result["datasets"]},
                         {"data/economic-feeds.json","data/shipping-open.json"})

class SignalPublicationTests(unittest.TestCase):
    def test_complete_failure_keeps_dated_changes_but_never_redates(self):
        row={"ticker":"AAA","name":"Example","currency":"NOK","date":"2026-11-17","close":12,"volume":100,"changePct":3,"priceStatus":"reported"}
        old={"generated":"2026-11-17T20:00:00Z","companies":[row]}
        new={"generated":"2026-11-18T00:00:00Z","companies":[{**row,"priceStatus":"retained"}]}
        wl={"tickers":[{"ticker":"AAA"}]}
        encode=lambda x:json.dumps(x).encode()
        self.assertEqual(publish_data.guarded_signals(encode(new),encode(old),encode(wl)),encode(new))
        for bad in ([],[{**row,"volume":0}],[{**row,"close":None}],[{**row,"date":"2026-11-16"}],[row,row]):
            with self.assertRaises(ValueError):
                publish_data.guarded_signals(encode({**new,"companies":bad}),encode(old),encode(wl))
        with self.assertRaises(ValueError):
            publish_data.guarded_signals(encode({**new,"generated":"2026-11-16T20:00:00Z"}),encode(old),encode(wl))
        with self.assertRaises(ValueError):
            publish_data.guarded_signals(b"corrupt",encode(old),encode(wl))


class UnlistedPublicationTests(unittest.TestCase):
    def test_newer_shared_pause_retains_success_without_fresh_claims(self):
        old = self.scan(2, [1])
        new = self.scan(4)
        new["coverage"]["neura"] = dict(identity=old["coverage"]["neura"]["identity"],
                                         status="queued",deferredReason="shared_cooldown")
        for a,b in [(new,old),(old,new)]:
            merged = self.merge(a,b)
            c = merged["coverage"]["neura"]
            self.assertEqual(c["status"], "queued")
            self.assertEqual(c["lastSuccess"], old["attemptedAt"])
            self.assertEqual(c["lastAttempt"], old["attemptedAt"])
            self.assertEqual((c["freshNamedReferences"],c["retainedReferences"]), (0,1))
            self.assertEqual(merged["rotation"],new["rotation"])

    def test_prior_receipts_cannot_cross_new_identity_or_arrive_from_future(self):
        old,new = self.scan(1),self.scan(2)
        new["coverage"]["neura"] = {"status":"queued","identity":"different"}
        c = self.merge(new,old)["coverage"]["neura"]
        self.assertNotIn("lastAttempt",c)
        self.assertNotIn("lastSuccess",c)
        new["coverage"]["neura"]["identity"] = old["coverage"]["neura"]["identity"]
        old["coverage"]["neura"]["lastSuccess"] = "2030-01-01T04:00:00+00:00"
        self.assertNotIn("lastSuccess",self.merge(new,old)["coverage"]["neura"])

    def test_stale_merge_preserves_server_retry_and_latest_health(self):
        old,new = self.scan(2),self.scan(4)
        deadline = "2026-11-26T06:00:00+00:00"
        old["provider"].update(resumeAfter=deadline, failures=2, httpStatus=429, status="partial")
        result = self.merge(old,new)
        self.assertEqual(result["provider"]["resumeAfter"],deadline)
        self.assertEqual(result["provider"]["status"],new["provider"]["status"])
        self.assertEqual(result["coverage"]["neura"]["lastSuccess"],new["attemptedAt"])

    def setUp(self):
        self.registry={"companies":[{"id":"neura","aliases":["NEURA Robotics"]},{"id":"mistral","aliases":["Mistral AI"]}]}
    def row(self, company, name, suffix, day="2026-11-25"):
        return {"company":company,"title":name+" announcement "+suffix,"url":"https://news.google.com/rss/articles/"+suffix,
                "publisher":"Fixture publisher","date":day+"T12:00:00+00:00","tier":"named reference","id":"fixture"}
    def doc(self, at, rows, status):
        from unlisted_news_n41 import news_identity
        return {"schema":1,"attemptedAt":at,"items":rows,"coverage":{c["id"]:{"identity":news_identity(c),"status":status,"freshNamedReferences":0,"retainedReferences":0} for c in self.registry["companies"]}}
    def merge(self,new,old):
        enc=lambda x:json.dumps(x).encode()
        return json.loads(publish_data.merge_unlisted_news(enc(new),enc(old),enc(self.registry)))
    def scan(self, hour, titles=(), day=25, seed=None):
        from unlisted_news_n41 import collect
        from datetime import datetime, timezone
        from email.utils import format_datetime
        def fetch(alias, **kwargs):
            if alias == "Mistral AI":
                return []
            return [dict(title=alias+" update "+str(number),
                         url="https://news.google.com/rss/articles/"+str(number),
                         published=format_datetime(datetime(2026,11,day,12,tzinfo=timezone.utc)),
                         publisher="Fixture") for number in titles]
        return collect(seed or self.registry, {}, fetch,
                       datetime(2026,11,26,hour,tzinfo=timezone.utc))

    def test_reassigned_id_and_changed_alias_cannot_inherit_success(self):
        prior = self.scan(4, [1])
        incoming = self.scan(5, [2])
        for change in (dict(onboarding={"identity":"replacement"}),
                       dict(aliases=["Unrelated"]), dict(aliases=["NEURA Robotics","New alias"])):
            with self.subTest(change=change):
                self.registry["companies"][0] = {"id":"neura","aliases":["NEURA Robotics"], **change}
                result = self.merge(incoming, prior)
                state = result["coverage"]["neura"]
                self.assertEqual(result["items"], [])
                self.assertEqual((state["status"], state["freshNamedReferences"]), ("queued", 0))
                self.assertTrue({"lastAttempt","lastSuccess","lastOutcome"}.isdisjoint(state))
                self.assertNotEqual(state["identity"],prior["coverage"]["neura"]["identity"])
                self.assertEqual(result["rotation"],incoming["rotation"])

    def test_retained_rows_cannot_replace_newer_empty_success(self):
        old = self.scan(2, [1])
        current = self.scan(4)
        result = self.merge(old, current)
        status = result["coverage"]["neura"]
        self.assertEqual(status["lastSuccess"], current["attemptedAt"])
        self.assertEqual(status["status"], "no_usable_results_or_unconfirmed")
        self.assertEqual((status["freshNamedReferences"], status["retainedReferences"]), (0,1))
        self.assertEqual(result["attemptedAt"],current["attemptedAt"])

    def test_only_latest_survivors_count_after_replay(self):
        prior = self.scan(2, range(15))
        incoming = self.scan(4, [21], day=24)
        result = self.merge(incoming, prior)
        s = result["coverage"]["neura"]
        self.assertEqual((s["retainedReferences"], s["freshNamedReferences"]), (15,0))
        self.assertEqual(s["freshReferenceIds"], [])
        self.assertEqual(self.merge(prior,result),result)
        mixed = self.merge(self.scan(4, [21,22], day=24), self.scan(2,range(14)))
        row = mixed["coverage"]["neura"]
        self.assertEqual(row["freshNamedReferences"], 1)
        self.assertEqual(row["freshReferenceIds"], [mixed["items"][-1]["id"]])

    def test_newer_deadline_and_rotation_survive_older_runner(self):
        old = self.scan(1, [1])
        latest = self.scan(2, [2])
        latest["rotation"].reverse()
        latest["provider"].update(status="partial", failures=1, resumeAfter="2026-11-26T02:30:00+00:00")
        result = self.merge(old, latest)
        self.assertEqual(result["provider"],latest["provider"])
        self.assertEqual(result["rotation"],latest["rotation"])
        self.assertEqual(result["attemptedAt"],latest["attemptedAt"])
        self.assertEqual(result["coverage"]["neura"]["freshNamedReferences"],1)

    def test_legacy_count_requires_unchanged_eligible_rows(self):
        incoming = self.scan(4, [2], day=24)
        state = incoming["coverage"]["neura"]
        state.pop("freshReferenceIds")
        self.assertEqual(self.merge(incoming,self.scan(1))["coverage"]["neura"]["freshNamedReferences"],1)
        self.assertEqual(self.merge(incoming,self.scan(1,range(15)))["coverage"]["neura"]["freshNamedReferences"],0)
        state.pop("identity")
        current = self.merge(incoming,self.scan(1))["coverage"]["neura"]
        self.assertNotIn("lastSuccess",current)
        self.assertEqual(current["freshNamedReferences"],0)

    def test_invalid_or_displaced_latest_item_does_not_become_fresh(self):
        old = self.scan(2, [1])
        new = self.scan(4, [1], day=24)
        self.assertEqual(self.merge(new,old)["coverage"]["neura"]["freshNamedReferences"],0)
        new["items"][0]["title"] = "Different company"
        self.assertEqual(self.merge(new,old)["coverage"]["neura"]["freshNamedReferences"],0)

    def test_failed_newer_scan_retains_remote_news(self):
        a=self.row("neura","NEURA Robotics","one")
        b=self.row("mistral","Mistral AI","two")
        old=self.doc("2026-11-26T03:05:00+00:00",[a,b],"named_references_observed")
        new=self.doc("2026-11-26T03:13:00+00:00",[a],"provider_skipped_after_error")
        result=self.merge(new,old)
        self.assertEqual(len(result["items"]),2)
        self.assertEqual(result["coverage"]["mistral"]["retainedReferences"],1)
        self.assertEqual(result["coverage"]["mistral"]["freshNamedReferences"],0)
        self.assertEqual(result["coverage"]["mistral"]["status"],"provider_skipped_after_error")
        self.assertEqual(result["attemptedAt"],new["attemptedAt"])
    def test_old_attempt_cannot_replace_new_health(self):
        a=self.row("neura","NEURA Robotics","one")
        b=self.row("neura","NEURA Robotics","two")
        old=self.doc("2026-11-26T04:00:00+00:00",[b],"named_references_observed")
        new=self.doc("2026-11-26T03:00:00+00:00",[a],"unconfirmed")
        r=self.merge(new,old)
        self.assertEqual(r["attemptedAt"],old["attemptedAt"])
        self.assertEqual(r["coverage"]["neura"]["status"],"named_references_observed")
        self.assertEqual(len(r["items"]),2)
    def test_expiry_identity_url_and_duplicate_boundaries(self):
        rows=[self.row("neura","NEURA Robotics",str(i)) for i in range(20)]
        rows.extend([self.row("neura","NEURA Robotics","expired","2026-10-01"),
                     self.row("neura","NEURA Robotics","future","2026-11-27"),
                     self.row("removed","NEURA Robotics","removed"),
                     self.row("mistral","Different company","wrong"),
                     {**self.row("mistral","Mistral AI","evil"),"url":"https://evil.invalid/article"}])
        old=self.doc("2026-11-26T03:00:00+00:00",rows,"unconfirmed")
        new=self.doc("2026-11-26T04:00:00+00:00",[rows[0]],"unconfirmed")
        r=self.merge(new,old)
        self.assertEqual(len(r["items"]),15)
        self.assertEqual(r["coverage"]["mistral"]["retainedReferences"],0)
        self.assertEqual(len({x["id"] for x in r["items"]}),15)
        self.assertTrue(all(x["company"]=="neura" and x["date"].startswith("2026-11-25") for x in r["items"]))

class PairedNewsHandoff(unittest.TestCase):
    """A queued, stale checkout and the prior completed job's fetched tree."""
    def setUp(self):
        import os
        from tempfile import TemporaryDirectory
        from datetime import datetime, timezone, timedelta
        from unittest.mock import patch
        from unlisted_news_n41 import news_identity
        from sources import _primary_roster

        self.p = p = publish_data
        self.root = self.enterContext(TemporaryDirectory())
        self.root = Path(self.root).resolve()
        self.enterContext(patch.object(p, "ROOT", self.root))
        self.enterContext(patch.dict(os.environ, dict(
            GITHUB_ACTIONS="true", GITHUB_JOB="scan", GITHUB_RUN_ID="123", GITHUB_RUN_ATTEMPT="2",
            GITHUB_REPOSITORY="LordOftheIdiot5/stockwatch", GITHUB_REF="refs/heads/main",
            GITHUB_WORKFLOW_REF="LordOftheIdiot5/stockwatch/.github/workflows/scan.yml@refs/heads/main",
            RUNNER_TEMP=str(self.root), RUNNER_ENVIRONMENT="github-hosted")))
        self.origin = b"https://github.com/LordOftheIdiot5/stockwatch.git"
        self.enterContext(patch.object(p,"git",side_effect=self.git))
        self.fetches = 0
        self.now = datetime.now(timezone.utc).replace(microsecond=0)
        earlier = self.now - timedelta(hours=2)
        later = self.now - timedelta(hours=1)
        self.pause = (self.now + timedelta(hours=1)).isoformat()
        company = dict(id="first", aliases=["First"])
        second = dict(id="second", aliases=["Second"])
        watch = dict(tickers=[dict(ticker="ONE.ST", name="One")])
        registry = dict(signed=True,generation=1,payloadHash="hash")
        _, jobs = _primary_roster(watch["tickers"], [], "", registry)
        self.items = {"watchlist.json": watch, p.SEED:dict(companies=[company,second]),
                      "data/onboarding-registry.json":registry,"data/company-directory-v1.json":{},
                      p.COVERAGE:dict(records=[]),"data/grid-listing-expansion-v1.json":dict(records=[])}
        def state(when, order, count):
            stamp = when.isoformat()
            primary = dict(at=stamp,rotation=jobs["ONE.ST"],attempted=0,deferred=len(jobs["ONE.ST"]),succeeded=0)
            provider = dict(attempted=0,deferred=2,succeeded=0,failures=count)
            coverage = {c["id"]:dict(identity=news_identity(c)) for c in (company, second)}
            return {**self.items, p.SEEN:[], p.N41:dict(schema=1,items=[],coverage=coverage,rotation=order,
                    attemptedAt=when.replace(microsecond=950000).isoformat(),provider=provider),
                    p.INDEX:dict(generated=stamp,listings=0,rotation=[],queries={},primarySearch=primary,
                                 nextSearchQueue="unlisted",total=0,months=[]),
                    p.LATEST:dict(generated=stamp,days=7,total=0,items=[]),
                    p.STORE:dict(generated=stamp,total=0,months=[]), p.ARCHIVE:dict(generated=stamp,items=[])}
        self.local = state(earlier,["first","second"],1)
        from copy import deepcopy
        self.remote = deepcopy(state(later,["second","first"],2))
        self.local[p.N41]["provider"]["resumeAfter"] = self.pause
        self.write(self.local)

    def write(self, docs):
        for name, doc in docs.items():
            path = self.root/name
            path.parent.mkdir(parents=True,exist_ok=True)
            path.write_text(json.dumps(doc), encoding="utf-8")

    def git(self,*args,**kwargs):
        from types import SimpleNamespace
        from hashlib import sha1
        result = b""
        if args[0] == "remote":
            result = self.origin
        elif args[0] == "fetch":
            self.assertEqual(args[1:],("--no-tags","origin","main"))
            self.fetches += 1
        elif args[0] == "ls-tree":
            docs = self.local if args[2]=="HEAD" else self.remote
            self.blobs = {}
            for name, obj in docs.items():
                raw = json.dumps(obj).encode()
                oid = sha1(raw).hexdigest()
                self.blobs[oid] = raw
                result += f"100644 blob {oid}\t{name}\0".encode()
        elif args[0] == "cat-file":
            raw = self.blobs[args[2]]
            result = str(len(raw)).encode() if args[1]=="-s" else raw
        else:
            self.assertEqual(args[0], "diff")
        return SimpleNamespace(stdout=result)

    def test_refresh_rotations_and_preserve_later_pause(self):
        import news_universe as n
        p = self.p
        self.remote[p.INDEX]["webResumeAfter"] = self.now.isoformat()
        self.remote[p.COVERAGE]["generated"] = "updated price only"
        p.refresh_scan_news()
        self.assertEqual(self.fetches,1)
        self.assertEqual(p._local(p.N41)["rotation"],["second","first"])
        self.assertTrue(n.repeated_backpressure(self.root))
        self.assertEqual(n.shared_news_pause(self.root,self.now).isoformat(),self.pause)
        self.assertEqual(p._local(p.COVERAGE),self.local[p.COVERAGE])
        self.assertTrue(p._scan_receipt().is_file())

    def test_same_data_needs_no_rewrite(self):
        p = self.p
        self.remote = self.local
        stamp = (self.root/p.N41).stat().st_mtime_ns
        p.refresh_scan_news()
        self.assertEqual((self.root/p.N41).stat().st_mtime_ns,stamp)

    def test_reject_partial_pair_foreign_alias_and_bad_scope_before_write(self):
        from unittest.mock import patch
        p = self.p
        for target, change in ((self.remote,{p.N41:self.local[p.N41]}),
                               (self.remote[p.SEED],dict(companies=[])),
                               (self.remote,{p.SEEN:["reused","reused"]}),
                               (self.remote,{p.SEEN:[None]}),
                               (self.remote,{p.SEEN:[str(i) for i in range(4001)]}),
                               (self.remote[p.N41],dict(rotation=["first","first"])),
                               (self.remote[p.N41]["coverage"]["first"],dict(identity="different")),
                               (self.remote[p.INDEX],dict(webResumeAfter="bad")),
                               (self.remote[p.STORE],dict(months=[dict(month="../watchlist",count=1)])),
                               (self.remote[p.LATEST],dict(items=[{"id":"missing"}])),
                               (self.remote[p.COVERAGE],dict(records=[dict(id="replacement")]))):
            with self.subTest(change=change), patch.dict(target,change):
                with self.assertRaises(ValueError):
                    p.refresh_scan_news()
                self.assertEqual(p._local(p.N41), self.local[p.N41])
        self.origin = b"https://example.org/stockwatch"
        with self.assertRaises(ValueError):
            p.refresh_scan_news()

    def test_month_and_rolling_history_cannot_be_lost(self):
        p = self.p
        path = "data/news-store/2026-01.json"
        self.local[path] = dict(month="2026-01",items=[dict(id="existing",published="2026-01-01")])
        self.local[p.STORE].update(total=1,months=[dict(month="2026-01",count=1)])
        self.write(self.local)
        self.remote[p.STORE].update(total=1,months=[dict(month="2026-01",count=1)])
        self.remote[path] = dict(month="2026-01",items=[dict(id="different",published="2026-01-01")])
        with self.assertRaisesRegex(ValueError,"Lost monthly"):
            p.refresh_scan_news()
        self.remote[path] = self.local[path]
        self.remote[p.ARCHIVE]["items"] = [dict(id="missing")]
        with self.assertRaisesRegex(ValueError,"archive"):
            p.refresh_scan_news()

    def test_retry_rechecks_base_and_stops_if_remote_progressed(self):
        p = self.p
        p.refresh_scan_news()
        guard = (p._fingerprint(p._manifest("FETCH_HEAD")), {})
        p._guard_retry(guard)
        self.remote[p.N41]["provider"]["failures"] += 1
        with self.assertRaisesRegex(ValueError,"during scan"):
            p._guard_retry(guard)

    def test_normal_cooldown_can_publish_both_fresh_receipts(self):
        from datetime import datetime, timezone
        p = self.p
        p.refresh_scan_news()
        current = datetime.now(timezone.utc)
        docs = json.loads(json.dumps(self.remote))
        docs[p.N41]["provider"].update(status="cooldown", resumeAfter=self.pause)
        docs[p.N41]["attemptedAt"] = current.isoformat()
        docs[p.INDEX]["primarySearch"].update(status="cooldown", at=current.isoformat())
        docs[p.INDEX]["webResumeAfter"] = self.pause
        for path in (p.INDEX,p.LATEST,p.ARCHIVE,p.STORE):
            docs[path]["generated"] = current.replace(microsecond=0).isoformat()
        self.write(docs)
        p._guard_retry(p._publication_guard("scan", list(p.STATE)))
        for missing in (p.N41,p.INDEX,p.LATEST):
            with self.assertRaises(ValueError):
                p._publication_guard("scan", [k for k in p.STATE if k!=missing])
        del docs[p.N41]["provider"]["resumeAfter"]
        del docs[p.INDEX]["webResumeAfter"]
        self.write(docs)
        with self.assertRaisesRegex(ValueError,"deadline"):
            p._publication_guard("scan",list(p.STATE))

    def test_month_rollover_matches_write_latest(self):
        from news_universe import write_latest
        p = self.p
        stamp = p._time("2027-01-02T12:00:00Z")
        folder = self.root/"data"/"news-universe"
        months = ["2027-01", "2026-12", "2026-11"]
        doc = self.remote
        for path in (p.INDEX,p.STORE,p.ARCHIVE):
            doc[path]["generated"] = stamp.isoformat()
        doc[p.INDEX].update(months=[dict(month=m,count=1) for m in months],total=3)
        for m in months:
            row = dict(id="id-"+m,published=m+"-01T12:00:00Z")
            if m=="2026-12":
                row["published"]="2026-12-31T12:00:00Z"
            doc["data/news-universe/"+m+".json"] = dict(month=m,items=[row])
        self.write(doc)
        write_latest(folder,stamp)
        self.assertEqual(p._local(p.LATEST)["total"],2)
        self.assertEqual(len(p._archives(p._local,doc,stamp,stamp)),3)

    def test_reject_missing_optional_step_even_after_checkout_refresh(self):
        p = self.p
        p.refresh_scan_news()
        with self.assertRaisesRegex(ValueError,"handoff"):
            p._publication_guard("scan",list(p.STATE))
        self.assertIsNone(p._publication_guard("official",list(p.STATE)))


if __name__=="__main__":
    unittest.main()
