import json
import sys
import tempfile
import unittest
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
import news_universe as nu  # noqa: E402

NOW = datetime(2026, 12, 7, 9, 0, tzinfo=timezone.utc)


def repo(tmp):
    root = Path(tmp)
    (root / "data").mkdir()
    (root / "watchlist.json").write_text(json.dumps({"tickers": [{"ticker": "EQNR.OL"}]}))
    (root / "data/listing-coverage-v1.json").write_text(json.dumps({"records": [
        {"id": "EQNR.OL", "name": "Equinor", "venue": "Oslo", "group": "monitored"},
        {"id": "registry:XOSL:A", "name": "AASEN SPAREBANK", "venue": "Oslo", "group": "registry", "sector": "Banks"},
        {"id": "registry:XSTO:B", "name": "Framery Group AB (publ)", "venue": "Stockholm", "group": "registry"},
        {"id": "registry:XSTO:C", "name": "AB", "venue": "Stockholm", "group": "registry"},
    ]}))
    (root / "data/grid-listing-expansion-v1.json").write_text(json.dumps({"records": [
        {"id": "grid:XNYS:ETN", "name": "Eaton", "mic": "XNYS", "sector": "Grid"}]}))
    return root


def web(phrase, count, lang):
    return [
        {"title": f"{phrase} wins contract", "url": f"https://news.example/{phrase}/{lang}", "publisher": "Example",
         "published": "Sun, 06 Dec 2026 10:00:00 +0000", "lang": lang},
        {"title": f"{phrase} history", "url": f"https://news.example/{phrase}/old", "publisher": "Example",
         "published": "Mon, 02 Jun 2025 10:00:00 +0000", "lang": lang},
        {"title": "Ten stocks to buy", "url": "https://junk.example/x", "publisher": "Farm",
         "published": "Sun, 06 Dec 2026 11:00:00 +0000", "lang": lang, "junk": True},
    ]


def feeds():
    return [
        {"source": "newsweb", "issuerName": "AASEN SPAREBANK", "title": "Aasen Sparebank: Q4 results", "url": "https://newsweb.oslobors.no/message/1", "published": "2026-12-06T07:00:00Z", "regulatory": True},
        {"source": "mfn", "title": "Framery launches product", "url": "https://mfn.se/a/framery-group/framery-launches", "published": "Sun, 06 Dec 2026 08:00:00 +0000"},
        {"source": "mfn", "title": "Unknown issuer news", "url": "https://mfn.se/a/someone-else/x", "published": "Sun, 06 Dec 2026 08:00:00 +0000"},
        {"source": "newsweb", "issuerName": "AASEN SPAREBANK", "title": "Aasen Sparebank: mandatory notification of trade", "url": "https://newsweb.oslobors.no/message/2", "published": "2026-12-06T07:05:00Z"},
    ]


class NewsUniverseTests(unittest.TestCase):
    def setUp(self):
        # These standalone month/rotation tests do not have an hourly job.
        # Never pick up the CI host's RUNNER_TEMP across independent fixtures.
        from unittest.mock import patch
        self.enterContext(patch.object(nu, "primary_receipt_path", return_value=None))

    def test_malformed_headline_does_not_lose_a_later_pause(self):
        from datetime import timedelta
        from urllib.error import HTTPError
        batch = [dict(id=str(i), venue="New York", name=n)
                 for i, n in enumerate(("Alpha", "Bravo", "Charlie"))]
        calls, outcomes = [], {}
        gate = nu.NewsGate(NOW)

        def fetch(phrase, count, lang):
            calls.append(phrase)
            if phrase == "Bravo":
                raise HTTPError("", 429, "stop", {"Retry-After": "3800"}, None)
            good = web(phrase, count, lang)[0]
            return [dict(good, title=[]), dict(good, title=7), dict(good, url={}),
                    dict(good, publisher={}), dict(good, lang=[]), dict(good, url="\udc00"), good]

        result = nu.web_news(batch, fetch, NOW, workers=1, outcomes=outcomes,
                             gate=gate, request_limit=3, plan={"share": 3, "seen": []})
        self.assertEqual(calls, ["Alpha", "Bravo"])
        self.assertEqual(gate.until, NOW + timedelta(seconds=3800))
        self.assertEqual(outcomes, {"0": "retry", "1": "retry", "2": "deferred"})
        self.assertEqual([r["ticker"] for r in result], ["0"])

    def test_rotating_latest_valid_duplicate_per_listing(self):
        batch = [dict(id=str(i), venue="New York", name=name)
                 for i, name in enumerate(("Alpha", "Bravo"))]
        def fetch(phrase, count, lang):
            row = dict(web(phrase, count, lang)[0], url="https://news.example/shared")
            return [dict(row, published="2026-12-06T14:00:00+05:00", title="Older"),
                    dict(row, published="2026-12-06T07:00:00-04:00", title="Rounded"),
                    dict(row, published="2026-12-06T11:00:00.1Z"),
                    dict(row, published="2026-12-20T10:00:00Z", title="Future"),
                    dict(row, published="invalid", title="Invalid")]

        outcomes = {}
        result = nu.web_news(batch, fetch, NOW, workers=1, outcomes=outcomes)
        self.assertEqual([(r["ticker"], r["published"]) for r in result],
                         [("0", "2026-12-06T11:00:00Z"), ("1", "2026-12-06T11:00:00Z")])
        self.assertEqual(outcomes, {"0": "retry", "1": "retry"})
        self.assertEqual([r["headline"] for r in result], ["Alpha wins contract", "Bravo wins contract"])

    def test_universe_excludes_hourly_scan_companies(self):
        with tempfile.TemporaryDirectory() as d:
            ids = [c["id"] for c in nu.universe(repo(d))]
        self.assertNotIn("EQNR.OL", ids)
        self.assertEqual(sorted(ids), ["grid:XNYS:ETN", "registry:XOSL:A", "registry:XSTO:B", "registry:XSTO:C"])

    def test_names(self):
        self.assertEqual(nu.strip_legal("Framery Group AB (publ)"), "framery group")
        self.assertEqual(nu.search_name("AASEN SPAREBANK ASA"), "Aasen Sparebank")

    def test_disclosures_match_exchange_issuer_exactly_and_flag_routine(self):
        with tempfile.TemporaryDirectory() as d:
            out = nu.finish(nu.disclosures(nu.universe(repo(d)), feeds(), NOW))
        by_url = {x["url"]: x for x in out}
        self.assertEqual(len(out), 3)  # the unknown issuer is never guessed
        q4 = by_url["https://newsweb.oslobors.no/message/1"]
        self.assertEqual((q4["ticker"], q4["identityTier"], q4["category"], q4["routine"]), ("registry:XOSL:A", "issuer_verified", "Earnings / results", False))
        self.assertTrue(by_url["https://newsweb.oslobors.no/message/2"]["routine"])
        self.assertEqual(by_url["https://mfn.se/a/framery-group/framery-launches"]["ticker"], "registry:XSTO:B")

    def test_run_keeps_a_month_appends_once_and_rotates(self):
        with tempfile.TemporaryDirectory() as d:
            root = repo(d)
            first = nu.run(NOW, root, web, feeds, batch_size=2)
            month = json.loads((root / "data/news-universe/2026-12.json").read_text(encoding="utf-8"))
            self.assertFalse(any("history" in x["headline"] for x in month["items"]))  # older than a month
            self.assertFalse(any("Ten stocks" in x["headline"] for x in month["items"]))  # junk
            self.assertNotIn("registry:XSTO:C", first["batch"] + [x["ticker"] for x in month["items"] if x["type"] == "news"])
            count = len(month["items"])
            second = nu.run(NOW, root, web, feeds, batch_size=2)
            self.assertTrue(set(first["batch"]).isdisjoint(second["batch"]))  # next run searches the others
            again = json.loads((root / "data/news-universe/2026-12.json").read_text(encoding="utf-8"))
            ids = [x["id"] for x in again["items"]]
            self.assertEqual(len(ids), len(set(ids)))
            self.assertGreaterEqual(len(ids), count)
            latest = json.loads((root / "data/news-universe/latest.json").read_text(encoding="utf-8"))
            self.assertTrue(all(set(x) >= {"ticker", "headline", "url", "published", "identityTier", "category"} for x in latest["items"]))
            index = json.loads((root / "data/news-universe/index.json").read_text(encoding="utf-8"))
            self.assertEqual(index["listings"], 4)
            self.assertEqual(index["checkedOnce"], 3)
            self.assertEqual(index["queries"]["registry:XSTO:C"]["status"], "needs_search_alias")

    def test_partial_failure_does_not_refresh_success(self):
        from datetime import timedelta
        with tempfile.TemporaryDirectory() as d:
            root = repo(d)
            first = nu.run(NOW, root, web, feeds, batch_size=10)["index"]
            def fail(phrase, count, lang):
                if lang == "no":
                    raise TimeoutError
                return []
            result = nu.run(NOW + timedelta(hours=1), root, fail, feeds, batch_size=10)["index"]
            key = "registry:XOSL:A"
            self.assertEqual(result["checked"][key], first["checked"][key])
            self.assertEqual(result["queries"][key]["status"], "retry")
            self.assertNotEqual(result["queries"][key]["attempted"], first["checked"][key])


class DisclosureHealthTests(unittest.TestCase):
    def test_strict_adapters_reject_broken_but_accept_empty_feeds(self):
        import sources
        from unittest.mock import patch
        for adapter, empty in [(sources.newsweb, b'{"data":{"messages":[]}}'),
                               (sources.mfn, b'<rss><channel/></rss>')]:
            with patch.object(sources, "_get", side_effect=TimeoutError):
                with self.assertRaises(TimeoutError):
                    adapter(strict=True)
                self.assertEqual(adapter(), [])
            with patch.object(sources, "_get", return_value=empty):
                self.assertEqual(adapter(strict=True), [])
            with patch.object(sources, "_get", return_value=b'<html/>' if adapter is sources.mfn else b'{}'):
                with self.assertRaises(ValueError):
                    adapter(strict=True)

    def test_partial_outage_preserves_disclosures(self):
        def broken():
            raise TimeoutError
        with tempfile.TemporaryDirectory() as d:
            root = repo(d)
            result = nu.run(NOW, root, lambda *args: [], {"mfn": broken, "newsweb": feeds})
            self.assertEqual(result["index"]["exchangeFetch"], "partial")
            self.assertEqual(result["index"]["exchangeSources"]["mfn"], {"status":"retry"})
            self.assertGreater(sum(result["added"].values()), 0)
            empty = nu.run(NOW, root, web, {"mfn": lambda: [], "newsweb": lambda: []})
            self.assertEqual(empty["index"]["exchangeFetch"], "empty")

    def test_future_disclosures_excluded(self):
        with tempfile.TemporaryDirectory() as d:
            companies = nu.universe(repo(d))
            self.assertFalse(nu.disclosures(companies, [dict(x, published="2099-12-01") for x in feeds()], NOW))


class OfficialEvidenceTests(unittest.TestCase):
    listed = dict(id="eq", listingIds=["eq"], kind="listed", name="Equinor", isin="NO0010096985")
    private = dict(id="unlisted:saga", listingIds=[], kind="unlisted", name="Saga Robotics AS",
                   members=["entity:NO:916922140"], country="NO")

    @staticmethod
    def registry(url):
        if "brreg.no" in url:
            return dict(organisasjonsnummer="916922140", organisasjonsform={"kode": "AS"},
                        registrertIForetaksregisteret=True, konkurs=False, underAvvikling=False,
                        navn="SAGA ROBOTICS AS", naeringskode1={"kode": "28.300"},
                        address="must not propagate")
        return {"meta": {"pagination": {"total": 1}}, "data": [
            {"id": "OW6OFBNCKXC4US5C7523", "attributes": {"registration": {"status": "ISSUED"},
             "entity": {"legalName": {"name": "EQUINOR ASA"}, "status": "ACTIVE",
                        "category": "GENERAL"}}}]}

    def test_independent_identifier_replay_is_private_and_share_class_specific(self):
        from copy import deepcopy
        company = dict(self.listed, isin=None, mic="XOSL")
        inventory = dict(id="eq", mic="XOSL", figi="BBG000NSV6T3")
        lead = dict(listingId="eq", mic="XOSL", figi=inventory["figi"], isin=self.listed["isin"],
                    lei="OW6OFBNCKXC4US5C7523", status="exact_candidate_join")
        directory = {"companies": [company, dict(id="u", kind="unlisted", listingIds=[])]}
        unchanged = deepcopy(directory)
        def outage(_):
            raise TimeoutError
        self.assertEqual(nu.review_missing_keys(directory, [inventory], [lead], outage)["eq"],
                         {"status":"retry"})
        for malformed in (None, {}, {'meta':{'pagination':{'total':1}},'data':[{}]}):
            self.assertEqual(nu.review_missing_keys(directory, [inventory], [lead],
                             lambda url: malformed)['eq'], {'status':'retry'})
        def run(rows, candidates):
            return nu.review_missing_keys(directory, rows, candidates, self.registry)
        result = run([inventory], [lead])
        self.assertEqual(result["eq"]["status"], "review_exact_listing")
        self.assertEqual(result["u"]["status"], "needs_identity_review")
        self.assertEqual(directory, unchanged)
        for override in (dict(mic="XSTO"), dict(lei="invalid"), dict(status="unresolved"),
                         dict(figi="BBG000BG96K6")):
            self.assertNotIn("isin", run([inventory], [dict(lead, **override)])["eq"])
        self.assertNotIn("isin", run([inventory,dict(inventory,id="other")], [lead])["eq"])
        self.assertNotIn("isin", run([inventory], [lead,dict(lead,isin="SE0000108656")])["eq"])
        company["listingIds"] = ["eq","alt"]
        alt = dict(inventory, id="alt", isin=self.listed["isin"])
        related = run([alt], [dict(lead, listingId="alt")])["eq"]
        self.assertEqual((related["status"], related["listingId"]), ("review_related_class","alt"))
        self.assertIsNone(company["isin"])
        self.assertNotIn("isin", run([dict(alt, isin=None)], [dict(lead, listingId="alt")])["eq"])

    def test_state_enterprises_require_explicit_forms_and_exact_names(self):
        for suffix, code in (("SF", "SF"), ("HF", "SÆR")):
            c = dict(self.private, name="Test " + suffix)
            doc = dict(self.registry("brreg.no"), navn=c["name"], organisasjonsform={"kode":code})
            target = nu.official_target(c)
            self.assertTrue(nu.official_match(c, target, doc))
            for bad in (dict(doc, navn="Other " + suffix), dict(doc, konkurs=True),
                        dict(doc, organisasjonsform={"kode":"ENK"}), dict(doc, underAvvikling=True)):
                self.assertIsNone(nu.official_match(c, target, bad))
            other = dict(c, name="Other")
            self.assertIsNone(nu.official_match(other, target, dict(doc, navn="Other")))

    def test_exact_issuer_and_private_registration_only(self):
        from company_history import registry_facts
        directory = {"companies": [self.listed, self.private,
                                  dict(id="1x", kind="unlisted", name="1X Technologies")]}
        result = nu.official_cycle(directory, {}, NOW, self.registry)
        self.assertNotIn("must not propagate", json.dumps(result))
        rows = result["records"]
        self.assertEqual(rows["1x"]["status"], "needs_identity_review")
        self.assertEqual(registry_facts(self.listed, rows["eq"], NOW.date())["lei"], "OW6OFBNCKXC4US5C7523")
        row = rows["unlisted:saga"]
        self.assertEqual(registry_facts(self.private, row, NOW.date())["industryCode"], "28.300")
        self.assertIsNone(registry_facts(dict(self.private, members=[]), row, NOW.date()))
        self.assertIsNone(registry_facts(self.private, dict(row, matched="2027-01-01"), NOW.date()))

    def test_collision_and_ambiguous_provider(self):
        docs = [self.listed, dict(self.listed, id="other")]
        report = nu.official_cycle({"companies": docs}, {}, NOW, self.fail)
        self.assertTrue(all(v["status"] == "needs_identity_review" for v in report["records"].values()))
        data = self.registry("")
        data["meta"]["pagination"]["total"] = 2
        self.assertIsNone(nu.official_match(self.listed, nu.official_target(self.listed), data))
        data["meta"]["pagination"]["total"] = 1
        data["data"][0]["attributes"]["registration"]["status"] = "LAPSED"
        self.assertIsNone(nu.official_match(self.listed, nu.official_target(self.listed), data))
        self.assertIsNone(nu.official_match(self.private, nu.official_target(self.private),
                                            dict(self.registry("brreg.no"), organisasjonsnummer="000000000")))

    def test_international_registration_requires_name_jurisdiction_and_number(self):
        c = dict(id="fixture", kind="unlisted", country="FR", name="Example SAS",
                 members=["entity:FR:812878742"])
        doc = self.registry("")
        e = doc["data"][0]["attributes"]["entity"]
        e.update(legalName={"name": "Example SAS"}, jurisdiction="FR", registeredAs="812 878 742")
        self.assertTrue(nu.official_match(c, nu.official_target(c), doc))
        for field, value in (("jurisdiction", "IT"), ("registeredAs", "812878741"),
                             ("legalName", {"name": "Unrelated SAS"})):
            old = e[field]
            e[field] = value
            self.assertIsNone(nu.official_match(c, nu.official_target(c), doc))
            e[field] = old

    def test_complete_result_set_requires_one_exact_registration(self):
        from copy import deepcopy
        company = dict(self.private, name="Nord Tools AB", country="SE", members=["entity:SE:1234567890"])
        target = nu.official_target(company)
        doc = self.registry("")
        item = doc["data"][0]
        item["attributes"]["entity"].update(legalName={"name":"Nord Tools AB (publ)"},
                                             jurisdiction="SE", registeredAs="123456-7890")
        other = deepcopy(item)
        other["attributes"]["entity"]["registeredAs"] = "123456-7891"
        doc["meta"]["pagination"]["total"] = 2
        doc["data"].insert(0, other)
        self.assertTrue(nu.official_match(company, target, doc))
        doc["meta"]["pagination"]["total"] = 3
        self.assertIsNone(nu.official_match(company, target, doc))
        doc["meta"]["pagination"]["total"] = 2
        other["attributes"]["entity"]["registeredAs"] = "123456-7890"
        self.assertIsNone(nu.official_match(company, target, doc))

    def test_private_french_registration_cannot_confirm_a_listing(self):
        company = dict(self.private, name="Essai SAS", country="FR", members=["entity:FR:812878742"])
        row = dict(siren="812878742", nom_raison_sociale="ESSAI", etat_administratif="A",
                   nature_juridique="5710",date_mise_a_jour="2026-10-10T00:00:00")
        def check(data):
            return nu.french_register_review(company, {"total_results":1,"results":[data]}, NOW.date())
        self.assertEqual(check(row)["status"],"review_registration")
        self.assertNotIn("listing",check(row))
        for bad in (dict(siren="123456789"),dict(nom_raison_sociale="Different"),
                    dict(nature_juridique="5720"),dict(etat_administratif="C"),dict(date_mise_a_jour="2099-01-01")):
            self.assertIsNone(check(dict(row, **bad)))

    def test_mixed_queue_and_separate_provider_outage(self):
        from urllib.error import HTTPError
        directory = {"companies":[self.listed,dict(self.listed,id="two",isin="US0378331005"),self.private]}
        def outage(url):
            if "brreg.no" in url:
                return self.registry(url)
            raise HTTPError(url,503,"retry",{},None)
        report = nu.official_cycle(directory, {}, NOW, outage, 2)
        self.assertEqual(report["records"]["unlisted:saga"]["status"], "matched")
        self.assertEqual(report["records"]["two"]["status"], "queued")
        self.assertEqual(report["records"]["eq"]["status"], "retry")
        next_run = nu.official_cycle(directory, report, NOW, self.fail)
        self.assertEqual(next_run["rotation"][0],"two")

    def test_rss_cooldown_keeps_other_disclosures_running(self):
        with tempfile.TemporaryDirectory() as d:
            root = repo(d)
            (root/"data/unlisted-news-latest-n41.json").write_text(json.dumps({
                "provider":{"resumeAfter":"2026-12-07T10:00:00Z"}}))
            first = nu.run(NOW,root,self.fail,feeds)
            self.assertEqual(first["batch"],[])
            self.assertEqual(first["index"]["exchangeFetch"],"received")
            self.assertEqual(first["index"]["queries"],{})
            self.assertTrue(sum(first["added"].values()))

    def test_polish_form_is_limited_to_the_exact_security(self):
        company = dict(self.listed, name="Test S.A.", country="PL", mic="XWAR", isin="PLELEKT00016")
        target = nu.official_target(company)
        doc = self.registry("")
        legal = doc["data"][0]["attributes"]["entity"]["legalName"]
        legal["name"] = "TEST SPÓŁKA AKCYJNA"
        self.assertTrue(nu.official_match(company, target, doc))
        for bad in (dict(mic="XSTO"), dict(country="DE"), dict(name="Other S.A.")):
            self.assertIsNone(nu.official_match(dict(company, **bad), target, doc))
        legal["name"] = "TEST GROUP SPÓŁKA AKCYJNA"
        self.assertIsNone(nu.official_match(company, target, doc))

    def test_existing_listing_first_queue_does_not_starve_unlisted(self):
        second = dict(self.listed, id="two", isin="US0378331005")
        directory = {"companies":[self.listed,second,self.private]}
        prior = {"rotation":["eq","two","unlisted:saga"]}
        state = nu.official_cycle(directory, prior, NOW, self.registry, 2)
        self.assertEqual(state["records"]["unlisted:saga"]["status"],"matched")
        self.assertEqual(state["rotation"],["two"])

    def test_official_notices_need_approved_page_unique_number_and_exact_entity(self):
        company = dict(self.private, members=[], name="Saga Robotics")
        page = "https://example.org/legal"
        pages = {company["id"]:page}
        def verify(text, lookup=self.registry, issuer=company, url=page):
            return nu.review_issuer_notice(issuer,url,text,pages,lookup,NOW.date())
        info = "Org.no: 916 922 140"
        self.assertEqual(verify(info)["status"],"review_registration")
        self.assertEqual(company["members"],[])
        self.assertIsNone(verify(info,self.fail,url=page+"-fake"))
        self.assertIsNone(verify(info+" SIREN: 123456789",self.fail))
        self.assertIsNone(verify(info,self.fail,issuer=dict(company,kind="listed")))
        self.assertIsNone(verify(info,self.fail,issuer=dict(company,country="FR")))
        self.assertIsNone(verify(info,issuer=dict(company,name="Other")))
        self.assertIsNone(verify("random 916 922 140",self.fail))
        fr = dict(company,country=None,name="Atelier")
        response = dict(total_results=1,results=[dict(siren="812878742",nom_raison_sociale="ATELIER",
                        etat_administratif="A", nature_juridique="5710",date_mise_a_jour="2026-10-10")])
        for prefix in ("(R.C.S.) de Paris sous le numéro ", "(RCS) under number "):
            self.assertEqual(verify(prefix+"812 878 742",lambda url:response,fr)["status"],"review_registration")

    def test_search_throttling_and_delayed_response(self):
        from datetime import timedelta
        from urllib.error import HTTPError
        calls = []
        def limited(*args):
            calls.append(args)
            raise HTTPError("",429,"retry",{"Retry-After":"1800"},None)
        gate = nu.NewsGate(NOW, lambda: NOW + timedelta(minutes=5))
        with tempfile.TemporaryDirectory() as d:
            root = repo(d)
            batch = nu.universe(root)
            outcomes = {}
            nu.web_news(batch, limited, NOW, workers=1, outcomes=outcomes, gate=gate)
            self.assertEqual(len(calls),1)
            self.assertNotIn("complete",outcomes.values())
            self.assertIn("deferred",outcomes.values())
            self.assertEqual(gate.until, NOW+timedelta(minutes=35))
            result = nu.run(NOW,root,limited,feeds)
            self.assertTrue(result["index"]["webResumeAfter"])
            self.assertEqual(nu.run(NOW,root,self.fail,feeds)["batch"],[])

    def test_primary_receipt_binds_scan_and_language_results(self):
        import sources
        from unittest.mock import patch
        with tempfile.TemporaryDirectory() as d:
            root=repo(d)
            registry=dict(generation=5,payloadHash="fixture",signed=True)
            (root/"data/onboarding-registry.json").write_text(json.dumps(registry))
            path=root/"progress.json"
            entries=[dict(ticker="A.OL",name="Never print this"),dict(ticker="B.OL",name="Other")]
            jobs=[(e["name"],sources.primary_locales(e,[])) for e in entries]
            stamp=NOW.isoformat()
            def states(receipt):
                return sources.primary_search_states(receipt,entries,[],stamp,registry)
            def run():
                result={}
                sources.news_everywhere(jobs,workers=1,scan_scope=(entries,[],stamp),audit=result)
                published=json.loads(path.read_text())
                self.assertNotIn("scanScope",published)
                self.assertNotIn("outcomes",published)
                self.assertEqual(published["rotation"],result["rotation"])
                self.assertNotIn("Never print this",str(result))
                self.assertNotIn("A.OL",str(result))
                self.assertEqual(len(result["outcomes"]),4)
                return result
            with patch.object(nu,"ROOT",root),patch.object(nu,"primary_receipt_path",return_value=path), \
                    patch.object(nu,"shared_news_pause",return_value=None) as pause, \
                    patch.object(sources,"news",side_effect=[[],[{}],[],OSError("private")]) as provider:
                result=run()
                self.assertEqual(states(result),{"A.OL":"empty","B.OL":"partial"})
                for delta in (dict(outcomes="EEEE"),dict(empty=True),dict(rotation=[]),dict(scanScope="bad")):
                    self.assertEqual(states(dict(result,**delta)),{})
                entries[0]["isin"]="changed"
                self.assertEqual(states(result),{})
                entries[0].pop("isin")
                provider.side_effect=[OSError(),[],OSError(),[{}]]
                self.assertEqual(states(run()),{"A.OL":"failed","B.OL":"nonempty"})
                pause.return_value=NOW
                self.assertEqual(set(states(run()).values()),{"cooldown"})
                pause.return_value=None
                with patch.object(nu,"first_queue",return_value="rotating"):
                    self.assertEqual(set(states(run()).values()),{"deferred"})
                self.assertEqual(provider.call_count,8)

    def test_news_failure_logs_no_query_details(self):
        import sources, io, contextlib
        from unittest.mock import patch
        output=io.StringIO()
        with patch.object(sources,"_get",side_effect=ValueError("confidential")),contextlib.redirect_stdout(output):
            with self.assertRaises(ValueError):
                sources.news("private phrase",strict=True)
        self.assertNotIn("private",output.getvalue())
        self.assertNotIn("confidential",output.getvalue())


    def test_backpressure_shares_capacity_without_losing_turns(self):
        from unittest.mock import patch
        import os, sources
        with tempfile.TemporaryDirectory() as d, patch.dict(os.environ,
                {"GITHUB_ACTIONS":"true","GITHUB_RUN_ID":"13","RUNNER_TEMP":d}):
            root = repo(d)
            prior = root / "data/unlisted-news-latest-n41.json"
            prior.write_text(json.dumps({"provider":{"failures":6,"status":"queued"}}))
            with patch.object(nu, "ROOT", root), patch.object(sources,"news",return_value=[]) as provider:
                jobs = [("Issuer %d" % i, ["en"]) for i in range(90)]
                sources.news_everywhere(jobs)
                self.assertEqual(provider.call_count,1)
                progress = nu.load(nu.primary_receipt_path(), {})
                self.assertEqual(progress["deferred"],89)
                exchanges = []
                result = nu.run(NOW, root, web, lambda: exchanges.append("ok") or [])
                self.assertEqual(len(result["batch"]),1)
                self.assertEqual(exchanges,["ok"])
                self.assertEqual(result["index"]["rotation"][-1:], result["batch"])

    def test_interrupted_unlisted_run_keeps_turn_after_rotating_contact(self):
        import os
        from datetime import timedelta
        from unittest.mock import patch
        with tempfile.TemporaryDirectory() as d, patch.dict(os.environ,
                {"GITHUB_ACTIONS":"true","GITHUB_RUN_ID":"99","RUNNER_TEMP":d}):
            root = repo(d)
            index = root / "data/news-universe/index.json"
            index.parent.mkdir(exist_ok=True)
            index.write_text(json.dumps({"nextSearchQueue":"unlisted"}))
            nu.primary_receipt_path().write_text(json.dumps({"at":NOW.isoformat(),"status":"queued","attempted":0}))
            # The optional step stopped before replacing a prior job's failure.
            stale = {"attemptedAt":(NOW-timedelta(hours=2)).isoformat(),
                     "provider":{"attempted":1, "resumeAfter":(NOW-timedelta(hours=1)).isoformat()}}
            (root/"data/unlisted-news-latest-n41.json").write_text(json.dumps(stale))
            result = nu.run(NOW, root, web, feeds)
            self.assertGreater(result["index"]["checkedOnce"], 0)
            self.assertEqual(result["index"]["nextSearchQueue"],"unlisted")

    def test_empty_recovery_queue_yields_to_primary(self):
        from unittest.mock import patch
        with tempfile.TemporaryDirectory() as d:
            root = repo(d)
            path = root/"receipt.json"
            path.write_text(json.dumps({"at": NOW.isoformat(), "status":"queued"}))
            (root/"data/unlisted-news-latest-n41.json").write_text(json.dumps({
                "attemptedAt":NOW.isoformat(), "provider":{"attempted":0,"deferred":0}}))
            with patch.object(nu, "primary_receipt_path", return_value=path):
                for queue in ("unlisted", "rotating"):
                    index = {"listings":0}
                    nu.attach_search_progress(index, {"nextSearchQueue":queue}, root, nu.NewsGate(NOW))
                    self.assertEqual(index["nextSearchQueue"], "primary")

    def test_unlisted_recovery_defers_only_this_jobs_rotating_web_batch(self):
        from datetime import timedelta
        from unittest.mock import patch, Mock
        import unlisted_news_n41 as un
        with tempfile.TemporaryDirectory() as d:
            root = repo(d)
            receipt = root / "receipt.json"
            snap = root / "data/unlisted-news-latest-n41.json"
            index = root / "data/news-universe/index.json"
            index.parent.mkdir(exist_ok=True)
            order = [c["id"] for c in nu.universe(root)]
            index.write_text(json.dumps({"rotation":order, "nextSearchQueue":"unlisted"}))

            def start(t):
                receipt.write_text(json.dumps({"at":t.isoformat(), "status":"queued", "attempted":0}))

            edge = NOW + timedelta(microseconds=500001)
            reg = {"companies":[{"id":k, "aliases":[k]} for k in ("One", "Two")]}
            prior = {"provider":{"status":"queued", "failures":6}}
            probe = Mock(return_value=[])
            data = un.collect(reg, prior, probe, edge)
            probe.assert_called_once()
            snap.write_text(json.dumps(data))
            with patch.object(nu, "primary_receipt_path", return_value=receipt):
                start(NOW)
                rss = Mock(side_effect=web)
                result = nu.run(edge, root, rss, feeds)
                rss.assert_not_called()
                self.assertFalse(nu.recovered_this_scan(root, NOW))
                self.assertEqual(result["batch"], [])
                self.assertEqual(result["index"]["rotation"], order)
                self.assertEqual(result["index"]["queries"], {})
                self.assertEqual(result["index"]["exchangeFetch"], "received")
                self.assertNotIn("webResumeAfter", result["index"])
                self.assertEqual(result["index"]["nextSearchQueue"], "primary")
                self.assertFalse(nu.recovered_this_scan(root, edge, result["index"]))
                later = edge + timedelta(microseconds=1)
                start(later)
                self.assertFalse(nu.recovered_this_scan(root, edge))
                self.assertFalse(nu.recovered_this_scan(root, later))
                self.assertTrue(nu.run(later, root, rss, feeds)["batch"])
                self.assertTrue(rss.called)

    def test_shared_pause_expires_before_unlisted_then_recurs(self):
        import os
        from datetime import timedelta
        from unittest.mock import patch
        from urllib.error import HTTPError
        import unlisted_news_n41 as un
        with tempfile.TemporaryDirectory() as d, patch.dict(os.environ,
                {"GITHUB_ACTIONS":"true","GITHUB_RUN_ID":"98","RUNNER_TEMP":d}):
            root = repo(d)
            index = root / "data/news-universe/index.json"
            index.parent.mkdir(exist_ok=True)
            edge = NOW + timedelta(microseconds=499500)
            index.write_text(json.dumps({"nextSearchQueue":"unlisted","webResumeAfter":edge.isoformat()}))
            nu.primary_receipt_path().write_text(json.dumps({"at":NOW.isoformat(),"status":"cooldown","attempted":0}))
            self.assertEqual(nu.shared_news_pause(root,NOW),edge)
            self.assertIsNone(nu.shared_news_pause(root,edge))
            def limited(*args, **kwargs):
                raise HTTPError("",429,"busy",{"Retry-After":"3900"},None)
            snap = un.collect({"companies":[{"id":"one","aliases":["One Company"]}]}, {}, limited, edge)
            (root/"data/unlisted-news-latest-n41.json").write_text(json.dumps(snap))
            result = nu.run(edge,root,self.fail,feeds)
            self.assertEqual(result["batch"],[])
            self.assertEqual(result["index"]["nextSearchQueue"],"rotating")
            self.assertEqual(result["index"]["webResumeAfter"],(edge+timedelta(seconds=3900)).isoformat())
            self.assertEqual(result["index"]["exchangeFetch"],"received")

    def test_deadline_between_steps_and_interrupted_unlisted_step(self):
        from datetime import timedelta
        from unittest.mock import patch
        with tempfile.TemporaryDirectory() as d:
            root = repo(d)
            path = root/"receipt.json"
            unlisted = root/"data/unlisted-news-latest-n41.json"
            prior = {"nextSearchQueue":"unlisted"}
            def joined(state, observed, rotated=False, attempted=1):
                path.write_text(json.dumps({"status":state, "at":NOW.isoformat()}))
                unlisted.write_text(json.dumps({"attemptedAt":observed.isoformat(),
                    "provider":{"attempted":attempted,"resumeAfter":(NOW+timedelta(hours=1)).isoformat()}}))
                index = {}
                with patch.object(nu, "primary_receipt_path", return_value=path):
                    nu.attach_search_progress(index, prior, root, nu.NewsGate(NOW), rotated=rotated)
                return index["nextSearchQueue"]
            self.assertEqual(joined("cooldown", NOW+timedelta(seconds=1)), "rotating")
            self.assertEqual(joined("queued", NOW-timedelta(microseconds=1)), "unlisted")
            self.assertEqual(joined("cooldown", NOW, attempted=0), "unlisted")
            self.assertEqual(joined("cooldown", NOW, rotated=True, attempted=0), "unlisted")
            self.assertEqual(joined("cooldown", NOW, rotated=True), "primary")

    def test_single_primary_worker_during_recovery(self):
        from unittest.mock import patch
        from urllib.error import HTTPError
        import os, sources
        with tempfile.TemporaryDirectory() as d, patch.dict(os.environ,
                {"GITHUB_ACTIONS":"true","GITHUB_RUN_ID":"12","RUNNER_TEMP":d}):
            root = repo(d)
            index = root / "data/news-universe/index.json"
            index.parent.mkdir(exist_ok=True)
            index.write_text(json.dumps({"primarySearch":{"status":"cooldown"}}))
            jobs = [("Issuer %d" % i, ["en"]) for i in range(90)]
            with patch.object(nu, "ROOT", root), patch.object(sources,"news",
                    side_effect=HTTPError("",429,"busy",{"Retry-After":"3600"},None)) as provider:
                sources.news_everywhere(jobs)
                self.assertEqual(provider.call_count,1)
                fresh = nu.load(nu.primary_receipt_path(), {})
                self.assertEqual((fresh["attempted"],fresh["deferred"]), (1,89))
                self.assertTrue(fresh["throttled"])

    def test_adaptive_budget_and_turns_across_three_real_runner_steps(self):
        import os, sources, unlisted_news_n41 as un
        from unittest.mock import patch, Mock
        from datetime import timedelta
        from urllib.error import HTTPError
        with tempfile.TemporaryDirectory() as d, patch.dict(os.environ,
                {"GITHUB_ACTIONS":"true","GITHUB_RUN_ID":"109","RUNNER_TEMP":d}):
            root = repo(d)
            index = root / "data/news-universe/index.json"
            index.parent.mkdir()
            index.write_text(json.dumps({"primarySearch":{"status":"cooldown"}}))
            snap = root / "data/unlisted-news-latest-n41.json"
            seed = root / "data/seed.json"
            snap.write_text("{}")
            seed.write_text(json.dumps({"companies":[{"id":str(i), "aliases":[f"Unlisted {i}"]} for i in range(25)]}))
            jobs = [(f"Issuer {i}", ["en"]) for i in range(100)]
            companies = [dict(id=f"X{i:02d}", name=f"Listed {i}", venue="Oslo") for i in range(40)]
            with patch.object(nu, "ROOT", root), patch.object(nu, "universe", return_value=companies), \
                    patch.multiple(un, ROOT=root, SEED=seed, OUTPUT=snap), \
                    patch.object(sources, "news", return_value=[]) as primary:
                for step, (a,b,c) in enumerate([(4,2,2),(4,3,2),(4,3,2),(4,3,2)]):
                    primary.reset_mock()
                    sources.news_everywhere(jobs)
                    self.assertEqual(primary.call_count, a)
                    un.main()
                    self.assertEqual(primary.call_count, a+b)
                    at = datetime.now(timezone.utc)
                    web_calls = Mock(return_value=[])
                    current = nu.run(at, root, web_calls, feeds, batch_size=40)["index"]
                    self.assertEqual(web_calls.call_count, c)  # Never split a multilingual issuer.
                    self.assertEqual(current["primarySearch"]["deferred"], 100-a)
                    self.assertEqual(current["exchangeFetch"], "received")
                    self.assertNotIn("rssPlan", json.dumps(current))
                    if step == 0:
                        self.assertEqual(current["checkedOnce"], 1)
                        self.assertEqual(current["rotation"][:-1], [c["id"] for c in companies[1:]])
                        self.assertEqual(nu.load(snap,{})["rotation"][0], "2")

                # A refusal on request 6 stops the job before the rotating step.
                primary.reset_mock()
                primary.side_effect = [[] for _ in range(5)] + [HTTPError("",429,"pause",{"Retry-After":"1825"},None)]
                sources.news_everywhere(jobs)
                self.assertEqual(primary.call_count, 4)
                before = datetime.now(timezone.utc)
                un.main()
                at = datetime.now(timezone.utc)
                latest = nu.load(snap,{})
                self.assertEqual(primary.call_count, 6)
                self.assertEqual(latest["provider"]["attempted"], 2)
                self.assertEqual(latest["provider"]["succeeded"], 1)
                self.assertEqual(latest["rotation"][0], "13")
                paused = nu.run(at, root, self.fail, feeds)["index"]
                deadline = datetime.fromisoformat(latest["provider"]["resumeAfter"])
                self.assertTrue(before+timedelta(seconds=1825) <= deadline <= at+timedelta(seconds=1825))
                self.assertEqual(paused["webResumeAfter"], deadline.isoformat())
                self.assertEqual(paused["nextSearchQueue"], "rotating")
                self.assertEqual(paused["exchangeFetch"], "received")
                self.assertFalse(nu.run(deadline-timedelta(microseconds=1), root, self.fail, feeds)["batch"])
                primary.reset_mock()
                sources.news_everywhere(jobs)
                self.assertEqual(primary.call_count, 0)
                web_calls.reset_mock()
                resumed = nu.run(deadline, root, web_calls, feeds)["index"]
                self.assertEqual(web_calls.call_count, 2)
                self.assertEqual(resumed["nextSearchQueue"], "primary")

    def test_primary_eighth_request_hold_yields_to_unlisted_at_exact_deadline(self):
        from datetime import timedelta
        from unittest.mock import patch
        import os, sources, unlisted_news_n41 as un

        with tempfile.TemporaryDirectory() as d, patch.dict(os.environ,
                {"GITHUB_ACTIONS":"true","GITHUB_RUN_ID":"117","RUNNER_TEMP":d}):
            root = repo(d)
            index = root / "data/news-universe/index.json"
            index.parent.mkdir()
            snap = root / "data/unlisted-news-latest-n41.json"
            seed = root / "data/seed.json"
            seed.write_text(json.dumps({"companies":[{"id":str(i), "aliases":[f"Private {i}"]} for i in range(38)]}))
            jobs = [(f"Issuer {i}", ["en"]) for i in range(100)]
            now = datetime.now(timezone.utc)
            prior = (now - timedelta(minutes=5)).isoformat()
            deadline = now + timedelta(minutes=15, microseconds=123)
            with patch.object(nu, "ROOT", root), patch.multiple(un, ROOT=root, SEED=seed, OUTPUT=snap), \
                    patch.object(sources, "news", return_value=[]) as provider:
                # Replay published clean receipts from the former 2:1:1 ramp.
                for count in (2, 3, 4):
                    stats = {"status":"partial","at":prior,"attempted":2*count,"succeeded":2*count}
                    last = {"generated":prior, "primarySearch":stats}
                    index.write_text(json.dumps(last))
                    snap.write_text(json.dumps({"attemptedAt":prior, "provider":{
                        "status":"available", "attempted":count, "succeeded":count}}))
                    provider.reset_mock()
                    sources.news_everywhere(jobs)
                    self.assertEqual(provider.call_count, 4)
                # The older client hit a refusal on its eighth primary request.
                failed = dict(stats, succeeded=7, throttled=True)
                nu.primary_receipt_path().write_text(json.dumps(failed))
                snap.write_text(json.dumps({"attemptedAt":now.isoformat(), "provider":{
                    "status":"cooldown","attempted":0,"deferred":38,"resumeAfter":deadline.isoformat()}}))
                handoff = {"webResumeAfter":deadline.isoformat()}
                nu.attach_search_progress(handoff, last, root, nu.NewsGate(now))
                self.assertEqual(handoff["nextSearchQueue"],"unlisted")
                index.write_text(json.dumps(handoff))
                provider.reset_mock()
                sources.news_everywhere(jobs)
                un.main()
                provider.assert_not_called()
                self.assertEqual(nu.shared_news_pause(root, deadline-timedelta(microseconds=1)), deadline)
                self.assertIsNone(nu.shared_news_pause(root, deadline))
                class AtDeadline(datetime):
                    @classmethod
                    def now(cls, tz=None):
                        return deadline
                with patch.object(un, "datetime", AtDeadline):
                    un.main()
                self.assertEqual(provider.call_count, 2)
                self.assertEqual(nu.load(snap,{})["rotation"][0], "2")

    def test_sustained_rotation_and_shared_alias_handoff(self):
        import os, sources, unlisted_news_n41 as un
        from unittest.mock import patch
        with tempfile.TemporaryDirectory() as d, patch.dict(os.environ,
                {"GITHUB_ACTIONS":"true","GITHUB_RUN_ID":"119","RUNNER_TEMP":d}):
            root = repo(d)
            path = root / "data/news-universe/index.json"
            snap = root / "data/unlisted-news-latest-n41.json"
            seed = root / "data/seed.json"
            snap.write_text("{}")
            seed.write_text(json.dumps({"companies":[{"id":str(i), "aliases":[f"Shared {i}"]} for i in range(5)]}))
            jobs = [(f"Shared {i}", ["en"]) for i in range(10)]
            companies = [dict(id=f"X{i:02d}", name=f"Shared {i}", venue="Oslo") for i in range(8)]
            completed = set()
            with patch.object(nu, "ROOT", root), patch.object(nu, "universe", return_value=companies), \
                    patch.multiple(un, ROOT=root, SEED=seed, OUTPUT=snap), \
                    patch.object(sources, "news", return_value=[]) as provider:
                for i in range(18):
                    provider.reset_mock()
                    sources.news_everywhere(jobs)
                    completed.update(c.args[0] for c in provider.call_args_list)
                    un.main()
                    at = datetime.now(timezone.utc)
                    result = nu.run(at, root, provider, feeds)["index"]
                    requests = [nu.rss_key(c.args[0], c.kwargs.get("locale") or c.args[2])
                                for c in provider.call_args_list]
                    self.assertEqual(len(requests), len(set(requests)))
                    self.assertLessEqual(len(requests),10)
                    for receipt in (path, snap):
                        self.assertNotIn("rssPlan", receipt.read_text())
                        self.assertNotIn("collision", receipt.read_text())
                    if i == 0:
                        self.assertEqual(result["nextSearchQueue"], "unlisted")
                self.assertEqual(completed, {name for name,_ in jobs})
                self.assertEqual(result["checkedOnce"], len(companies))
                self.assertEqual(sum(bool(c.get("lastSuccess")) for c in nu.load(snap,{})["coverage"].values()),5)

    def test_recent_clean_receipt_required_to_raise_allowance(self):
        from datetime import timedelta
        with tempfile.TemporaryDirectory() as d:
            root = repo(d)
            snap = root / "data/unlisted-news-latest-n41.json"
            at = NOW.isoformat()
            snap.write_text(json.dumps({"attemptedAt":at, "provider":{"status":"available","attempted":2,"succeeded":2}}))
            primary = {"status":"partial","at":at,"attempted":4,"succeeded":4}
            index = {"generated":at, "primarySearch":primary}
            self.assertEqual(nu.rss_share(index,root,NOW),3)
            plan = nu.rss_plan({"rssPlan":{"share":4,"seen":["prior"]}})
            self.assertEqual(plan, {"share":3,"seen":["prior"]})
            partial = dict(index, listings=1, queries={"x":{"attempted":at,"status":"retry"}})
            self.assertEqual(nu.rss_share(partial,root,NOW),2)
            for check in (NOW+timedelta(hours=3),NOW-timedelta(seconds=1)):
                self.assertEqual(nu.rss_share(index,root,check),2)
            for delta in ({"succeeded":7},{"throttled":True},{"at":None},{"attempted":100}):
                self.assertEqual(nu.rss_share(dict(index,primarySearch=dict(primary,**delta)),root,NOW),2)
            for attempts in (20,10):
                snap.write_text(json.dumps({"attemptedAt":at, "provider":{"status":"partial","attempted":attempts,
                    "succeeded":attempts-1,"httpStatus":429,"resumeAfter":at}}))
                self.assertEqual(nu.rss_share(index,root,NOW),2)

    def test_same_query_defers_without_claiming_another_issuers_success(self):
        from unittest.mock import Mock
        batch = [dict(id=str(i), venue="Oslo", name=n) for i,n in enumerate(("ALPHA", "BETA", "Beta AS"))]
        plan = {"seen":[nu.rss_key(" Alpha ", "en")], "share":4}
        outcomes = {}
        fetch = Mock(return_value=[])
        nu.web_news(batch,fetch,NOW, workers=1, outcomes=outcomes, request_limit=4, plan=plan)
        self.assertEqual(outcomes,{"0":"deferred", "1":"complete", "2":"deferred"})
        self.assertEqual([call.args[2] for call in fetch.call_args_list], ["no","en"])
        self.assertEqual(plan["collision"],"rotating")

    def test_pace_strict_rss_adapter_offline(self):
        from unittest.mock import patch
        import sources
        with patch("time.sleep") as wait, patch.object(sources, "_get", return_value=b"<rss><channel/></rss>"):
            self.assertEqual(sources.news("Offline", strict=True), [])
            wait.assert_called_once_with(1)

    def test_interrupted_rotating_step_leaves_recovery_limits_with_unlisted_receipt(self):
        from datetime import timedelta
        from unittest.mock import patch, Mock
        import os, sources, unlisted_news_n41 as un
        with tempfile.TemporaryDirectory() as d, patch.dict(os.environ,
                {"GITHUB_ACTIONS":"true","GITHUB_RUN_ID":"110","RUNNER_TEMP":d}):
            root = repo(d)
            snap = root / "data/unlisted-news-latest-n41.json"
            expiry = datetime.now(timezone.utc) - timedelta(seconds=1)
            prior = {"provider":{"status":"partial","resumeAfter":expiry.isoformat(),"failures":1}}
            snap.write_text(json.dumps(prior))
            jobs = [(f"Company {i}", ["en"]) for i in range(100)]
            companies = [dict(id=str(i), name=f"Listed {i}", venue="Oslo") for i in range(20)]
            with patch.object(nu, "ROOT", root), patch.object(nu, "universe", return_value=companies), \
                    patch.object(sources, "news", return_value=[]) as primary:
                sources.news_everywhere(jobs)
                self.assertEqual(primary.call_count, 4)
                at = datetime.now(timezone.utc)
                registry = {"companies":[{"id":"test","aliases":["Example"]}]}
                progress = un.collect(registry, prior, lambda *a, **k: [], at)
                snap.write_text(json.dumps(progress))
                self.assertEqual(progress["provider"]["status"], "recovered")
                self.assertTrue(nu.recovery_scan({}, root))
                # Even a replacement snapshot with no recovery marker cannot
                # enlarge the contract agreed by the primary step.
                progress["provider"] = {"status":"available","attempted":1,"succeeded":1}
                snap.write_text(json.dumps(progress))
                self.assertFalse(nu.recovery_scan({}, root))
                web_calls = Mock(return_value=[])
                end = nu.run(at, root, web_calls, feeds, batch_size=20)
                self.assertEqual(web_calls.call_count, 2)
                self.assertNotIn("limitRecovery", end["index"]["primarySearch"])

    def test_recovery_language_limit_preserves_whole_issuers_and_single_probe(self):
        from unittest.mock import Mock
        rows = [dict(id=str(i), name=f"Business {i}", venue="Oslo") for i in range(10)]
        rows[0]["venue"] = rows[9]["venue"] = "London"
        outcomes = {}
        mock = Mock(return_value=[])
        nu.web_news(rows, mock, NOW, workers=1, outcomes=outcomes, request_limit=16)
        self.assertEqual(mock.call_count, 15)
        self.assertEqual([k for k,v in outcomes.items() if v == "deferred"], ["8","9"])
        mock.reset_mock()
        outcomes.clear()
        nu.web_news(rows[1:], mock, NOW, workers=1, outcomes=outcomes, request_limit=1)
        mock.assert_called_once()
        self.assertEqual(outcomes["1"], "retry")
        self.assertTrue(all(outcomes[str(i)] == "deferred" for i in range(2,10)))

    def test_scheduled_search_fairness_and_real_attempt_counts(self):
        from unittest.mock import patch
        from urllib.error import HTTPError
        import os, sources
        from datetime import timedelta
        with tempfile.TemporaryDirectory() as d, patch.dict(os.environ,
                {"GITHUB_ACTIONS":"true","GITHUB_RUN_ID":"12","RUNNER_TEMP":d}):
            root = repo(d)
            index = root / "data/news-universe/index.json"
            unlisted = root / "data/unlisted-news-latest-n41.json"
            index.parent.mkdir(exist_ok=True)
            index.write_text(json.dumps({"primarySearch":{"status":"cooldown"}}))
            jobs = [("Issuer %d" % i, ["en","no"]) for i in range(90)]
            now = datetime.now(timezone.utc)
            with patch.object(nu, "ROOT", root), patch.object(sources,"news",return_value=[]) as provider:
                sources.news_everywhere(jobs,workers=1)
                result = nu.run(now,root,web,lambda:[])["index"]
                p = result["primarySearch"]
                self.assertEqual((p["attempted"],p["deferred"],p["empty"]),(4,176,4))
                self.assertEqual(len({x.args[0] for x in provider.call_args_list}),4)
                self.assertNotIn("Issuer",json.dumps(p))
                provider.reset_mock()
                provider.side_effect = HTTPError("",429,"busy",{},None)
                sources.news_everywhere(jobs,workers=1)
                self.assertEqual(provider.call_args.args[0],"Issuer 4")
                first = nu.run(now,root,self.fail,lambda:[])["index"]
                self.assertEqual(first["nextSearchQueue"],"unlisted")
                self.assertEqual(first["primarySearch"]["attempted"],1)
                self.assertEqual(first["primarySearch"]["lastSuccess"], p["lastSuccess"])
                sources.news_everywhere(jobs,workers=1)
                waiting = nu.run(now,root,self.fail,lambda:[])["index"]
                self.assertEqual(waiting["nextSearchQueue"],"unlisted")
                self.assertEqual(waiting["primarySearch"]["status"],"cooldown")
                # New job after deadline. Unlisted gets the first chance.
                nu._runner_pause_path().unlink()
                waiting.pop("webResumeAfter")
                index.write_text(json.dumps(waiting))
                sources.news_everywhere(jobs,workers=1)
                self.assertEqual(provider.call_count,1)
                unlisted.write_text(json.dumps({"attemptedAt":datetime.now(timezone.utc).isoformat(),
                                               "provider":{"attempted":1,
                    "resumeAfter":(now+timedelta(minutes=30)).isoformat()}}))
                second = nu.run(now,root,self.fail,lambda:[])["index"]
                self.assertEqual(second["nextSearchQueue"],"rotating")
                second.pop("webResumeAfter")
                index.write_text(json.dumps(second))
                unlisted.write_text(json.dumps({"provider":{"status":"queued","attempted":0}}))
                sources.news_everywhere(jobs,workers=1)
                third = nu.run(now,root,web,lambda:[])["index"]
                self.assertTrue(third["checkedOnce"])
                self.assertEqual(third["nextSearchQueue"],"primary")
                self.assertEqual(provider.call_count,1)
                provider.side_effect=None
                sources.news_everywhere(jobs,workers=1)
                self.assertEqual(provider.call_args_list[1].args[0],"Issuer 5")
                nu.run(now,root,web,lambda:[])
                provider.reset_mock()
                sources.news_everywhere(jobs,workers=1)
                self.assertEqual(provider.call_count,4)

    def test_main_scanner_passes_cooldown_without_search_data(self):
        from unittest.mock import patch
        from urllib.error import HTTPError
        import os, sources
        import unlisted_news_n41 as un
        with tempfile.TemporaryDirectory() as d, patch.dict(os.environ,
                {"GITHUB_ACTIONS":"true","GITHUB_RUN_ID":"12","RUNNER_TEMP":d}):
            root = repo(d)
            with patch.object(nu, "ROOT", root), patch.object(sources,"news",
                    side_effect=HTTPError("",503,"busy",{},None)) as provider:
                queries = [("one",["en"]),("two",["en"])]
                sources.news_everywhere(queries,workers=1)
                self.assertEqual(provider.call_count,1)
                sources.news_everywhere(queries,workers=1)
                self.assertEqual(provider.call_count,1)
            now = datetime.now(timezone.utc)
            deadline = nu.shared_news_pause(root, now)
            self.assertGreater(deadline,now)
            self.assertEqual(set(json.loads(nu._runner_pause_path().read_text())),{"until"})
            reg={"companies":[{"id":"one","aliases":["one"]}]}
            state = un.collect(reg,{},self.fail,now,shared_pause=deadline)
            self.assertEqual(state["provider"]["attempted"],0)
            self.assertNotIn("lastAttempt",state["coverage"]["one"])

    def test_international_review_resumes_and_preserves_exact_source_dates(self):
        import json
        from urllib.error import HTTPError
        from datetime import timedelta
        company = dict(self.listed, isin=None, mic="XOSL")
        inventory = dict(id="eq", mic="XOSL", figi="BBG000NSV6T3")
        directory = {"companies": [company, dict(id="u", kind="unlisted", listingIds=[])]}
        row = dict(mic="XOSL", isin=self.listed["isin"], lei="OW6OFBNCKXC4US5C7523",
                   status="UNCH", latest_received_flag="1", never_published_flag="0",
                   gnr_cfi_code="ESVUFR", publication_date="2026-12-05T00:00:00Z",
                   valid_from_date="2026-11-30T00:00:00Z")
        def lookup(url):
            if "esma.europa.eu" in url:
                return {"response":{"docs":[row],"numFound":1}}
            return self.registry(url)
        def mapper(jobs):
            self.assertEqual(len(jobs),1)
            self.assertEqual(jobs[0]["idValue"],self.listed["isin"])
            self.assertEqual(jobs[0]["micCode"],"XOSL")
            return [{"data":[{"figi":inventory["figi"],"marketSector":"Equity"}]}]
        def run(state, when, fetch=lookup, **kwargs):
            return nu.private_research(directory,[inventory],state,when,fetch,mapper,**kwargs)
        def limited(url):
            if "gleif.org" in url:
                raise HTTPError(url,429,"busy",{"Retry-After":"7200"},None)
            return lookup(url)
        down = run({},NOW,limited)
        self.assertEqual(down["records"],{})
        self.assertEqual(down["rotation"],["u","eq"])
        paused = run(down,NOW+timedelta(minutes=30),self.fail)
        self.assertEqual(paused["rotation"],down["rotation"])
        later = NOW + timedelta(hours=2)
        replay = run(json.loads(json.dumps(paused)),later)
        self.assertEqual(replay["records"]["u"]["status"],"needs_issuer_notice")
        done = run(replay,later)
        self.assertEqual(done["rotation"],[])
        result = done["records"]["eq"]
        self.assertEqual(result["status"],"review_exact_listing")
        self.assertEqual(result["published"],"2026-12-05")
        self.assertEqual(len(result["sources"]),3)
        self.assertEqual(run(done,later,self.fail),done)
        self.assertIsNone(company["isin"])
        row.update(never_published_flag="1")
        self.assertNotIn("isin",run({},NOW)["records"]["eq"])
        company["name"]="Different"
        self.assertNotIn("isin",run(done,later)["records"]["eq"])

    def test_equity_discovery_rejects_stale_incomplete_and_conflicting_rows(self):
        import registry_isin as ref
        row=dict(mic="XOSL",isin=self.listed["isin"],lei="OW6OFBNCKXC4US5C7523",
                 latest_received_flag="1",never_published_flag="0",status="NEWT",
                 gnr_cfi_code="ESVUFR",publication_date="2026-12-06T00:00:00Z",
                 valid_from_date="2026-12-01T00:00:00Z")
        def results(*entries):
            return ref.current_equities({"response":{"numFound":len(entries),"docs":list(entries)}},"XOSL",NOW.date())
        self.assertEqual(len(results(row)),1)
        for override in (dict(status="TERM"),dict(valid_from_date="2027-01-01T00:00:00Z"),
                         dict(publication_date="2026-10-01T00:00:00Z"),dict(lei="invalid"),
                         dict(mrkt_trdng_trmination_date="2026-12-07")):
            self.assertFalse(results(row,dict(row,**override)))
        self.assertFalse(results(dict(row,mic="XSTO")))
        with self.assertRaises(ValueError):
            ref.current_equities({"response":{"numFound":2,"docs":[row]}},"XOSL",NOW.date())
        with self.assertRaises(ValueError):
            ref.map_equities([row]*11,self.fail)
        with self.assertRaises(ValueError):
            ref.map_equities([row],lambda jobs:[])
        self.assertFalse(ref.map_equities([row],lambda jobs:[{"data":[{},{}]}]))

    def test_private_notice_confirmation_requires_registered_authority_and_unique_owner(self):
        company = dict(id="a", name="Example", kind="unlisted", members=[],listingIds=[])
        notice = dict(companyId="a",url="https://example.org/legal",country="DE",authority="RA000123",
                      text="Example GmbH HRB 123456",legalName="Example GmbH",checked=NOW.date().isoformat())
        def lookup(url):
            doc=self.registry(url)
            doc["data"][0]["attributes"]["entity"].update(legalName={"name":"Example GmbH"},
                      registeredAs="HRB 123456",registeredAt={"id":"RA000123"},jurisdiction="DE")
            return doc
        def verify(**changes):
            return nu.private_notice_review(company,dict(notice,**changes),lookup,NOW.date())
        self.assertEqual(verify()["status"],"review_registration")
        for name in ("Unrelated", "Example AG"):
            self.assertEqual(nu.private_notice_review(dict(company,name=name),notice,lookup,
                             NOW.date())["status"],"review_legal_name")
        alias = dict(company,name="Brand",aliases=["Example GmbH"])
        self.assertEqual(nu.private_notice_review(alias,notice,lookup,NOW.date())["status"],
                         "review_registration")
        state = nu.private_research({"companies":[company,self.listed]},[],{},NOW,lookup,self.fail,
                                    notices={"a":notice},filing_leis={"eq":"OW6OFBNCKXC4US5C7523"})
        self.assertEqual(state["records"]["a"]["status"],"identity_conflict")
        self.assertEqual(verify()["registration"],"DE:HRB123456")
        for override in (dict(authority="RA000124"),dict(companyId="other"),dict(country="FR"),
                         dict(checked="2025-01-01"),dict(text="Example GmbH HRB 123456 HRB 299999")):
            self.assertIsNone(verify(**override))
        state=nu.private_research({"companies":[company, dict(company,id="b")]},[],{},NOW,lookup,self.fail,
                                  notices={"a":notice,"b":dict(notice,companyId="b")})
        self.assertEqual([x["status"] for x in state["records"].values()],["identity_conflict"]*2)
        self.assertNotIn("Example GmbH",json.dumps(state))

    def test_private_review_growth_bounded_and_no_position_based_ceiling(self):
        rows = [dict(id=str(i),name="Example "+str(i),kind="unlisted",listingIds=[]) for i in range(630)]
        state = {}
        for _ in range(105):
            state = nu.private_research({"companies":rows},[],state,NOW,self.fail,self.fail)
        self.assertEqual(len(state["records"]),630)
        self.assertFalse(state["rotation"])
        rows.insert(0,dict(rows[0],id="new"))
        state=nu.private_research({"companies":rows},[],state,NOW,self.fail,self.fail)
        self.assertIn("new",state["records"])
        self.assertEqual(len(state["rotation"]),625)

    def test_copenhagen_uses_small_current_equity_queries(self):
        from urllib.parse import urlsplit, parse_qs
        companies = [dict(self.listed, id=str(i), listingIds=[str(i)], name="Example " + str(i),
                          mic="XCSE", isin=None) for i in range(5)]
        state, widths = {}, []
        def empty(url):
            params = parse_qs(urlsplit(url).query)
            self.assertIn("latest_received_flag:1", params["fq"][0])
            self.assertIn('mic:"XCSE"', params["q"][0])
            widths.append(params["q"][0].count("gnr_full_name:"))
            return {"response":{"numFound":0, "docs":[]}}
        for _ in range(3):
            state = nu.private_research({"companies":companies}, [], state, NOW, empty, self.fail)
        self.assertEqual(widths, [2,2,1])
        self.assertEqual(len(state["records"]), 5)

    def test_danish_timeout_only_defers_interrupted_lookup_and_retries_singly(self):
        import json
        from urllib.error import HTTPError, URLError
        from datetime import timedelta
        directory = {"companies":[dict(self.listed, id=str(i), listingIds=[str(i)],
                                      mic="XCSE", isin=None) for i in range(3)]}
        def empty(url):
            return {"response":{"numFound":0, "docs":[]}}
        for failure in (HTTPError("test",504,"busy",{},None), TimeoutError(), URLError(TimeoutError())):
            def slow(url):
                raise failure
            state = nu.private_research(directory, [], {}, NOW, slow, self.fail)
            self.assertEqual(state["records"], {})
            self.assertNotIn("resumeAfter", state)
            self.assertEqual(state["retrySizes"], {"0":1,"1":1})
            state = nu.private_research(directory, [], json.loads(json.dumps(state)), NOW, empty, self.fail)
            self.assertEqual(set(state["records"]), {"2"})
            waiting = nu.private_research(directory, [], state, NOW, self.fail, self.fail)
            self.assertEqual(waiting["rotation"], ["0","1"])
            self.assertTrue(waiting.get("waitingUntil"))
            for count in (2,3):
                waiting = nu.private_research(directory, [], waiting, NOW+timedelta(hours=1), empty, self.fail)
                self.assertEqual(len(waiting["records"]), count)
            self.assertFalse(waiting["rotation"])
            self.assertNotIn("retrySizes", waiting)

    def test_danish_server_cooldown_still_blocks_other_groups(self):
        from urllib.error import HTTPError
        from datetime import timedelta
        directory = {"companies":[dict(self.listed, id=str(i), listingIds=[str(i)],
                                      mic="XCSE", isin=None) for i in range(3)]}
        for code in (429,503,504):
            def limited(url):
                raise HTTPError(url,code,"busy",{"Retry-After":"7200"},None)
            state = nu.private_research(directory, [], {}, NOW, limited, self.fail)
            self.assertEqual(state["resumeAfter"], (NOW+timedelta(hours=2)).isoformat())
            paused = nu.private_research(directory, [], state, NOW+timedelta(hours=1), self.fail, self.fail)
            self.assertFalse(paused["records"])

    def test_slow_group_splits_after_deadline_and_keeps_unfinished_companies(self):
        from datetime import timedelta
        from urllib.error import HTTPError
        directory = {"companies":[dict(self.listed,id=str(i), listingIds=[str(i)],
                                         mic="XOSL", isin=None) for i in range(6)]}
        def busy(url):
            raise HTTPError(url,504,"timeout",{},None)
        state=nu.private_research(directory,[],{},NOW,busy,self.fail)
        self.assertEqual(len(state["rotation"]),6)
        self.assertEqual(set(state["retrySizes"].values()),{3})
        self.assertFalse(state["records"])
        def empty(url):
            return {"response":{"numFound":0,"docs":[]}}
        resume=NOW+timedelta(hours=1)
        state=nu.private_research(directory,[],state,resume,empty,self.fail)
        self.assertEqual(len(state["rotation"]),3)
        state=nu.private_research(directory,[],state,resume,empty,self.fail)
        self.assertFalse(state["rotation"])
        self.assertNotIn("retrySizes",state)
        self.assertTrue(all(v["status"]=="needs_listing_identifier" for v in state["records"].values()))

    def test_expire_retry_and_conflict(self):
        from datetime import timedelta
        from company_history import registry_facts
        directory = {"companies": [self.private]}
        prior = nu.official_cycle(directory, {}, NOW, self.registry)
        def error(url):
            raise TimeoutError
        def cycle(provider, days, c=self.private):
            return nu.official_cycle({"companies": [c]}, prior, NOW+timedelta(days=days),
                                     provider)["records"][c["id"]]
        self.assertEqual(cycle(self.fail, 6)["status"], "matched")
        retained = cycle(error, 7)
        self.assertTrue(registry_facts(self.private, retained, NOW.date())["retained"])
        self.assertEqual(retained["matched"], NOW.date().isoformat())
        self.assertNotIn("facts", cycle(error, 30))
        self.assertNotIn("facts", cycle(error, 1, dict(self.private, name="New owner")))
        self.assertNotIn("facts", cycle(lambda url: dict(self.registry(url), konkurs=True), 8))

    def test_rolling_queue_and_provider_backoff(self):
        from datetime import timedelta
        from urllib.error import HTTPError
        directory = {"companies": [self.listed, self.private]}
        def limited(url):
            raise HTTPError(url, 429, "busy", {"Retry-After": "7200"}, None)
        first = nu.official_cycle(directory, {}, NOW, limited)
        self.assertEqual(first["records"]["eq"]["status"], "retry")
        paused = nu.official_cycle(directory, first, NOW+timedelta(hours=1), self.fail)
        self.assertEqual(first["records"]["unlisted:saga"]["status"], "retry")
        self.assertEqual(set(paused["rotation"]), {"unlisted:saga","eq"})
        resumed = nu.official_cycle(directory, paused, NOW+timedelta(hours=2), self.registry, 1)
        self.assertEqual(resumed["records"]["eq"]["status"], "matched")
        following = nu.official_cycle(directory, resumed, NOW+timedelta(hours=2), self.registry, 1)
        self.assertEqual(following["records"]["unlisted:saga"]["status"], "matched")

    def test_full_directory_plus_1201_new_entries(self):
        original = nu.load(ROOT / "data/company-directory-v1.json", {})["companies"]
        new = [dict(id="new-"+str(i), kind="unlisted", name="Issuer AS", country="NO",
                    members=["entity:NO:"+str(500000000+i)]) for i in range(1201)]
        directory = {"companies": original + new}
        state, seen = {}, set()
        def visit(url):
            seen.add(url.rsplit("/", 1)[-1])
            raise TimeoutError
        for _ in range((len(directory["companies"])+46)//47):
            state = json.loads(json.dumps(nu.official_cycle(directory, state, NOW, visit, 47)))
        self.assertEqual(len(state["records"]), len(directory["companies"]))
        self.assertTrue(all(c["members"][0].split(":")[-1] in seen for c in new))
        self.assertFalse(any(row["status"] == "queued" for row in state["records"].values()))
        self.assertTrue(all(state["records"][c["id"]]["status"] == "retry" for c in new))
        self.assertTrue(all(state["records"][c["id"]]["attempted"] == NOW.isoformat() for c in new))

    def test_projection_separates_registry_verification_from_issuer_events(self):
        from collections import defaultdict
        from company_history import evidence
        with tempfile.TemporaryDirectory() as d:
            root = repo(d)
            directory = dict(generation=8, payloadHash="file", companies=[self.listed, self.private])
            report = nu.official_cycle(directory, {}, NOW, self.registry)
            path = root/"data/news-universe"
            path.mkdir()
            (path/"index.json").write_text(json.dumps({"official":report}))
            def project(d):
                return evidence(root/"data", d, {}, defaultdict(dict), {}, NOW.date())
            rows = project(directory)
            self.assertTrue(all("registry" in r and "issuerUpdate" in r["needs"] for r in rows.values()))
            self.assertNotIn("registry", project(dict(directory, payloadHash="older"))["eq"])
            self.assertNotIn("registry", project(dict(directory, generation=7))["eq"])

    def test_exchange_outage_does_not_skip_other_sources(self):
        with tempfile.TemporaryDirectory() as d:
            def failed():
                raise TimeoutError
            index = nu.run(NOW, repo(d), web, failed)["index"]
            self.assertEqual(index["exchangeFetch"], "retry")
            self.assertGreater(index["checkedOnce"], 0)

    def _signed(self, companies, generation=2):
        coverage = dict(total=len(companies), generation=generation,
                        listed=sum(c['kind'] == 'listed' for c in companies))
        coverage['unlisted'] = coverage['total'] - coverage['listed']
        directory = dict(companies=companies, coverage=coverage, generation=generation, payloadHash="fixture")
        added = [dict(id=m, status="enabled", kind=c["kind"], admittedGeneration=generation)
                 for c in companies for m in c.get('members', [])]
        registry = dict(generation=generation, payloadHash="fixture", signed=True,
                        companyCoverage=dict(coverage), added=added)
        return directory, registry

    def test_early_turn_for_both_signed_kinds_then_existing_waiters(self):
        listed = dict(self.listed, members=["listing:XOSL:EQ", "listing:XNYS:EQ"],
                      aliases=["EQNR", "Equinor ASA"], listingIds=["eq", "EQ_US"])
        old = [dict(self.private, id="old"+str(i), members=["entity:NO:"+str(500000000+i)])
               for i in range(12)]
        directory, registry = self._signed(old+[listed, self.private])
        registry["added"] = registry["added"][-3:]
        prior = dict(generation=1, payloadHash="earlier", rotation=[c["id"] for c in old], nextKind="listed")
        calls = []
        def visit(url):
            calls.append(url)
            return self.registry(url)
        result = nu.official_cycle(directory, prior, NOW, visit, registry=registry)
        self.assertEqual(len(calls), 10)
        self.assertIn("NO0010096985", calls[0])
        self.assertIn("916922140", calls[1])
        self.assertEqual(sum("NO0010096985" in url for url in calls), 1)
        self.assertEqual(result["rotation"], ["old8", "old9", "old10", "old11"])
        self.assertFalse(any("EQ_US" in url for url in calls))
        for bad in (dict(registry, signed=False), dict(registry, payloadHash="stale"),
                    dict(registry, generation=True), dict(registry, generation=3),
                    dict(registry, companyCoverage=dict(registry["companyCoverage"], total=1))):
            self.assertIsNone(nu.admission_order(directory, bad))
        self.assertIsNone(nu.admission_order(dict(directory, generation=True), dict(registry, generation=1)))

    def test_single_turn_under_continuous_admissions_and_retries(self):
        old = [dict(self.private, id="old"+str(i), members=["entity:NO:"+str(500000000+i)])
               for i in range(3)]
        state = dict(generation=1, payloadHash="earlier", rotation=[c["id"] for c in old], nextKind="listed")
        companies = list(old)
        called = []
        def outage(url):
            called.append(url.rsplit("/", 1)[-1])
            raise TimeoutError
        for n in range(2, 10):
            companies.append(dict(self.private, id="new"+str(n), members=["entity:NO:"+str(600000000+n)]))
            directory, registry = self._signed(companies, n)
            registry["added"] = registry["added"][3:]
            for number, row in enumerate(registry["added"], 2):
                row["admittedGeneration"] = number
            state = json.loads(json.dumps(nu.official_cycle(directory, state, NOW, outage, 1, registry=registry)))
        self.assertEqual(called[:6], ["600000002","500000000","600000003","500000001","600000004","500000002"])
        self.assertEqual(len(called), 8)
        self.assertEqual(called[6], "600000005")

    def test_no_priority_for_disabled_mismatched_or_duplicate_records(self):
        directory, registry = self._signed([self.private])
        row = registry['added'][0]
        for rows in ([dict(row, status="disabled")], [dict(row, admittedGeneration=True)],
                     [dict(row, admittedGeneration=3)], [dict(row,kind="listed")],
                     [dict(row,id=self.private['name'])], [row,row]):
            self.assertFalse(nu.admission_order(directory, dict(registry,added=rows)))
        prior = nu.official_cycle(directory, {}, NOW, self.registry, registry=registry)
        changed = dict(prior, payloadHash="different")
        replay = nu.official_cycle(directory, changed, NOW, self.fail, budget=0, registry=registry)
        self.assertNotIn("facts",replay["records"][self.private["id"]])
        self.assertEqual(replay["rotation"], [self.private["id"]])

    def test_signed_directory_priority_replay_with_all_existing_companies(self):
        directory = nu.load(ROOT / "data/company-directory-v1.json", {})
        registry = nu.load(ROOT / "data/onboarding-registry.json", {})
        arrivals = nu.admission_order(directory, registry)
        self.assertIsNotNone(arrivals)
        companies = {c["id"]: c for c in directory["companies"]}
        # Simulate first attempts after a burst of admissions while older work waits.
        prior = dict(rotation=[key for key in companies if key not in arrivals], nextKind="listed")
        called = []
        def outage(url):
            called.append(url)
            raise TimeoutError
        trial = nu.official_cycle(directory,prior,NOW,outage,registry=registry)
        self.assertEqual(len(trial["records"]),len(companies))
        self.assertEqual(len(called),10)
        eligible = {key for key in arrivals if nu.official_target(companies[key])}
        if {companies[key]["kind"] for key in eligible} == {"listed","unlisted"}:
            self.assertEqual([companies[key]["kind"] for key in trial["retryTail"][:2]],["listed","unlisted"])
            self.assertTrue(set(trial["retryTail"][:2]) <= eligible)
            self.assertTrue(set(trial["retryTail"][2:]) - eligible)
        self.assertEqual(len(trial["rotation"]), len(set(trial["rotation"])))

    def test_invalid_or_mixed_inputs_do_not_start_network_or_drop_pause(self):
        directory, registry = self._signed([self.private])
        prior = {"providerResume":{"gleif":"2026-12-07T10:00:00Z"}}
        duplicate = dict(self.private, id="other")
        conflict, signed = self._signed([self.private, duplicate])
        disabled = dict(registry, added=[dict(registry['added'][0], status="disabled")])
        for doc, reg in ((directory,{}),(directory,disabled),(directory,False),(directory,dict(registry,added="bad")),
                         (directory,dict(registry, signed=1)),(None, registry),(conflict,signed),
                         (dict(directory, companies=[None]),registry)):
            self.assertEqual(nu.official_cycle(doc,prior,NOW,self.fail,registry=reg),prior)
        for budget in (True, 1.5, -1):
            with self.assertRaises(ValueError):
                nu.official_cycle(directory,prior,NOW,self.fail,budget,registry=registry)

    def test_provider_pause_does_not_spend_early_turn(self):
        from datetime import timedelta
        from urllib.error import HTTPError
        listed = dict(self.listed, members=["listing:XOSL:EQ"])
        directory, registry = self._signed([listed,self.private])
        def throttle(url):
            if "brreg.no" in url:
                return self.registry(url)
            raise HTTPError(url,429,"wait",{"Retry-After":"7200"},None)
        state = nu.official_cycle(directory, {}, NOW, throttle, 1, registry=registry)
        after = nu.official_cycle(directory, state, NOW, self.registry, 1, registry=registry)
        self.assertEqual(after["records"][self.private["id"]]["status"],"matched")
        self.assertEqual(after["rotation"], ["eq"])
        paused = nu.official_cycle(directory, after, NOW+timedelta(hours=1), self.fail, registry=registry)
        self.assertEqual(paused["rotation"], ["eq"])
        ready = nu.official_cycle(directory, paused, NOW+timedelta(hours=2), self.registry, registry=registry)
        self.assertEqual(ready["records"]["eq"]["status"],"matched")

    def test_scan_is_opt_in_and_snapshot_bound(self):
        with tempfile.TemporaryDirectory() as d:
            root = repo(d)
            signed = dict(generation=8, payloadHash="file", signed=True, companyCoverage={"total": 1})
            directory = dict(generation=8, payloadHash="file", coverage={"total": 1}, companies=[self.listed])
            (root/"data/company-directory-v1.json").write_text(json.dumps(directory))
            path = root/"data/onboarding-registry.json"
            path.write_text(json.dumps(signed))
            self.assertNotIn("official", nu.run(NOW, root, web, feeds)["index"])
            matched = nu.run(NOW, root, web, feeds, fetch_official=self.registry)["index"]["official"]
            self.assertEqual(matched["records"]["eq"]["status"], "matched")
            path.write_text(json.dumps(dict(signed, generation=9)))
            self.assertEqual(nu.run(NOW, root, web, feeds, fetch_official=self.fail)["index"]["official"], matched)


class SearchAliasReviewTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        (self.root / "data/news-universe").mkdir(parents=True)
        self.lid = "ref:XSTO:ZZZ"
        self.figi = "BBG000000001"
        self.row = {"id": self.lid, "name": "ZZZ", "venue": "Stockholm", "mic": "XSTO",
                    "figi": self.figi, "group": "target", "isin": None}
        self.mapping = {"figi": self.figi, "providerName": "ZZZ AB", "providerTicker": "ZZZ",
                        "securityType": "Common Stock", "method": "Ticker + MIC"}
        self.ref = {"id": "XSTO:ZZZ", "symbol": "ZZZ", "name": "ZZZ", "mic": "XSTO",
                    "currentCandidate": self.mapping, "mappingStatus": "candidate", "lastChecked": NOW.isoformat()}
        self.instrument = {"name": "ZZZ AB", "ticker": "ZZZ", "mic": "XSTO", "venue": "Stockholm",
                           "figi": self.figi, "securityType": "Common Stock"}
        self.query = {"identity": nu.hashlib.sha256(json.dumps(["ZZZ", "Stockholm"]).encode()).hexdigest(),
                      "status": "needs_search_alias"}
        self.index = {"queries": {self.lid: self.query, "done": {"status": "complete"}},
                      "webResumeAfter": "2026-12-08T12:00:00Z", "rotation": ["done", self.lid]}
        self.docs = {"news-universe/index": self.index, "listing-coverage-v1": {"records": [self.row]},
                     "research-coverage": {"records": [self.ref]}, "instrument-directory": {"records": [self.instrument]}}

    def check(self, reason):
        for name, doc in self.docs.items():
            doc.setdefault("generated", NOW.isoformat())
            (self.root / ("data/" + name + ".json")).write_text(json.dumps(doc), encoding="utf-8")
        result, = nu.review_search_aliases(NOW, self.root)
        self.assertEqual(result["listingId"], self.lid)
        self.assertEqual(result["reason"], reason)
        self.assertIs(result["verified"], False)
        if reason != "manual_review_required":
            self.assertEqual(result["status"], "held")
            self.assertNotIn("name", result)
        return result

    def test_review_keeps_suffix_without_activating_search(self):
        result = self.check("manual_review_required")
        self.assertEqual((result["name"], result["status"]), ("ZZZ AB", "candidate"))
        before = {p: p.read_bytes() for p in self.root.rglob("*.json")}
        nu.review_search_aliases(NOW, self.root)
        self.assertEqual(before, {p: p.read_bytes() for p in self.root.rglob("*.json")})
        outcomes, plan = {}, {"share": 2, "seen": []}
        self.assertEqual(nu.web_news([self.row], self.fail, NOW, outcomes=outcomes, plan=plan), [])
        self.assertEqual(outcomes, {self.lid: "needs_search_alias"})
        self.assertEqual(plan, {"share": 2, "seen": []})

    def test_no_match_by_name_or_old_mapping(self):
        self.ref.update(lastCandidate=self.mapping, currentCandidate=None)
        for status in ("ambiguous", "unresolved", "candidate"):
            self.ref["mappingStatus"] = status
            self.check("missing_current_mapping" if status == "candidate" else status)

    def test_london_preserves_exchange_symbol_and_ambiguity(self):
        self.lid = "ref:XLON:Z/"
        self.row.update(id=self.lid, venue="London", mic="XLON")
        self.ref.update(id="XLON:Z/", symbol="Z/", mic="XLON", mappingStatus="ambiguous")
        self.query["identity"] = nu.hashlib.sha256(json.dumps(["ZZZ", "London"]).encode()).hexdigest()
        self.index["queries"] = {self.lid: self.query}
        self.check("ambiguous")

    def test_unsafe_and_ambiguous_names_never_returned(self):
        for alias in ("Z", "ZZZ", "ZZZ AB\n", "ZZZ / XX", "AB AG", None):
            self.instrument["name"] = self.mapping["providerName"] = alias
            self.check("unsafe_name")

    def test_stale_and_future_records(self):
        self.index["generated"] = "2026-12-06T08:59:59Z"
        self.check("stale_snapshot")
        self.index["generated"] = NOW.isoformat()
        for stamp in ("2026-12-07T09:00:01Z", "2026-12-02T09:00:00Z", "bad", None):
            self.ref["lastChecked"] = stamp
            self.check("stale_mapping")

    def test_exact_venue_and_identity(self):
        for obj, key, value, reason in [
                (self.row, "venue", "Oslo", "listing_changed"),
                (self.ref, "symbol", "ZZ", "listing_changed"),
                (self.ref, "id", "XOSL:ZZZ", "missing_or_duplicate_reference"),
                (self.query, "identity", "other", "listing_changed"),
                (self.row, "figi", None, "identifier_conflict"),
                (self.mapping, "providerTicker", "ZZ", "identifier_conflict"),
                (self.mapping, "figi", "BBG000000002", "identifier_conflict"),
                (self.instrument, "mic", "XOSL", "instrument_conflict"),
                (self.instrument, "figi", "BBG000000002", "instrument_conflict"),
                (self.instrument, "name", "Another issuer", "instrument_conflict"),
                (self.instrument, "securityType", "Bond", "instrument_conflict")]:
            with self.subTest(key=key):
                old, obj[key] = obj[key], value
                self.check(reason)
                obj[key] = old

    def test_isin_must_agree_where_present(self):
        self.row["isin"] = "SE0000000001"
        self.mapping["method"] = "ISIN + MIC"
        self.check("identifier_conflict")
        self.ref["isin"] = self.row["isin"]
        self.check("manual_review_required")
        self.instrument["isin"] = "SE0000000002"
        self.check("instrument_conflict")

    def test_collision_or_duplicate_does_not_pick_first(self):
        for key, reason in [("listing-coverage-v1", "missing_or_duplicate_reference"),
                            ("research-coverage", "missing_or_duplicate_reference"),
                            ("instrument-directory", "instrument_conflict")]:
            rows = self.docs[key]["records"]
            rows.append(rows[0].copy())
            self.check(reason)
            rows.pop()
        self.docs["listing-coverage-v1"]["records"].append({"id": "other", "name": "ZZZ Plc"})
        self.check("identity_collision")

    def test_directory_is_independent_required_evidence(self):
        self.docs["instrument-directory"]["records"].clear()
        self.check("missing_instrument")


if __name__ == "__main__":
    unittest.main()
