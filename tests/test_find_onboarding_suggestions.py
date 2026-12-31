import sys
import unittest
from datetime import date
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
import find_onboarding_suggestions as f  # noqa: E402

IDX = {"keys": {"DOF", "ORSTED", "AIRBUS", "INTEGRATED WIND SOLUTIONS X"}, "firsts": {"DOF", "ORSTED", "AIRBUS"},
       "isins": {"NO0000000001"}, "tickers": {"IWS.OL", "DOFG.OL"}, "roots": {"IWS", "DOFG"}}


def item(headline, ticker="DOFG.OL", name="DOF", url=None, published="2026-12-01", tier="named_reference"):
    return {"headline": headline, "ticker": ticker, "name": name, "url": url or "https://x.test/" + str(abs(hash(headline))),
            "published": published, "identityTier": tier}


class FakeNet:
    """Answers GLEIF and OpenFIGI from a small table, counts calls."""

    def __init__(self, leis):
        self.leis, self.calls = leis, []

    def call(self, url, body=None):
        self.calls.append(url)
        if "lei-records?" in url:
            for name, rec in self.leis.items():
                if name.replace(" ", "+") in url or name.replace(" ", "%20") in url:
                    return {"data": [rec["record"]]}
            return {"data": []}
        if "fuzzycompletions" in url:
            return {"data": []}
        if url.endswith("/isins?page%5Bsize%5D=100"):
            lei = url.split("/lei-records/")[1].split("/")[0]
            rec = next(r for r in self.leis.values() if r["record"]["id"] == lei)
            return {"data": [{"attributes": {"isin": x}} for x in rec["isins"]]}
        if url == f.OPENFIGI:
            return [{"data": [{"securityType2": "Common Stock"}]} for _ in body]
        raise AssertionError(url)


def lei(lei_id, name, country, reg=None, isins=()):
    return {"record": {"id": lei_id, "attributes": {"entity": {"legalName": {"name": name}, "status": "ACTIVE",
            "legalAddress": {"country": country}, "registeredAs": reg}}}, "isins": list(isins)}


class SupplementalDiscovery(unittest.TestCase):
    def test_exchange_brand_is_review_only_and_cannot_duplicate_existing(self):
        idx = dict(IDX, issuer_names={"REF:XOSL:NKR": {"NEKKAR"}})
        notice = dict(item("Nekkar ASA: Nekkar exercises FiiZK call option", "ref:XOSL:NKR",
                           "Nekkar", "https://newsweb.oslobors.no/message/12345", tier="issuer_verified"),
                      type="disclosure", sourceFeed="newsweb", match="source_issuer_name",
                      relevance="strong", supplemental=True)
        net = FakeNet({})
        def run(row, index=idx):
            return f.build([row, row], index, {}, net, 90, 25, today=date(2026, 12, 30))["items"]
        lead, = run(notice)
        self.assertEqual((lead["key"], lead["resolution"]["status"], lead["articles"]), ("FIIZK", "needs_human", 1))
        self.assertFalse(run(notice, dict(idx, keys={"FIIZK"})))
        for change in (dict(sourceIssuer="WRONG"), dict(restricted=True), dict(identityTier="named_reference"),
                       dict(url="https://example.org/12345"), dict(published="2027-01-01"), dict(name="Other")):
            self.assertFalse(run(dict(notice, **change)))
        self.assertFalse(net.calls)

    def test_recovery_search_respects_cooldown_and_keeps_the_queue(self):
        from datetime import datetime, timezone, timedelta
        from urllib.error import HTTPError
        from unlisted_news_n41 import collect
        now = datetime(2026, 12, 30, tzinfo=timezone.utc)
        companies = [{"id": "a", "aliases": ["FiiZK"]},
                     {"id": "b", "aliases": ["BYD Energy Storage Co.,"], "onboarding": "entity:CN:1"}]
        calls = []
        def fetch(name, **options):
            calls.append(name)
            if name == "FiiZK":
                raise HTTPError("https://news.google.com", 429, "busy", {"Retry-After": "1800"}, None)
            return [dict(title="BYD Energy Storage signs agreement", url="https://news.google.com/rss/articles/a",
                         publisher="Example", published="Wed, 30 Dec 2026 00:00:00 GMT")]
        registry = {"companies": companies}
        first = collect(registry, {}, fetch, now)
        paused = collect(registry, first, fetch, now + timedelta(minutes=20))
        self.assertEqual(paused["rotation"], ["b", "a"])
        self.assertEqual(paused["coverage"]["b"]["freshNamedReferences"], 0)
        self.assertEqual(calls, ["FiiZK"])
        next_run = collect(registry, paused, fetch, now + timedelta(minutes=31), plan={"seen": [], "share": 1})
        self.assertEqual(calls, ["FiiZK", "BYD Energy Storage"])
        self.assertEqual(next_run["coverage"]["b"]["freshNamedReferences"], 1)


class IssuerBrands(unittest.TestCase):
    def setUp(self):
        self.idx = dict(IDX, keys=IDX["keys"] | {"NEKKAR"}, firsts=IDX["firsts"] | {"NEKKAR"},
                        tickers=IDX["tickers"] | {"NKR.OL"},
                        issuer_names={"NKR.OL": {"NEKKAR"}, "DOFG.OL": {"DOF"}})
        self.award = item("Nekkar ASA: FiiZK awarded two closed containment systems to new strategic customer",
                          "NKR.OL", "Nekkar", tier="issuer_verified")
        self.net = FakeNet({})

    def build(self, rows, prior=None):
        return f.build(rows, self.idx, prior, self.net, 90, 25, today=date(2026, 12, 15))

    def test_brand_is_review_only_even_with_cached_identity_and_duplicate_urls(self):
        option = item("Nekkar ASA: Nekkar exercises FiiZK call option", "NKR.OL", "Nekkar", tier="issuer_verified")
        rows = [self.award, self.award, option]
        prior = {"resolutions": {"FIIZK": {"status": "listed", "lei": "wrong", "isin": "wrong"}}}
        doc = self.build(rows, prior)
        lead, = doc["items"]
        self.assertEqual((lead["name"], lead["key"], lead["articles"], lead["score"]), ("FiiZK", "FIIZK", 2, 2))
        self.assertEqual(lead["coMentioned"], ["NKR.OL"])
        self.assertEqual(lead["evidence"][0]["published"], "2026-12-01")
        self.assertEqual(lead["resolution"]["status"], "needs_human")
        self.assertEqual(set(lead["resolution"]), {"status", "reason"})
        self.assertNotIn("FIIZK", doc["resolutions"])
        self.assertEqual(self.build(rows, doc)["items"], doc["items"])
        self.assertEqual((doc["lookups"], self.net.calls), (0, []))

    def test_watchlist_and_verified_issuer_code_must_agree(self):
        from unittest.mock import patch
        watch = {"tickers": [{"ticker": "NKR.OL", "name": "Nekkar ASA"}]}
        with patch.object(f, "read", side_effect=lambda path, default: watch if path == "watchlist.json" else default):
            self.idx = f.tracked_index()
        row = dict(self.award, sourceFeed="newsweb", match="issuer_code", sourceIssuer="NKR",
                   url="https://newsweb.oslobors.no/message/123456")
        self.assertEqual([x["key"] for x in self.build([row])["items"]], ["FIIZK"])
        for patch in ({"sourceIssuer": "OTHER"}, {"match": "alias"}, {"url": "https://x.test/1"},
                      {"private": True}, {"status": "held"}, {"candidate": True}):
            self.assertEqual(self.build([dict(row, **patch)])["items"], [])

    def test_second_issuer_and_tracked_alias(self):
        other = item("DOF: WaveWorks signs supply contract", tier="issuer_verified")
        self.assertEqual([x["key"] for x in self.build([other])["items"]], ["WAVEWORKS"])
        self.idx["keys"].add(f.name_key("WaveWorks AS"))
        self.assertEqual(self.build([other])["items"], [])

    def test_reject_weak_attribution_or_unsupported_evidence(self):
        for patch in ({"ticker": "DOFG.OL"}, {"name": "DOF"}, {"identityTier": "named_reference"},
                      {"url": "http://x.test/1"}, {"url": "https://user@x.test/2"},
                      {"published": "2026-11-31"}, {"published": "2026-12-16"}, {"published": "2026-01-01"}):
            with self.subTest(patch=patch):
                self.assertEqual(self.build([dict(self.award, **patch)])["items"], [])
        for headline in ("Nekkar ASA: Norway wins award", "Nekkar ASA: EBITDA wins award",
                         "Nekkar ASA: FiiZK price target raised", "DOF: FiiZK wins award",
                         "Nekkar ASA: Market exercises FiiZK call option", "FiiZK awarded by Nekkar",
                         "Nekkar ASA: launches WaveWorks product", "Nekkar ASA: WaveWorks wins design award"):
            with self.subTest(headline=headline):
                self.assertEqual(self.build([dict(self.award, headline=headline)])["items"], [])

    def test_legal_evidence_keeps_its_own_score_and_lookup(self):
        legal = item("Nekkar ASA: FiiZK AS wins contract", "NKR.OL", "Nekkar", tier="issuer_verified")
        for rows in ([self.award, legal], [legal, self.award]):
            doc = self.build(rows)
            lead, = doc["items"]
            self.assertEqual((lead["name"], lead["articles"], doc["lookups"]), ("FiiZK AS", 1, 1))
            self.assertEqual(lead["evidence"][0]["url"], legal["url"])


class Mentions(unittest.TestCase):
    def test_joined_heading_is_not_an_issuer(self):
        self.assertIsNone(f.clean("ContractsAirbus SE"))
        self.assertEqual(f.clean("Airbus SE")[0], "Airbus SE")

    def test_rating_headline_is_not_an_issuer(self):
        self.assertIsNone(f.clean("Broker Europe Upgrades Example AB"))
        self.assertEqual(f.clean("Example AB"), ("Example AB","EXAMPLE"))

    def test_leading_legal_match_carries_registration_status(self):
        rec = lei("fixture","Example AB","SE","123456")
        rec["record"]["attributes"]["registration"] = {"status":"LAPSED"}
        found = f.resolve(FakeNet({"Example":rec}), {"name":"Example AB","key":"EXAMPLE"}, IDX)
        self.assertEqual(found["registrationStatus"],"LAPSED")
        self.assertEqual(found["status"],"needs_human")

    def test_finds_untracked_counterparty_and_skips_tracked_names(self):
        items = [item("DOF Group ASA – Awarded subsea contract by Amplitude Energy Limited"),
                 item("Orsted A/S : Ørsted wins a prize", ticker="ORSTED.CO", name="Ørsted"),
                 item("Integrated Wind Solutions ASA: Ex-dividend NOK 1.00 today", ticker="IWS.OL", name="IWS")]
        found = f.mentions(items, IDX, "2026-09-01")
        self.assertEqual(list(found), ["AMPLITUDE ENERGY"])
        self.assertEqual(found["AMPLITUDE ENERGY"]["score"], 1.0)

    def test_headline_words_are_cut_and_ampersand_kept(self):
        self.assertEqual(f.clean("Announces Acquisition Of Deca Cables Inc."), ("Deca Cables Inc.", "DECA CABLES"))
        self.assertEqual(f.clean("Co KGaA"), None)
        got = f.mentions([item("Daldrup & Söhne AG wins drilling order", ticker="4DS.DE", name="Daldrup & Söhne")], IDX, "2026-09-01")
        self.assertEqual(got, {})

    def test_collision_articles_weigh_less_and_old_or_caps_are_ignored(self):
        items = [item("Saputo Inc. (TSX:SAP) announces a share buyback", ticker="SAP.DE", name="SAP"),
                 item("OLD NEWS FROM BIG CORP INC", published="2026-12-01"),
                 item("Kistos Holdings PLC completes acquisition", published="2025-01-01")]
        found = f.mentions(items, IDX, "2026-09-01")
        self.assertEqual(list(found), ["SAPUTO"])
        self.assertAlmostEqual(found["SAPUTO"]["score"], 0.3)


class Build(unittest.TestCase):
    def test_resolves_listed_and_holds_unknown_including_legacy_cache(self):
        net = FakeNet({"Amplitude Energy Limited": lei("LEI1", "Amplitude Energy Limited", "AU", isins=["AU0000361909"]),
                       "Thule Marine AS": lei("LEI2", "Thule Marine AS", "NO", reg="912345678")})
        items = [item("DOF awarded contract by Amplitude Energy Limited"), item("DOF completes merger with Thule Marine AS")]
        doc = f.build(items, IDX, None, net, 90, 25, today=date(2026, 12, 13))
        res = {x["name"]: x["resolution"] for x in doc["items"]}
        self.assertEqual(res["Amplitude Energy Limited"]["status"], "listed")
        self.assertEqual(res["Amplitude Energy Limited"]["isin"], "AU0000361909")
        self.assertEqual(res["Thule Marine AS"]["status"], "needs_human")
        # Simulate an older cache that inferred unlisted from an empty mapping.
        doc["resolutions"]["THULE MARINE"]["status"] = "unlisted"
        self.assertEqual(res["Thule Marine AS"]["registrationNumber"], "912345678")
        self.assertTrue(res["Thule Marine AS"]["sourceUrl"].startswith("https://search.gleif.org/"))
        again = FakeNet({})
        doc2 = f.build(items, IDX, doc, again, 90, 25, today=date(2026, 12, 13))
        self.assertEqual(doc2["resolutions"]["THULE MARINE"]["status"], "needs_human")
        self.assertFalse(any(x["resolution"]["status"] == "unlisted" for x in doc2["items"]))
        self.assertEqual(again.calls, [])  # fresh answers come from the cache
        self.assertEqual(doc2["items"][0]["firstSeen"], doc["items"][0]["firstSeen"])

    def test_tracked_isin_drops_the_suggestion_and_lookups_are_capped(self):
        net = FakeNet({"Amplitude Energy Limited": lei("LEI1", "Amplitude Energy Limited", "AU", isins=["NO0000000001"])})
        items = [item("DOF awarded contract by Amplitude Energy Limited"), item("DOF signs with Nobody Else ASA")]
        doc = f.build(items, IDX, None, net, 90, 1, today=date(2026, 12, 13))
        self.assertEqual(doc["lookups"], 1)
        self.assertNotIn("Amplitude Energy Limited", [x["name"] for x in doc["items"]])
        self.assertEqual([x["resolution"]["status"] for x in doc["items"]], ["pending"])

    def test_unsure_gleif_match_needs_a_human(self):
        net = FakeNet({})
        doc = f.build([item("DOF signs with Aerovel Corporation")], IDX, None, net, 90, 25, today=date(2026, 12, 13))
        self.assertEqual(doc["items"][0]["resolution"]["status"], "needs_human")

    def test_offline_net_records_an_error_for_retry(self):
        doc = f.build([item("DOF signs with Aerovel Corporation")], IDX, None, f.Net(offline=True), 90, 25, today=date(2026, 12, 13))
        res = doc["items"][0]["resolution"]
        self.assertEqual(res["status"], "error")
        self.assertTrue(f.stale(res))


if __name__ == "__main__":
    unittest.main()


class Tagged(unittest.TestCase):
    def test_exchange_ticker_in_headline_blocks_unlisted(self):
        net = FakeNet({"Amarc Resources Ltd.": lei("LEI3", "Amarc Resources Ltd.", "CA", reg="137081527")})
        items = [item("Amarc Resources Ltd. (TSXV:AHR): DOF partnership", ticker="DOFG.OL", name="DOF")]
        doc = f.build(items, IDX, None, net, 90, 25, today=date(2026, 12, 13))
        self.assertEqual(doc["items"][0]["resolution"]["status"], "needs_human")

class IntakeSafety(unittest.TestCase):
    def test_exact_listing_reference_suppresses_renamed_counterparty_only(self):
        data = {"entities": [{"id":"a","name":"DOF"}, {"id":"b","name":"Different Brand","listingId":"ref:XSTO:ATCO A"}],
                "relationships":[{"from":"a","to":"b","disclosedOn":"2026-12-10","subject":"deal",
                                  "sourceUrl":"https://example.test/record","evidenceStatus":"issuer_disclosed"}]}
        self.assertEqual(len(f.counterparties(data, IDX, "2026-11-01")), 1)
        self.assertEqual(f.counterparties(data, dict(IDX, listing_ids={"ref:XSTO:ATCO A"}), "2026-11-01"), [])

    def test_incomplete_identity_and_share_checks_never_mean_unlisted(self):
        with self.assertRaises(ValueError):
            f.complete_rows({"data": [], "meta":{"pagination":{"total":1}}}, 100)
        with self.assertRaises(ValueError):
            f.complete_rows({"data": [1], "links":{"next":"next-page"}}, 50)
        from unittest.mock import Mock
        for reply in [[], [{}], [{"warning":"No identifier found"}], [{"error":"limit"}]]:
            net = Mock()
            net.call.return_value = reply
            with self.assertRaises(ValueError):
                f.equity_isins(net, ["AU0000361909"])
        with self.assertRaises(ValueError):
            f.equity_isins(net, ["AU0000361909"]*31)

    def test_unmatched_security_is_a_review_item_not_an_outage_or_unlisted(self):
        class Missing(FakeNet):
            def call(self, url, body=None):
                if url == f.OPENFIGI:
                    return [{"warning":"No identifier found."}]
                return super().call(url, body)
        net = Missing({"Firm":lei("fixture", "Firm AS", "NO", "123456789", ["NO0000000000"])})
        result = f.resolve(net, {"key":"FIRM","name":"Firm AS"}, IDX)
        self.assertEqual((result["status"], result["lei"]), ("needs_human", "fixture"))
        self.assertTrue(result["ambiguousSecurities"])

    def test_issuer_hint_narrows_search_but_does_not_confirm_exchange(self):
        rec = lei("ID", "FEDERATED HERMES, INC.", "US", "123456", ["US0000000000"])
        entity = rec["record"]["attributes"]["entity"]
        entity["jurisdiction"] = "US-PA"
        net = FakeNet({"Federated Hermes":rec})
        lead = {"key":"FEDERATED HERMES","name":"Federated Hermes Inc",
                "evidence":[{"headline":"Federated Hermes Inc (NYSE:FHI) News"}]}
        result = f.resolve(net, lead, IDX)
        self.assertIn("US-PA", net.calls[0])
        self.assertEqual(result["status"], "listed")
        self.assertNotIn("verification", result)
        entity["jurisdiction"] = "US-NY"
        self.assertNotIn("lei", f.resolve(net, lead, IDX))

    def test_retry_older_misses_and_hold_future_or_malformed_cache(self):
        at = f.datetime.now(f.timezone.utc)
        for t in [(at - f.timedelta(days=4)).isoformat(), (at + f.timedelta(days=1)).isoformat(), None]:
            self.assertTrue(f.stale({"status":"needs_human","checkedAt":t}))

    def test_only_the_current_verifier_can_supply_a_receipt(self):
        from unittest.mock import patch, Mock
        import json
        for kind in ("listed", "unlisted", "needs_human"):
            row = {"key":"A", "resolution":{"status":"listed"}, "verification":{"matchHash":"stale"}}
            current = {"key":"A", "status":kind, "reason":"checked"}
            if kind != "needs_human":
                current["verification"] = {"matchHash":"current", "asOf":"2026-12-17T05:30:00Z"}
            answer = {"generation":47,"mode":"review","payloadHash":"hash","decisions":[current]}
            with patch("sync_onboarding_registry.fetch_registry", return_value={}), \
                 patch.object(f.subprocess, "run", return_value=Mock(returncode=0, stdout=json.dumps(answer))):
                result = f.review_queue({"items":[row]})
            self.assertEqual(result["registryPayloadHash"], "hash")
            self.assertEqual(row.get("verification"), current.get("verification"))
            self.assertEqual(row["resolution"]["status"], kind)

class ExpandedDiscovery(unittest.TestCase):
    def build(self, news, budget=0, prior=None):
        return f.build(news, IDX, prior, FakeNet({}), 90, budget, today=date(2026,12,15))

    def test_capacity_is_distinct_from_network_budget(self):
        news = [item(f"DOF signs with Partner{n:02} Limited") for n in range(60)]
        doc = self.build(news, 100)
        self.assertEqual((len(doc["items"]),doc["lookups"]), (50,25))
        self.assertEqual(doc["items"][-1]["key"],"PARTNER49")
        again = self.build(news[::-1], 25, doc)
        self.assertEqual([x["key"] for x in doc["items"]],[x["key"] for x in again["items"]])
        self.assertEqual(len(again["resolutions"]),50)
        self.assertEqual(again["items"][-1]["resolution"]["status"],"needs_human")

    def test_retry_cannot_starve_new_lead_and_replaces_withdrawn_evidence(self):
        news = [item(f"DOF signs with Partner{n} Ltd") for n in range(4)]
        old = {"resolutions": {"PARTNER0":dict(status="error",checkedAt="2026-01-02T00:00:00Z"),
                               "PARTNER1":dict(status="listed",isin="old",checkedAt="2026-01-01T00:00:00Z")}}
        res = self.build(news, 2, old)["resolutions"]
        self.assertEqual(res["PARTNER2"]["status"],"needs_human")
        self.assertNotIn("isin",res["PARTNER1"])
        self.assertNotIn("PARTNER3",res)

    def test_foreign_suffix_and_tag_only_supply_review_leads(self):
        news = [item("Kaihatsu Co., Ltd. (TSE:1234) announces results"),
                item("DOF partners with Horizon Pte. Ltd."),item("DOF signs with Horizon Pte. Ltd."),
                item("DOF signs with Airbus Pty Ltd"),item("DOF signs with Solstice Berhad")]
        rows=self.build(news)["items"]
        self.assertEqual({x["name"] for x in rows},{"Kaihatsu Co., Ltd.","Horizon Pte. Ltd.","Solstice Berhad"})
        self.assertTrue(all(x["resolution"]["status"]=="pending" for x in rows))
        self.assertTrue(next(x for x in rows if x["name"].startswith("Kaihatsu"))["tickerMentioned"])

    def test_japan_legal_translation_and_check_digit(self):
        rec = lei("fixture", "株式会社試験", "JP", "0100-01-000001")
        entity = rec["record"]["attributes"]["entity"]
        entity.update(registeredAt={"id":"RA000412"},
                      otherNames=[{"type":"ALTERNATIVE_LANGUAGE_LEGAL_NAME","name":"Example Corporation"}])
        run = lambda: f.resolve(FakeNet({"Example":rec}), {"name":"Example Corporation","key":"EXAMPLE"}, IDX)
        res=run()
        self.assertEqual(res["nativeLegalName"], "株式会社試験")
        self.assertEqual(res["registrationNumber"],"6010001000001")
        self.assertEqual(res["status"],"needs_human")
        for change in ({"registeredAt":{"id":"other"}},{"registeredAs":"0100-01-00000X"},
                       {"otherNames":[{"type":"TRADING_OR_OPERATING_NAME","name":"Example Corporation"}]}):
            old = entity.copy()
            entity.update(change)
            self.assertNotIn("lei", run())
            entity.update(old)

    def test_rotation_covers_large_population_and_preserves_a_same_day_replay(self):
        from datetime import timedelta
        news = [item(f"DOF signs with Partner{n:03} Limited") for n in range(187)]
        seen, looked = set(), set()
        prior = None
        for day in range(10):
            when = date(2026,12,15) + timedelta(days=day)
            doc = f.build(news[::-1], IDX, prior, FakeNet({}), 90, 25, today=when)
            keys = {x["key"] for x in doc["items"]}
            self.assertEqual((len(keys), doc["cycle"]["deferred"]), (50,137))
            self.assertLessEqual(doc["lookups"],25)
            replay = f.build(news, IDX, doc, FakeNet({}), 90, 0, today=when)
            self.assertEqual(keys, {x["key"] for x in replay["items"]})
            seen.update(keys)
            looked.update(doc["resolutions"])
            prior = doc
        self.assertEqual(len(seen),187)
        self.assertEqual(len(looked),187)

    def test_official_response_rejoins_page_and_removed_names_expire(self):
        news = [item(f"DOF signs with Partner{n:03} Limited") for n in range(120)]
        old = self.build(news)
        old["resolutions"]["PARTNER119"] = dict(lei="official",status="needs_human",registrationNumber="123")
        doc = f.build(news[1:], IDX, old, FakeNet({}), 90, 0, today=date(2026,12,16), official_leis={"official"})
        keys = {x["key"] for x in doc["items"]}
        self.assertIn("PARTNER119",keys)
        self.assertNotIn("PARTNER000",keys)
        self.assertEqual(doc["cycle"]["eligible"],119)
        self.assertFalse(any(x.get("verification") for x in doc["items"]))
        empty = f.build(news,IDX,doc,FakeNet({}),90,0,today=date(2027,8,1))
        self.assertEqual((empty["items"],empty["resolutions"]),([],{}))

    def test_international_forms_are_only_candidates(self):
        names = ["Example Energia S.A.B. de C.V.", "Grid Labs Sp. z o.o.", "Hikari K.K.", "Rete Verde S.r.l."]
        doc = self.build([item("DOF partners with " + name) for name in names])
        self.assertEqual({x["name"] for x in doc["items"]},set(names))
        self.assertTrue(all(x["resolution"]["status"]=="pending" for x in doc["items"]))


class CounterpartyReview(unittest.TestCase):
    def collect(self, rows):
        idx = dict(IDX, keys={"INFINEON", "MYCRONIC", "FINCANTIERI", "EXOTEC", "ARCTIC FISH"},
                   issuer_names={k: {v} for k, v in [("IFX.DE","INFINEON"), ("MYCR.ST","MYCRONIC"),
                                 ("FCT.MI","FINCANTIERI"), ("AFISH.OL","ARCTIC FISH")]})
        net = FakeNet({})
        rows = [dict(r, published=r["published"] + "T12:00:00Z") for r in rows]
        prior = {"resolutions": {"RESONAC": {"status": "listed"}}}
        doc = f.build(rows, idx, prior, net, 30, 20, today=date(2026,12,30))
        self.assertFalse(net.calls)
        return {r["key"]: r for r in doc["items"]}

    def test_role_names_need_review_and_never_resolve_from_a_cache(self):
        rows = [item("Infineon Signs Supply Agreement with Resonac for 200mm SiC", "IFX.DE", "Infineon"),
                item("Viscom, Mycronic Strike AOI System Partnership", "MYCR.ST", "Mycronic"),
                item("Fincantieri unit Vard signs a contract with NCT Offshore for two vessels", "FCT.MI","Fincantieri"),
                dict(item("Vusion and Exotec deployments and Ikea tie up see Decathlon added to series",
                          None, "Exotec SAS"), supplemental=True),
                item("Arctic Fish signs financing agreement with Rabobank", "AFISH.OL", "Arctic Fish")]
        result = self.collect([*rows, rows[0]])
        self.assertEqual(set(result), {"RESONAC", "VISCOM", "NCT OFFSHORE", "DECATHLON", "RABOBANK"})
        self.assertTrue(all(r["resolution"]["status"] == "needs_human" and r["articles"] == 1 for r in result.values()))

    def test_aliases_and_held_syndication_stay_out(self):
        from unittest.mock import patch
        rows = [{"name":"Coöperatieve Rabobank U.A."}, {"name":"NCT Offshore A/S"}]
        with patch.object(f, "read", side_effect=lambda path, default: {"added":rows}):
            index = f.tracked_index()
        for key in ["RABOBANK", "NCT OFFSHORE"]:
            self.assertTrue(f.is_tracked(key, index))
        row = item("Infineon signs agreement with Resonac", "IFX.DE","Infineon")
        self.assertFalse(self.collect([row, dict(row, held=True)]))
        self.assertFalse(self.collect([item("Infineon wins order from France", "IFX.DE","Infineon")]))

    def test_role_names_reject_conflicts_holds_and_unknowns(self):
        r = item("Infineon signs supply agreement with Resonac", "IFX.DE","Infineon")
        self.assertFalse(self.collect([dict(r, **change) for change in (
            dict(ticker="MYCR.ST"), dict(private=True), dict(published="2027-01-02"),
            dict(url="http://bad.test/"), dict(ambiguous=True),dict(identityTier="review_candidate"),
            dict(headline="Infineon signs contract with undisclosed customer"),
            dict(headline="Infineon signs supply agreement with Mycronic"))]))
