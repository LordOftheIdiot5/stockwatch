import json
import sys
import unittest
from urllib.error import HTTPError
from datetime import datetime, timezone, timedelta
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/"scripts"))
import unlisted_news_n41 as n

NOW=datetime(2026,11,25,18,tzinfo=timezone.utc)
COMP={"id":"sit","aliases":["Swedish Implant Technology"]}
def raw(title="Swedish Implant Technology reports funding",url="https://news.google.com/rss/articles/fixture",published="Wed, 25 Nov 2026 12:00:00 GMT"):
    return {"title":title,"url":url,"publisher":"Fixture publisher","published":published}

class UnlistedNewsTests(unittest.TestCase):
    def test_corrupt_prior_rows_cannot_erase_throttle_or_spend_next_turn(self):
        registry = {"companies": [COMP, dict(id="other", aliases=["Other Company"])]}
        prior = n.collect({"companies": [COMP]}, {}, lambda *a, **kw: [raw()], NOW)
        good = prior["items"][0]
        prior["items"].extend([None, {"tier": "named reference", "company": []},
                               {k: v for k, v in good.items() if k != "date"}])
        for patch in (dict(date=[]), dict(date="bad"), dict(url=raw()["url"]+"\ud800"), dict(date="2026-11-25T13:00:00"),
                      dict(date="2026-11-28T14:00:00Z"), dict(title=42), dict(id=[]),
                      dict(url="https://other.example/"), dict(company="other"),
                      dict(private=True, date="2026-11-25T13:00:00Z")):
            prior["items"].append(dict(good, **patch))
        prior["provider"]["failures"] = 1
        calls = []

        def limited(name, **kw):
            calls.append(name)
            raise HTTPError("", 429, "rate", {"Retry-After": "3700"}, None)

        failed = n.collect(registry, prior, limited, NOW)
        due = NOW + timedelta(seconds=3700)
        self.assertEqual(calls, [COMP["aliases"][0]])
        self.assertEqual(failed["items"], [good])
        self.assertEqual(failed["provider"]["resumeAfter"], due.isoformat())
        self.assertEqual(failed["provider"]["failures"], 2)
        self.assertEqual(failed["rotation"], ["other", "sit"])
        paused = n.collect(registry, failed, limited, due - timedelta(microseconds=1))
        self.assertEqual(paused["rotation"], failed["rotation"])
        probe = n.collect(registry, paused, lambda name, **kw: calls.append(name) or [], due)
        self.assertEqual(calls, [COMP["aliases"][0], "Other Company"])
        self.assertTrue(probe["provider"]["recoveryProbe"])
        self.assertEqual(probe["coverage"]["sit"]["freshReferenceIds"], [])
        self.assertEqual(probe["items"], [good])

    def test_duplicate_selection_uses_utc_and_fresh_wins_equal_instant(self):
        registry = {"companies": [COMP]}
        for stamp, fresh in (("2026-11-25T15:00:00+04:00", True),
                             ("2026-11-25T08:00:00-04:00", True),
                             ("2026-11-25T08:00:00-05:00", False)):
            with self.subTest(stamp=stamp):
                old = n.collect(registry, {}, lambda *a, **kw: [raw()], NOW)
                old["items"][0].update(date=stamp, publisher="Retained")
                result = n.collect(registry, old, lambda *a, **kw: [raw(), raw()], NOW)
                item, = result["items"]
                self.assertEqual(item["publisher"], "Fixture publisher" if fresh else "Retained")
                self.assertEqual(result["coverage"]["sit"]["freshReferenceIds"],
                                 [item["id"]] if fresh else [])

    def test_shared_hold_preserves_success_and_attempt_order(self):
        seed = {"companies": [COMP]}
        prior = n.collect(seed, {}, lambda *a, **k: [raw()], NOW)
        deadline = NOW + timedelta(hours=2)
        paused = n.collect(seed, prior, self.fail, NOW+timedelta(minutes=30), shared_pause=deadline)
        again = n.collect(seed, paused, self.fail, NOW+timedelta(hours=1))
        for doc in (paused, again):
            c = doc["coverage"]["sit"]
            self.assertEqual((c["status"], c["deferredReason"]), ("queued", "shared_cooldown"))
            self.assertEqual(c["lastSuccess"], NOW.isoformat())
            self.assertEqual(c["freshNamedReferences"], 0)
            self.assertNotIn("httpStatus", c)
            self.assertEqual(doc["provider"]["attempted"], 0)
        resumed = n.collect(seed, again, lambda *a,**k:[], deadline)
        self.assertEqual(resumed["provider"]["status"], "recovered")
        self.assertEqual(resumed["coverage"]["sit"]["lastSuccess"], deadline.isoformat())

    def test_new_registry_slot_and_budget(self):
        reg = {"companies": [dict(id=str(i), aliases=["Company "+str(i)]) for i in range(5)]}
        older = n.collect(reg, {}, self.fail, NOW, yield_turn=True)
        reg["companies"].append(dict(id="new", aliases=["New arrival"], onboarding="entity:NO:1"))
        calls = []
        doc = n.collect(reg, older, lambda name,**kw:calls.append(name) or [], NOW, plan=dict(share=2,seen=[]))
        self.assertEqual(calls, ["Company 0","New arrival"])
        self.assertEqual(doc["rotation"], ["1","2","3","4","0","new"])

    def test_search_aliases_do_not_transfer_across_identities(self):
        for key, name, short in [("entity:NL:30046259","Coöperatieve Rabobank U.A.","Rabobank"),
                                  ("entity:DK:37474592","NCT Offshore A/S","NCT Offshore")]:
            co = dict(id="test", onboarding=key, aliases=[name])
            self.assertTrue(n.candidate(co, raw(short+" signs financing agreement"), NOW))
            self.assertFalse(n.candidate(dict(co,onboarding="other"),raw(short+" signs financing agreement"),NOW))

    def test_museum_removed_from_fresh_and_retained_results(self):
        company = dict(id="kistefos",aliases=["Kistefos","Kistefos AS"])
        self.assertTrue(n.candidate(company,raw("Kistefos AS announces financing"),NOW))
        self.assertTrue(n.candidate(dict(id="fiizk",aliases=["FiiZK"]),raw("FiiZK sells two systems"),NOW))
        for title in ("Kistefos 2027: Artistic Programme","Kistefos Museum announces exhibition"):
            self.assertFalse(n.candidate(company,raw(title),NOW))
            prior = {"items":[dict(id="old", title=title, company="kistefos", date=NOW.isoformat(),
                                   tier="named reference")]}
            self.assertFalse(n.collect({"companies":[company]},prior,self.fail,NOW,yield_turn=True)["items"])

    def test_only_selected_current_rows_prove_freshness(self):
        seed = {"companies":[COMP]}
        old = n.collect(seed, {}, lambda *a,**kw:[raw()], NOW)
        self.assertEqual(old["coverage"]["sit"]["freshReferenceIds"],[old["items"][0]["id"]])
        # A different, older version of the same URL loses to the retained one.
        earlier = raw(published="Tue, 24 Nov 2026 12:00:00 GMT")
        for doc in (n.collect(seed, old, lambda *a,**kw:[earlier], NOW+timedelta(hours=1)),
                    n.collect(seed, old, self.fail, NOW+timedelta(hours=1),yield_turn=True)):
            self.assertEqual(doc["coverage"]["sit"]["freshReferenceIds"],[])
            self.assertEqual(doc["coverage"]["sit"]["freshNamedReferences"],0)
            self.assertEqual(doc["items"],old["items"])

    def test_duplicate_queue_work_is_deferred_with_retained_coverage(self):
        import news_universe as nu
        from unittest.mock import Mock
        seed = {"companies":[COMP]+[{"id":str(i),"aliases":[f"Other {i}"]} for i in range(5)]}
        first = n.collect({"companies":[COMP]}, {}, lambda *a,**kw:[raw()], NOW)
        plan = {"share":2, "seen":[nu.rss_key("Swedish Implant Technology","en")]}
        fetch = Mock(return_value=[])
        result = n.collect(seed,first,fetch,NOW+timedelta(hours=1),plan=plan)
        self.assertEqual(plan["collision"], "unlisted")
        self.assertEqual([x.args[0] for x in fetch.call_args_list],["Other 0","Other 1"])
        self.assertEqual(result["rotation"], ["sit","2","3","4","0","1"])
        self.assertEqual(result["provider"]["deferred"],4)
        self.assertEqual(result["items"], first["items"])
        status=result["coverage"]["sit"]
        self.assertEqual((status["lastAttempt"],status["freshNamedReferences"]),(NOW.isoformat(),0))
        self.assertNotIn("rssPlan",json.dumps(result))
        fetch.reset_mock()
        n.collect(seed,result,fetch,NOW+timedelta(hours=2),plan={"share":2,"seen":[]})
        self.assertEqual(fetch.call_args_list[0].args[0], COMP["aliases"][0])

    def test_first_onboarded_search_without_prior_coverage(self):
        seed = {"companies":[dict(COMP,onboarding={"identity":"new"})]}
        current = n.collect(seed, {}, lambda *a, **kw:[raw()], NOW)
        self.assertEqual(current["coverage"]["sit"]["freshNamedReferences"],1)
        self.assertEqual(current["rotation"],["sit"])
        legacy = {"items":current["items"]}
        queued = n.collect(seed, legacy, self.fail, NOW, yield_turn=True)
        self.assertEqual(queued["items"],[])
        self.assertNotIn("lastSuccess",queued["coverage"]["sit"])

    def test_onboarding_change_discards_previous_identity_when_paused(self):
        old = n.collect({"companies":[COMP]}, {}, lambda *a,**kw:[raw()], NOW)
        seed = {"companies":[dict(COMP,onboarding={"identity":"changed"})]}
        doc = n.collect(seed, old, self.fail, NOW+timedelta(hours=1), shared_pause=NOW+timedelta(hours=2))
        self.assertEqual(doc["items"], [])
        self.assertNotIn("lastSuccess",doc["coverage"]["sit"])
        self.assertEqual(doc["coverage"]["sit"]["freshReferenceIds"],[])
        self.assertEqual(doc["provider"]["resumeAfter"],(NOW+timedelta(hours=2)).isoformat())

    def test_rotating_turn_retains_unlisted_evidence_and_queue(self):
        reg={"companies":[COMP]}
        prior=n.collect(reg,{},lambda *a,**kw:[raw()],NOW)
        saved=n.collect(reg,prior,self.fail,NOW+timedelta(hours=1),yield_turn=True)
        self.assertEqual(saved["provider"]["status"],"queued")
        self.assertEqual(saved["rotation"],prior["rotation"])
        self.assertEqual(saved["items"],prior["items"])
        self.assertEqual(saved["coverage"]["sit"]["lastSuccess"],NOW.isoformat())
        self.assertEqual(saved["coverage"]["sit"]["status"],"queued")
        self.assertEqual(saved["provider"]["attempted"],0)

    def test_skipped_turn_preserves_consecutive_throttle_count(self):
        def limit(*args, **kwargs):
            raise HTTPError("",429,"busy",{},None)
        reg={"companies":[COMP]}
        prior=n.collect(reg,{},limit,NOW)
        wait=n.collect(reg,prior,self.fail,NOW+timedelta(minutes=16),yield_turn=True)
        self.assertNotIn("resumeAfter",wait["provider"])
        self.assertEqual(wait["provider"]["failures"],1)
        later=NOW+timedelta(minutes=20)
        again=n.collect(reg,wait,limit,later)
        self.assertEqual(again["provider"]["resumeAfter"],(later+timedelta(minutes=30)).isoformat())

    def test_identity_and_safe_url(self):
        self.assertIsNotNone(n.candidate(COMP,raw(),NOW))
        for item in (raw("SIT wins a match"),raw(url="https://evil.example/rss/articles/fixture"),
                     raw(url="https://news.google.com@evil.example/rss/articles/fixture"),
                     raw(published="Thu, 26 Nov 2026 12:00:00 GMT"),
                     raw(published="Thu, 01 Oct 2026 12:00:00 GMT")):
            self.assertIsNone(n.candidate(COMP,item,NOW))
    def test_duplicates_and_failure_retains_dated_references(self):
        reg={"companies":[COMP]}
        doc=n.collect(reg,{},lambda *a,**k:[raw(),raw(url="https://news.google.com/rss/articles/second")],NOW)
        self.assertEqual(len(doc["items"]),1)
        self.assertEqual(doc["items"][0]["tier"],"named reference")
        def fail(*a,**k):raise OSError("fixture failure")
        recovered=n.collect(reg,doc,fail,NOW)
        self.assertEqual(recovered["items"],doc["items"])
        self.assertEqual(recovered["coverage"]["sit"]["status"],"unconfirmed")
        self.assertEqual(recovered["coverage"]["sit"]["freshNamedReferences"],0)
    def test_provider_503_stops_remaining_queries(self):
        calls=[]
        def fail(*a,**k):
            calls.append(a)
            raise HTTPError("",503,"fixture",{},None)
        doc=n.collect({"companies":[COMP,{"id":"other","aliases":["Other company"]}]},{},fail,NOW)
        self.assertEqual(len(calls),1)
        self.assertEqual(doc["coverage"]["sit"]["status"],"provider_http_error")
        self.assertEqual(doc["coverage"]["other"]["status"],"provider_skipped_after_error")
        self.assertEqual(doc["coverage"]["other"]["httpStatus"],503)
    def test_fair_rotation_past_outages_and_new_arrivals(self):
        reg = {"companies": [{"id": str(i), "aliases": ["Business "+str(i)]} for i in range(600)]}
        calls = []
        def limited(name, **kwargs):
            calls.append(name)
            raise HTTPError("", 429, "busy", {}, None)
        doc = n.collect(reg, {}, limited, NOW)
        for i in range(26):
            reg["companies"].insert(0, {"id": "extra"+str(i), "aliases": ["New "+str(i)]})
            doc = n.collect(reg, json.loads(json.dumps(doc)),
                            lambda name, **kw: calls.append(name) or [], NOW+timedelta(hours=2))
        self.assertEqual(calls[:600], ["Business "+str(i) for i in range(600)])
        self.assertIn("New 0", calls)
        self.assertEqual(len(doc["coverage"]), 626)

    def test_mixed_errors_keep_recovery_limit_and_dated_evidence(self):
        reg = {"companies":[COMP, {"id":"b","aliases":["Other business"]}]}
        prior = n.collect(reg, {}, lambda *a, **k: [raw()], NOW)
        prior["provider"].update(status="unavailable", failures=2)
        seen = []
        def failing(name, **kwargs):
            seen.append(name)
            if len(seen) == 1:
                raise OSError("interrupted")
            raise HTTPError("", 429, "busy", {}, None)
        first = n.collect(reg, prior, failing, NOW)
        self.assertEqual(first["provider"]["failures"], 2)
        next_run = NOW + timedelta(hours=1)
        second = n.collect(reg, first, failing, next_run)
        self.assertEqual(seen, [COMP["aliases"][0], "Other business"])
        self.assertEqual(second["provider"]["failures"], 3)
        self.assertEqual(second["provider"]["resumeAfter"], (next_run+timedelta(hours=1)).isoformat())
        self.assertEqual(second["items"], prior["items"])

    def test_exact_pause_and_single_probe_after_repeated_throttles(self):
        reg = {"companies": [COMP, {"id":"b", "aliases":["Other business"]}]}
        first = n.collect(reg, {}, lambda *a, **k: [raw()], NOW)
        deadline = NOW + timedelta(hours=2, microseconds=125000)
        first["provider"].update(status="cooldown", failures=6, resumeAfter=deadline.isoformat())
        paused = n.collect(reg, first, self.fail, deadline-timedelta(microseconds=1))
        self.assertEqual(paused["rotation"], first["rotation"])
        self.assertEqual(paused["items"], first["items"])
        self.assertEqual(paused["provider"]["failures"], 6)
        self.assertEqual(paused["provider"]["resumeAfter"], deadline.isoformat())
        yielded = n.collect(reg, paused, self.fail, deadline, yield_turn=True)
        self.assertEqual(yielded["rotation"], first["rotation"])
        seen = []
        def available(name, **kwargs):
            seen.append(name)
            return []
        probe = n.collect(reg, yielded, available, deadline)
        self.assertEqual(seen, [COMP["aliases"][0]])
        self.assertNotIn("recoveryProbe", paused["provider"])
        self.assertNotIn("recoveryProbe", yielded["provider"])
        self.assertEqual(probe["provider"]["status"], "recovered")
        self.assertIs(probe["provider"]["recoveryProbe"], True)
        resumed = n.collect(reg, probe, available, deadline + timedelta(minutes=1))
        self.assertEqual(resumed["provider"]["attempted"], 2)
        self.assertNotIn("recoveryProbe", resumed["provider"])
        self.assertEqual(probe["provider"]["deferred"], 1)
        self.assertEqual(probe["items"], first["items"])
        self.assertEqual(probe["coverage"]["sit"]["freshNamedReferences"], 0)
        self.assertEqual(probe["rotation"], ["b","sit"])
        calls = []
        def busy(name, **kwargs):
            calls.append(name)
            raise HTTPError("", 429, "busy", {"Retry-After":"40000"}, None)
        rejected = n.collect(reg, yielded, busy, deadline)
        self.assertEqual(len(calls), 1)
        self.assertEqual(rejected["provider"]["resumeAfter"], (deadline+timedelta(seconds=40000)).isoformat())
        self.assertNotIn("recoveryProbe", rejected["provider"])

    def test_cooldown_and_first_recovered_request(self):
        reg={"companies":[COMP,{"id":"other","aliases":["Other company"]}]}
        first=n.collect(reg,{},lambda *a,**kw:[raw()],NOW)
        def fail(*a,**kw):
            raise HTTPError("",503,"busy",{"Retry-After":"7200"},None)
        down=n.collect(reg,first,fail,NOW+timedelta(minutes=1))
        paused=n.collect(reg,down,self.fail,NOW+timedelta(hours=1))
        self.assertEqual(paused["rotation"],down["rotation"])
        self.assertEqual(paused["items"],first["items"])
        self.assertEqual(paused["provider"]["attempted"],0)
        self.assertEqual(paused["coverage"]["sit"]["lastSuccess"],NOW.isoformat())
        calls=[]
        healed=n.collect(reg,paused,lambda name,**kw:calls.append(name) or [],NOW+timedelta(hours=3))
        self.assertEqual(calls,["Other company","Swedish Implant Technology"])
        self.assertEqual(healed["provider"]["status"],"recovered")
        self.assertEqual(healed["coverage"]["sit"]["freshNamedReferences"],0)
        self.assertEqual(healed["items"],first["items"])
        self.assertEqual(healed["coverage"]["sit"]["lastSuccess"],(NOW+timedelta(hours=3)).isoformat())

    def test_malformed_rss_and_duplicate_results(self):
        import sources
        from unittest.mock import patch
        with patch.object(sources,"_get",return_value=b"<html/>"):
            with self.assertRaises(ValueError):
                sources.news("Test",strict=True)
        with patch.object(sources,"_get",return_value=b"<rss><channel/></rss>"):
            self.assertEqual(sources.news("Test",strict=True),[])
        result=n.collect({"companies":[COMP]}, {},lambda *a,**kw:[raw(),raw()], NOW)
        self.assertEqual(result["coverage"]["sit"]["freshNamedReferences"],1)

    def test_partial_overload_then_timeout(self):
        reg={"companies":[COMP,{"id":"other","aliases":["Other company"]}]}
        def fetch(name, **kw):
            if name=="Other company":
                raise HTTPError("",429,"retry",{"Retry-After":"Thu, 26 Nov 2026 18:00:00 GMT"},None)
            return [raw()]
        result=n.collect(reg,{},fetch,NOW)
        self.assertEqual(result["provider"]["status"],"partial")
        paused=n.collect(reg,result,self.fail,NOW+timedelta(hours=23))
        self.assertEqual(paused["provider"]["attempted"],0)
        def timeout(*a,**kw): raise TimeoutError()
        again=n.collect(reg,paused,timeout,NOW+timedelta(days=1))
        self.assertEqual(again["provider"]["status"],"unavailable")
        self.assertEqual(again["coverage"]["sit"]["lastSuccess"],NOW.isoformat())

    def test_changed_alias_drops_previous_references(self):
        first = n.collect({"companies":[COMP]}, {}, lambda *a, **k:[raw()], NOW)
        self.assertTrue(first["items"])
        changed = dict(COMP, aliases=["Another Company"])
        next_doc = n.collect({"companies":[changed]}, first, lambda *a, **k:[], NOW)
        self.assertFalse(next_doc["items"])

    def test_empty_is_not_verified_no_news(self):
        d=n.collect({"companies":[COMP]}, {}, lambda *a,**k:[],NOW)
        self.assertEqual(d["coverage"]["sit"]["status"],"no_usable_results_or_unconfirmed")
    def test_monumental_requires_robotics_context(self):
        company=next(c for c in json.loads(n.SEED.read_text(encoding="utf-8"))["companies"] if c["id"]=="monumental")
        self.assertIsNotNone(n.candidate(company,raw("Monumental Robotics expands fleet"),NOW))
        self.assertIsNone(n.candidate(company,raw("A monumental achievement for construction"),NOW))
        self.assertIsNone(n.candidate(company,raw("Monumental Sports announces new deal"),NOW))
    def test_reviewed_seed_covers_all_companies_and_assets(self):
        d=json.loads(n.SEED.read_text(encoding="utf-8"))
        self.assertEqual({x["id"] for x in d["companies"] if not x.get("onboarding")},{x["company"] for x in d["items"]})  # onboarded cards wait for approved sources
        self.assertEqual(len(d["items"]),29)
        self.assertEqual(len({x["id"] for x in d["items"]}),29)
        self.assertTrue(all(x["url"].startswith("https://") and x["date"]<=d["reviewed"] for x in d["items"]))
        manifest=json.loads((ROOT/"scripts/public-pages-manifest-v122.json").read_text())
        for path in (n.SEED,n.OUTPUT):self.assertIn(path.relative_to(ROOT).as_posix(),manifest["files"])
if __name__=="__main__":unittest.main()
