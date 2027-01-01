import copy,json,sys,unittest
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"scripts"))
import relationship_discovery as d

class RelationshipTests(unittest.TestCase):
    def setUp(self):
        self.graph=json.loads((d.ROOT/d.REL).read_text(encoding="utf8"))
    def story(self,headline,**extra):
        return {"id":"test","headline":headline,"published":"2026-11-17T12:00:00Z","url":"https://example.com/test",**extra}
    def test_syndication_keeps_source_and_separates_later_share_issue(self):
        title = "Endúr ASA - Issuance of consideration shares in connection with the acquisition of Notech AS"
        notice = self.story(title, url="https://newsweb.oslobors.no/message/689731",
                            published="2026-12-23T11:02:18Z")
        repeat = dict(notice, id="rss", url="https://news.google.com/rss/articles/x")
        close = self.story("Endúr ASA - Successful completion of acquisition of Notech AS",
                           published="2026-12-10T11:53:57Z", id="u:3c2b6eaf9074aae53b7563911a91c74f",
                           url="https://newsweb.oslobors.no/message/688568")
        for rows in ([notice, repeat, close], [close, repeat, notice]):
            found = d.discover(self.graph, rows)
            d.reconcile_reports(self.graph, found, rows)
            by_id = {r["newsId"]: r for r in found}
            self.assertEqual(by_id[close["id"]]["relatedRelationshipIds"], ["endur-group-notech"])
            self.assertEqual(by_id["test"]["status"], "review_required")
            self.assertEqual(by_id["rss"]["duplicateOf"], by_id["test"]["id"])
            self.assertTrue(all(not r["relationshipVerified"] and r["amount"] is None for r in found))

    def test_same_pair_or_conflicting_news_keys_do_not_suppress_review(self):
        a = self.story("Endur acquires Notech in Norway", url="https://newsweb.oslobors.no/message/8")
        b = dict(a, id="copy", url="https://news.google.com/rss/articles/x")
        for rows in ([a, dict(b, headline="Endur signs supply agreement with Notech")],
                     [a, dict(b, published="2026-11-18T12:00:00Z")],
                     [a, b, dict(b, restricted=True)], [a,b,dict(a,id="other",url=a["url"]+"9")]):
            found = d.discover(self.graph, rows)
            d.reconcile_reports(self.graph, found, rows)
            self.assertTrue(all(r["status"] == "review_required" for r in found))

    def test_nordic_discovery_keeps_group_deals_as_unverified_leads(self):
        for headline, expected in [
            ("Endúr ASA completes acquisition of Notech AS", ["endur", "notech"]),
            ("Endúr ASA acquisition of F15 Bergteknik AB & F15 Anläggning AB",
             ["endur", "f15-anlaggning", "f15-bergteknik"]),
            ("Endur ASA agreement to acquire Bäckström Anläggning AB",
             ["backstrom-anlaggning", "endur"]),
            ("Audiowell Group AB takeover offer for Sleep Cycle AB",
             ["audiowell-group", "sleep-cycle"]),
        ]:
            item = self.story(headline, supplemental=True, published="2026-12-22T10:00:00Z")
            hit, = d.discover(self.graph, [item, dict(item, id="repeat")])
            self.assertEqual(hit["entityIds"], expected)
            self.assertEqual(hit["status"], "review_required")
            self.assertFalse(hit["relationshipVerified"])
            self.assertIsNone(hit["amount"])
            self.assertFalse(d.discover(self.graph, [dict(item, withheld=True)]))
        # The operating subsidiary and the selling holding company are different parties.
        for headline in ["Sleep Cycle AB acquisition of Audiowell AB",
                         "Endúr ASA agreement with Bäckström Anläggning Holding AB"]:
            self.assertEqual(d.discover(self.graph, [self.story(headline)]), [])

    def test_actual_seed(self):
        self.assertEqual(len(d.validate(self.graph)),len(self.graph["entities"]))
        self.assertGreaterEqual(len(self.graph["relationships"]),83)
        for e in self.graph["relationships"]:
            if e.get("status")=="historical_holding" and "ownershipPercent" in e:
                self.assertTrue(0 < e["ownershipPercent"] <= 100)
                self.assertIn(e["eventOn"], e["subject"])
        self.assertTrue(all(x["actualCashFlow"] is False for x in self.graph["relationships"]))
        order=next(x for x in self.graph["relationships"] if x["id"]=="singulus-spacex-line")
        self.assertEqual(order["amount"]["comparison"],"greater_than")
        self.assertEqual((order["from"],order["to"]),("singulus","spacex"))
    def test_unlisted_replay_during_throttle_preserves_tier(self):
        from datetime import datetime, timezone
        from unittest.mock import patch
        from unlisted_news_n41 import news_identity
        company = dict(id="fiizk", name="FiiZK", aliases=["FiiZK"])
        coverage = dict(identity=news_identity(company), status="provider_skipped_after_error", httpStatus=429)
        item = dict(company="fiizk", title="Nekkar exercises FiiZK call option", id="named",
                    tier="named reference", url="https://news.google.com/rss/articles/1", date="2026-12-10T01:00:00Z")
        docs = {"unlisted-news-reviewed-n41.json": {"companies": [company]},
                "unlisted-news-latest-n41.json": {"coverage": {"fiizk": coverage}, "items": [item]}}
        with patch.object(Path, "read_text", lambda p, **kw: json.dumps(docs.get(p.name, {}))), \
                patch.object(Path, "exists", return_value=True):
            def run():
                return list(d.supplemental_items(d.ROOT, [], datetime(2026, 12, 30, tzinfo=timezone.utc)))
            lead, = run()
            self.assertEqual(lead["identityTier"], "named_reference")
            self.assertFalse(d.discover(self.graph, [lead])[0]["relationshipVerified"])
            coverage["private"] = True
            self.assertFalse(run())
            coverage.update(private=False, identity="old")
            self.assertFalse(run())

    def test_replayed_public_pairs_are_not_confirmations(self):
        for headline, ids in [
            ("Nekkar exercises FiiZK call option", ["fiizk", "nekkar"]),
            ("Siemens to acquire Breker Verification Systems", ["breker", "siemens"]),
            ("Everllence supplies Höegh Autoliners", ["everllence", "hoegh"]),
            ("UniCredit financing for Premier Energy", ["premier-energy", "unicredit"]),
        ]:
            record = self.story(headline, supplemental=True)
            hit, = d.discover(self.graph, [record, record])
            self.assertEqual(hit["entityIds"], ids)
            self.assertFalse(hit["relationshipVerified"])
            self.assertIsNone(hit["amount"])
            for bad in (dict(private=True), dict(eligible=False), dict(restricted=True),
                        dict(published="2999-01-01T01:00:00Z")):
                self.assertFalse(d.discover(self.graph, [dict(record, **bad)]))

    def test_secondary_archive_checks_identity_date_and_source(self):
        from datetime import datetime, timezone
        from unittest.mock import patch
        now = datetime(2026, 12, 30, tzinfo=timezone.utc)
        row = self.story("Nekkar exercises FiiZK call option", type="disclosure",
                         name="Nekkar", ticker="ref:XOSL:NKR", relevance="strong",
                         identityTier="issuer_verified", match="source_issuer_name",
                         sourceFeed="newsweb", url="https://newsweb.oslobors.no/message/123")
        listing = dict(id=row["ticker"], name="Nekkar")
        docs = {"listing-coverage-v1.json": {"records": [listing]},
                "index.json": {"months": [{"month": "2026-11"}]},
                "2026-11.json": {"items": [row, row]}}
        def read(path, **kw):
            return json.dumps(docs.get(path.name, {}))
        with patch.object(Path, "read_text", read), patch.object(Path, "exists", return_value=True):
            def run(primary=()):
                return list(d.supplemental_items(d.ROOT, primary, now))
            self.assertEqual(len(run()), 1)
            self.assertFalse(run([row]))
            for bad in (dict(name="Other"), dict(restricted=True), dict(duplicateOf="x"),
                        dict(url="https://newsweb.oslobors.no.example/message/123"),
                        dict(published="2026-12-31T00:00:00Z"), dict(published="2025-11-01T00:00:00Z")):
                docs["2026-11.json"]["items"] = [dict(row, **bad)]
                self.assertFalse(run())
            for conflict in (dict(row, restricted=True), dict(row, ticker="OTHER"), dict(row, held=True, url=row["url"]+"#p")):
                for rows in ([row, conflict], [conflict, row]):
                    docs["2026-11.json"]["items"] = rows
                    self.assertFalse(run())
            docs["2026-11.json"]["items"] = [row]
            docs["index.json"]["months"][0]["blocked"] = True
            self.assertFalse(run())
            del docs["index.json"]["months"][0]["blocked"]
            docs["listing-coverage-v1.json"]["records"].append(dict(listing, name="Other"))
            self.assertFalse(run())

    def test_no_headline_promotion(self):
        result=d.discover(self.graph,[self.story("SpaceX signs supply contract with Singulus")])
        self.assertEqual(len(result),1)
        self.assertEqual(result[0]["entityIds"],["singulus","spacex"])
        self.assertFalse(result[0]["relationshipVerified"])
        self.assertIsNone(result[0]["amount"])
        self.assertNotIn("headline",result[0])
        self.assertEqual(d.discover(self.graph,[self.story("SpaceX and Singulus stock market discussion")]),[])
    def test_issuer_event_and_dedup(self):
        item=self.story("New contract announcement",type="disclosure",match="issuer_code",relevance="strong",ticker="WAWI.OL")
        r=d.discover(self.graph,[item,item])
        self.assertEqual(len(r),1)
        self.assertEqual(r[0]["candidateType"],"issuer_event")
        self.assertEqual(r[0]["issuerTicker"],"WAWI.OL")
        self.assertEqual(r[0]["entityIds"],[])
        self.assertEqual(d.discover(self.graph,[{**item,"match":"unverified"}]),[])
    def test_headline_event_is_not_verified(self):
        item=self.story("New supply agreement",type="news",match="name_mentioned",relevance="mentioned",ticker="SIE.DE")
        result=d.discover(self.graph,[item])
        self.assertEqual(len(result),1)
        self.assertEqual(result[0]["candidateType"],"headline_event")
        self.assertFalse(result[0]["relationshipVerified"])
        self.assertEqual(result[0]["entityIds"],[])
    def test_unlisted_connection_profiles_require_both_registry_keys(self):
        from datetime import date
        today = date.fromisoformat(self.graph["compiledOn"])
        def refs(rows):
            return list(d.reviewed_references(self.graph, rows, today))
        for node_id in ("everllence", "byd-storage", "cmhi-jiangsu", "breker"):
            node = next(n for n in self.graph["entities"] if n["id"] == node_id)
            row = dict(id=node["profileId"], listingIds=[], members=[node["memberId"]])
            edge, = [e for e in self.graph["relationships"] if node_id in (e["from"], e["to"])]
            self.assertEqual(refs([row]), [(row["id"], edge["sourceUrl"], edge["disclosedOn"])])
            self.assertFalse(refs([dict(row, members=[])]))
            self.assertFalse(refs([dict(row, id="unlisted:other")]))
            self.assertFalse(refs([row, dict(row, id="unlisted:other")]))
            self.assertFalse(refs([dict(row, members=[]), dict(row, id="unlisted:other")]))

    def test_current_directory_references(self):
        from datetime import date
        snap = date.fromisoformat(self.graph['compiledOn'])
        abb = dict(id='ABB', listingIds=['ref:XSTO:ABB'])
        def rows(graph, companies):
            return list(d.reviewed_references(graph, companies, snap))
        hits = rows(self.graph, [abb])
        self.assertTrue(any(x[2]=='2026-10-16' and 'investorab.com/' in x[1] for x in hits))
        self.assertFalse(rows(self.graph, [abb, dict(id='B', listingIds=[], members=['listing:XSTO:ABB'])]))
        self.assertFalse(rows(self.graph, []))
        changed = copy.deepcopy(self.graph)
        next(e for e in changed['entities'] if e['id']=='abb')['isin']='different'
        self.assertFalse(rows(changed, [abb]))
        changed['relationships'][0]['evidenceStatus']='candidate'
        with self.assertRaises(ValueError):
            rows(changed, [abb])

    def test_fail_closed(self):
        for update in [{"from":"unknown"},{"actualCashFlow":True},{"amount":{"value":0,"currency":"USD","comparison":"exact_reported","basis":"fake"}},{"disclosedOn":"2027-01-01"}]:
            graph=copy.deepcopy(self.graph)
            graph["relationships"][0].update(update)
            with self.assertRaises(ValueError):d.validate(graph)
class PrivatePairTests(unittest.TestCase):
    def setUp(self):
        self.graph = json.loads((d.ROOT / d.REL).read_text(encoding="utf8"))
        self.now = self.graph["compiledOn"] + "T22:00:00Z"
        edge = self.graph["relationships"][0]
        self.known = sorted([edge["from"], edge["to"]])
        others = {x["to"] for x in self.graph["relationships"] if x["from"] == self.known[0]}
        others.update(x["from"] for x in self.graph["relationships"] if x["to"] == self.known[0])
        self.pair = sorted([self.known[0], next(x["id"] for x in self.graph["entities"]
                            if x["id"] not in others and x["id"] not in self.known)])

    def lead(self, pair=None, url="https://example.com/news", item="one", **extra):
        import hashlib
        ids = self.pair if pair is None else pair
        key = "|".join((url, "co_mention", *sorted(ids), "None"))
        return dict({"id": hashlib.sha256(key.encode()).hexdigest(), "entityIds": ids,
                     "newsId": item, "sourceUrl": url, "issuerTicker": None, "amount": None,
                     "status": "review_required", "candidateType": "co_mention",
                     "relationshipVerified": False, "published": self.now}, **extra)

    def assess(self, *rows):
        doc = {"schemaVersion": 1, "generated": self.now, "candidates": list(rows)}
        original = copy.deepcopy((self.graph, doc))
        result = d.private_pair_review(self.graph, doc, self.now)
        self.assertEqual(original, (self.graph, doc))
        return result

    def test_issuer_disclosures_resolve_pairs_without_promoting_news(self):
        for a,b in (("subsea7","equinor"), ("asml","tsmc"), ("mistral-ai","airbus")):
            with self.subTest(a=a,b=b):
                result = self.assess(self.lead([a,b]), self.lead([b,a]))
                self.assertEqual(result["unresolvedPairs"], [])
                self.assertEqual(len(result["existingPairs"]), 1)
                pair = result["existingPairs"][0]
                self.assertEqual(pair["entityIds"], sorted([a,b]))
                self.assertEqual(pair["sourceCount"], 1)
        for a,b in (("nordex","vestas"), ("ge-vernova","sk-hynix")):
            result = self.assess(self.lead([a,b]))
            self.assertEqual(result["existingPairs"], [])
            self.assertEqual(result["unresolvedPairs"][0]["entityIds"], sorted([a,b]))

    def test_context_and_dedup(self):
        one = self.lead()
        second = self.lead(url="https://example.org/a", item="two")
        known = self.lead(self.known[::-1], "https://example.org/b", "three")
        rows = [one, self.lead(self.pair[::-1]), second, known, one]
        output = self.assess(*rows)
        self.assertEqual(output, self.assess(*reversed(rows)))
        self.assertEqual(output["existingPairs"][0]["entityIds"], self.known)
        self.assertEqual(output["unresolvedPairs"], [{"entityIds": self.pair,
            "candidateIds": sorted([one["id"], second["id"]]), "sourceCount": 2}])
        for word in ("https", "newsId", "verified", "amount", "direction"):
            self.assertNotIn(word, json.dumps(output))

    def test_block_ambiguous_unsafe_and_ineligible(self):
        empty = {"existingPairs": [], "unresolvedPairs": []}
        for changes in ({"restricted": True}, {"private": True}, {"rights": "unknown"},
                        {"status": "related_evidence_recorded"}, {"amount": 1},
                        {"relationshipVerified": True}, {"duplicateOf": "other"},
                        {"id": "wrong"}, {"published": "2099-01-01T00:00:00Z"},
                        {"published": "bad"}, {"candidateType": "headline_event"}):
            self.assertEqual(self.assess(self.lead(**changes)), empty)
        for row in (self.lead(pair=self.pair[:1]), self.lead(pair=self.pair[:1]*2),
                    self.lead(pair=["unknown-entity", self.pair[1]]),
                    self.lead(url=self.graph["relationships"][0]["sourceUrl"]),
                    self.lead(url="https://x:y@example.org/news")):
            self.assertEqual(self.assess(row), empty)
        self.assertEqual(self.assess(self.lead(), self.lead(self.known, item="two")), empty)
        self.assertEqual(self.assess(self.lead(), self.lead(url="https://example.org/x")), empty)

    def test_held_endpoints_and_repeated_source(self):
        one = self.lead()
        alt = self.lead(url="https://EXAMPLE.com/news#heading", item="alt")
        grouped = self.assess(one, alt)["unresolvedPairs"]
        self.assertEqual(grouped[0]["sourceCount"], 1)
        self.graph["relationships"][0]["reviewRequired"] = True
        self.assertEqual(self.assess(self.lead(self.known))["existingPairs"], [])
        endpoint = next(e for e in self.graph["entities"] if e["id"] == self.pair[0])
        endpoint["restricted"] = True
        self.assertEqual(self.assess(one)["unresolvedPairs"], [])
        with self.assertRaises(ValueError):
            d.private_pair_review(self.graph, {"schemaVersion": 1, "generated": self.now,
                                  "candidates": [one], "allowed": False}, self.now)

    def test_conflicting_holds_override_clean_leads(self):
        one = self.lead()
        for held in (self.lead(restricted=True), self.lead(item="other", candidate=True),
                     self.lead(url="https://example.com:443/news#item", item="alt", held=True),
                     self.lead(url="https://example.org/second", private=True)):
            for ordered in ((one, held), (held, one)):
                self.assertEqual(self.assess(*ordered)["unresolvedPairs"], [])
        self.graph["relationships"][0]["candidate"] = True
        self.assertEqual(self.assess(self.lead(self.known))["existingPairs"], [])

    def test_invalid_snapshot(self):
        with self.assertRaises(ValueError):
            d.private_pair_review(self.graph, {"schemaVersion": 1, "generated": self.now,
                                  "candidates": []}, "2001-01-01T00:00:00Z")


class PrivateOwnershipTests(unittest.TestCase):
    def setUp(self):
        self.c = dict(id="A", kind="listed", listingIds=["STO:A"], isin="SE0000108656")
        self.u = dict(id="unlisted:b", kind="unlisted", listingIds=[], isin=None)
        self.row = dict(ticker="STO:A", identityTier="issuer_verified", match="issuer_code",
                        type="disclosure", published="2025-03-11T00:00:00Z",
                        url="https://example.org/1", headline="Major shareholding notification")

    def leads(self, rows, companies=None):
        return d.ownership_review(companies or [self.c, self.u], rows, [], "2025-06-30")

    def test_scoped_dated_dedup(self):
        seen = self.leads([self.row]*2 + [dict(self.row, ticker=self.u["id"],
                        url="https://example.org/2", headline="Change in voting rights")])
        self.assertEqual(len(seen["A"]), 1)
        self.assertEqual(seen[self.u["id"]][0]["kind"], "voting_notice")
        self.assertNotIn("headline", str(seen))
        self.assertNotIn("Major", str(seen))

    def test_exclusions(self):
        for key, value in (("ticker","A"), ("url","http://example.org"), ("published","2030-01-01T00:00:00Z"),
                           ("published","2025-02-31"), ("duplicateOf","x"), ("match","unverified"),
                           ("headline","Annual general meeting of Nordic Holdings"),
                           ("identityTier","review_candidate"), ("url","https://@example.org")):
            self.assertFalse(self.leads([dict(self.row, **{key:value})])["A"], key)
        self.assertFalse(self.leads([self.row], [self.c,dict(self.c,id="B")])["A"])

    def test_unlimited_and_conflicts(self):
        companies = [self.c]+[dict(self.u,id=f"unlisted:{n}") for n in range(1200)]
        self.assertEqual(len(self.leads([], companies)),1201)
        self.assertFalse(self.leads([self.row,dict(self.row,ticker=self.u["id"])])["A"])
        with self.assertRaises(ValueError):
            self.leads([], [self.c, self.c])

    def test_exact_cross_venue_class_and_no_name_fallback(self):
        co = dict(self.c, id="STO:A", listingIds=["STO:A", "registry:XHEL:SECOND"],
                  aliases=["SE0000171100"])
        alias = dict(anchor=co["id"], alias=co["listingIds"][1])
        listing = dict(id=alias["alias"], mic="XHEL", isin=co["aliases"][0], identityStatus="isin_and_mic")
        lead = dict(self.row, ticker=alias["alias"])
        fund = dict(period="2025-03-31", isin=listing["isin"], fundName="Fund", fundId="3", managerId="5")

        def check(company=co, rows=(listing,), pairs=(alias,)):
            return d.ownership_review([company], [lead], [fund], "2025-06-30",
                                      listings=rows, reviewed_classes=pairs)[co["id"]]

        notice, position = check()
        self.assertEqual(notice["routeId"], alias["alias"])
        self.assertEqual(position["listingId"], alias["alias"])
        self.assertEqual(position["period"], fund["period"])
        self.assertEqual(position["basis"], "reported_position")
        for bad in (dict(listing, mic="XSTO"), dict(listing, isin=[]), dict(listing, isin=None),
                    dict(listing, approved=True, reviewRequired=True), dict(listing, identityStatus="candidate")):
            self.assertFalse(check(rows=[bad]))
        self.assertFalse(check(rows=[listing, listing]))
        self.assertFalse(check(pairs=[alias, dict(alias, anchor="different")]))
        self.assertFalse(check(pairs=[dict(alias, reviewOnly=True)]))
        self.assertFalse(check(company=dict(co, aliases=[])))
        self.assertFalse(check(company=dict(co, blocked=True)))
        self.assertFalse(check(rows=[]))
        self.assertFalse(check(pairs=[]))

    def test_notice_flags_and_bases(self):
        for title, expected in (("Increase in share capital", "share_capital"),
                                ("Change in voting rights", "voting_rights"),
                                ("Voting rights and share capital", "votes_and_capital"),
                                ("Notification of holdings", "unspecified")):
            row = dict(self.row, headline=title)
            item, = self.leads([row])["A"]
            self.assertEqual(item["basis"], expected)
            self.assertEqual(item["sourceUrl"], self.row["url"])
            self.assertEqual(item["published"], "2025-03-11")
        for delta in (dict(approved=True, pendingReview=True), dict(reviewState="blocked"),
                      dict(privateOnly=True), dict(publishable=False), dict(reviewRequired=0)):
            self.assertFalse(self.leads([self.row,dict(self.row, **delta)])["A"])
        self.assertFalse(self.leads([self.row],[dict(self.c, private=True)])["A"])
        other = dict(self.c, id="B", listingIds=["STO:B"])
        self.assertFalse(self.leads([self.row], [self.c, other])["A"])
        self.assertFalse(self.leads([self.row,dict(self.row,headline="Voting rights")])["A"])

    def test_period_and_security_conflicts(self):
        fund = dict(period="2025-03-31", isin=self.c["isin"], fundName="Fund", fundId="3", managerId="5")
        def run(rows, companies=None, **kw):
            return d.ownership_review(companies or [self.c], [], rows, "2025-06-30", **kw)["A"]
        for delta in (dict(period="2024-09-30"), dict(period="2025-09-30"), dict(period="2025-03-30"),
                      dict(isin=[]), dict(managerId=True), dict(pendingReview=True), dict(fundName=None)):
            self.assertFalse(run([dict(fund, **delta)]))
        self.assertFalse(run([fund], fund_period="2025-06-30"))
        self.assertFalse(run([fund,dict(fund,managerId="6")]))
        self.assertFalse(run([fund],[self.c,dict(self.c,id="B",listingIds=["STO:B"],blocked=True)]))
        self.assertFalse(run([fund],[self.c,dict(self.c,id="B",isin=None)]))
        self.assertFalse(run([fund],listings=[dict(id="STO:A",isin="SE0000171100")]))

    def test_fund(self):
        import io, zipfile
        def report(*docs):
            buf = io.BytesIO()
            with zipfile.ZipFile(buf,"w") as z:
                for i, doc in enumerate(docs):
                    z.writestr(str(i)+".xml",doc)
            buf.seek(0)
            return list(d.swedish_funds(buf,"2025-03-31"))
        xml = f"""<VärdepappersfondInnehav xmlns="{d.FI_NS}">
        <Rapportinformation><Kvartalsslut>2025-03-31</Kvartalsslut></Rapportinformation>
        <Bolagsinformation><Fondbolag_institutnummer>41</Fondbolag_institutnummer></Bolagsinformation>
        <Fondinformation><Fond_institutnummer>30</Fond_institutnummer><Fond_namn>Fund</Fond_namn>
        <FinansiellaInstrument><FinansielltInstrument>
        <Tillgångsslag_enligt_LVF_5_kap>ÖverlåtbartVärdepapper</Tillgångsslag_enligt_LVF_5_kap>
        <ISIN-kod_instrument>SE0000108656</ISIN-kod_instrument><Antal>8</Antal>
        <Andel_av_fondförmögenhet_instrument>5</Andel_av_fondförmögenhet_instrument>
        </FinansielltInstrument></FinansiellaInstrument></Fondinformation></VärdepappersfondInnehav>"""
        def run(companies, rows):
            return d.ownership_review(companies, [], rows,"2025-06-30")["A"]
        position = report(xml)
        # FI appends a second, empty Fund Information element in published XML.
        self.assertEqual(position,report(xml.replace("</Fondinformation>","</Fondinformation><Fondinformation/>")))
        good = run([self.c],position)
        self.assertEqual(good[0]["fundId"],"30")
        self.assertTrue(good[0]["reviewRequired"])
        self.assertNotIn("percent",str(good).lower())
        self.assertFalse(run([self.c,dict(self.c,id="B")],position))
        self.assertFalse(run([self.c],position*2))
        self.assertFalse(run([dict(self.c,kind="unlisted")],position))
        for bad in (xml.replace("ÖverlåtbartVärdepapper","Derivat"),xml.replace(">8<",">0<"),
                    xml.replace("8656","8657")):
            self.assertFalse(report(bad))
        for docs in ((xml,xml),(xml.replace("03-31","06-30"),),("<!DOCTYPE x>"+xml,)):
            with self.assertRaises(ValueError):report(*docs)


class PrivateCommercialTests(unittest.TestCase):
    def setUp(self):
        self.company = dict(id="A.OL", name="A", kind="listed", listingIds=["A.OL"],
                            isin="SE0000108656", mic="XOSL")
        self.notice = dict(id="n1", ticker="A.OL", name="A", sourceIssuer="A", sourceFeed="newsweb",
                           publisher="Oslo NewsWeb", sourceDomain="newsweb.oslobors.no",
                           identityTier="issuer_verified", match="issuer_code", relevance="strong",
                           type="disclosure", published="2026-12-28T12:00:00Z",
                           url="https://newsweb.oslobors.no/message/123456", headline="Supplier contract")

    def leads(self, *notices, companies=None, **kwargs):
        return d.commercial_review(companies or [self.company], notices, "2026-12-28", **kwargs)["A.OL"]

    def test_topics_never_assign_a_role_or_amount(self):
        for title, topics in (("New supplier selected", ["supply"]), ("Customer order", ["customer"]),
                              ("Signed credit facility", ["financing"]), ("Contract awarded", ["contract"]),
                              ("Loan repaid", ["repayment"]), ("Bond redemption", ["repayment"]),
                              ("Repayment of existing financing", ["repayment"]),
                              ("Redeem outstanding bond and secure new bank financing", ["financing","repayment"]),
                              ("New loan and repayment of existing financing", ["financing","repayment"]),
                              ("Repay debt and secure new financing", ["financing","repayment"])):
            row = dict(self.notice, headline=title, amount=100, counterparty="proposed")
            before = copy.deepcopy(row)
            item, = self.leads(row)
            self.assertEqual(row, before)
            self.assertEqual(item, dict(routeId="A.OL", sourceIssuer="A", sourceUrl=self.notice["url"],
                published="2026-12-28T12:00:00+00:00", available=None, topics=topics,
                reviewRequired=True, relationshipVerified=False))
        for title in ("Acme and Nord shareholders meet", "Redemption of preference shares"):
            self.assertFalse(self.leads(dict(self.notice, headline=title)))

    def test_exact_public_issuer_and_review_flags(self):
        for delta in (dict(ticker="A"), dict(ticker="a.ol"), dict(identityTier="named_reference"),
                      dict(issuerId="B"), dict(listingId="B.OL"), dict(isin="SE0000171100"),
                      dict(mic="XHEL"), dict(ticker=[]), dict(match="source_issuer_name"), dict(type="news"),
                      dict(relevance=None), dict(routine=True), dict(duplicateOf="n0"), dict(name="Other"),
                      dict(sourceIssuer="B"), dict(sourceIssuer=None), dict(sourceFeed="other"),
                      dict(publisher="News"), dict(sourceDomain="example.org"),
                      dict(privateOnly=True), dict(publishable=False), dict(reviewRequired=True)):
            self.assertFalse(self.leads(dict(self.notice, **delta)), delta)
        self.assertFalse(self.leads(self.notice, companies=[self.company,dict(self.company,id="B")]))
        for patch in (dict(blocked=True), dict(mic="XHEL"), dict(listingIds=[])):
            self.assertFalse(self.leads(self.notice, companies=[dict(self.company,**patch)]))
        with self.assertRaises(ValueError):
            self.leads(self.notice, companies=[self.company,self.company])

    def test_utc_cutoff_and_unavailable_evidence(self):
        late = dict(self.notice,published="2026-12-28T23:01:00-01:00",ticker="other")
        for delta in (dict(published="2026-12-28"),dict(published="2026-12-28T02:00:00"),
                      dict(published="bad"),dict(available=None),dict(available="2026-12-28T11:59:00Z"),
                      dict(available="2026-12-29T00:00:00Z")):
            self.assertFalse(self.leads(dict(self.notice,**delta)))
        self.assertFalse(self.leads(late))
        self.assertEqual(self.leads(late,self.notice),self.leads(self.notice))
        boundary = dict(self.notice,published="2026-12-29T00:59:59+01:00")
        self.assertTrue(self.leads(boundary))
        with self.assertRaises(ValueError):
            d.commercial_review([],[],"2026-02-29")

    def test_reject_unsafe_sources(self):
        for url in (None, [], "https://example.org/message/123456", "https://@newsweb.oslobors.no/message/123456",
                    "https://newsweb.oslobors.no.example.org/message/123456", "https://newsweb.oslobors.no/",
                    "http://newsweb.oslobors.no/message/123456", self.notice["url"]+"?x=1",
                    self.notice["url"]+"\n", self.notice["url"]+"/other"):
            self.assertFalse(self.leads(dict(self.notice,url=url)),url)

    def test_conflicting_duplicates_both_orders(self):
        row = self.notice
        duplicate = dict(row,url="https://NEWSWEB.OSLOBORS.NO:443/message/123456#copy",id="n2")
        self.assertEqual(self.leads(row,row,duplicate), self.leads(row))
        self.assertEqual(self.leads(duplicate,row), self.leads(row))
        for delta in (dict(headline="Supplier contract cancelled"),dict(headline="Financing secured"),
                      dict(ticker="unmatched"),dict(mic="XHEL"),dict(privateOnly=True),
                      dict(published="2026-12-28T11:00:00Z"),dict(match="name_mentioned"),
                      dict(url="https://newsweb.oslobors.no/message/987654",id=row["id"])):
            conflict = dict(duplicate,**delta)
            self.assertFalse(self.leads(row,conflict),delta)
            self.assertFalse(self.leads(conflict,row),delta)

    def test_full_stored_archive_and_unnamed_cadeler_customer(self):
        def load(path):
            return json.loads((d.ROOT/"data"/path).read_text(encoding="utf8"))
        directory = load("company-directory-v1.json")["companies"]
        listings = load("listing-coverage-v1.json")["records"]
        archive = list(d.archived_items(d.ROOT))
        self.assertEqual(len(archive), load("news-store/index.json")["total"])
        def scan(items):
            return d.commercial_review(directory, items, "2026-12-28", listings=listings)
        result = scan(archive)
        self.assertEqual(result, scan(reversed(archive)))
        self.assertEqual(set(result), {c["id"] for c in directory})
        leads = [item for group in result.values() for item in group]
        self.assertEqual(len(leads),len({r["sourceUrl"] for r in leads}))
        for lead in leads:
            self.assertTrue(lead["reviewRequired"])
            self.assertFalse(lead["relationshipVerified"])
            self.assertEqual(set(lead), {"routeId","sourceIssuer","sourceUrl","published","available",
                                         "topics","reviewRequired","relationshipVerified"})
        cadeler, = [r for r in result["CDLR.OL"] if r["sourceUrl"]=="https://newsweb.oslobors.no/message/689784"]
        self.assertEqual(cadeler["topics"], ["customer","contract"])
        self.assertEqual(cadeler["published"], "2026-12-28T07:00:00+00:00")
        self.assertNotIn("counterparty",cadeler)
        self.assertNotIn("Cadeler",str(cadeler))

    def evidence(self, *, a=None, b=None, title="Customer order", second=True, duplicate=False,
                 compiled="2026-12-28", entities=None, extra=(), omit=False):
        buyer = dict(self.company,id="B.OL",name="B",listingIds=["B.OL"],isin=None)
        other = dict(self.notice,id="n2",ticker="B.OL",sourceIssuer="B",name="B",
                     url="https://newsweb.oslobors.no/message/123457",headline=title)
        edge = {"id":"a","from":"a","to":"b","type":"supply_contract","eventId":"e","independentDisclosure":True,
                "sourceUrl":self.notice["url"],"sourceLocator":"p1","status":"reported_order",
                "disclosedOn":"2026-12-28","reviewedOn":"2026-12-28","amount":None,
                "actualCashFlow":False,"evidenceStatus":"issuer_disclosed"}
        edges = [dict(edge,**(a or {}))]
        if omit:
            edges[0].pop("sourceLocator")
        if second:
            edges.append(dict(dict(edge,id="b",sourceUrl=other["url"]),**(b or {})))
        if duplicate:
            edges.append(dict(edges[0],id="repeat"))
        graph = dict(schemaVersion=1,compiledOn=compiled,relationships=edges,
                     entities=[dict(id="a",name="A",listingId="A.OL",aliases=["A"]),
                               dict(dict(id="b",name="B",listingId="B.OL",aliases=["B"]),**(entities or {}))])
        before = copy.deepcopy(graph)
        result = d.commercial_evidence([self.company,buyer],[self.notice,other,*extra],graph,"2026-12-28")
        self.assertEqual(graph,before)
        self.assertEqual(sum(v for k,v in result.items() if k not in ("issuers","notices")),2)
        return result

    def test_bilateral_support_requires_independent_matching_parties(self):
        self.assertEqual(self.evidence()["supported"],1)
        self.assertEqual(self.evidence()["corroborating"],1)
        self.assertEqual(self.evidence()["duplicate"],0)
        self.assertEqual(self.evidence(second=False)["missing"],2)
        self.assertEqual(self.evidence(entities=dict(listingId="unknown"))["ambiguous"],2)
        self.assertEqual(self.evidence(b={"from":"b","to":"a"})["conflicting"],2)
        self.assertEqual(self.evidence(duplicate=True)["duplicate"],1)
        self.assertEqual(self.evidence(title=self.notice["headline"])["duplicate"],2)
        for delta in (dict(sourceLocator=" "),dict(sourceLocator=""),dict(independentDisclosure=False),dict(eventId=None),dict(reviewRequired=True),
                      dict(conditional=True),dict(indirect=True),dict(fromRole="customer"),
                      dict(status="conditional_commitment"),dict(disclosedOn="2026-12-27")):
            self.assertEqual(self.evidence(a=delta)["supported"],0)
        self.assertEqual(self.evidence(compiled="2026-12-29")["future"],2)
        self.assertEqual(self.evidence(omit=True)["missing"],2)

    def test_unnamed_buyer_remains_unknown(self):
        self.notice["headline"] = "Service contract with undisclosed customer"
        self.assertEqual(self.evidence(second=False)["supported"],0)

    def test_event_conflicts_and_later_repetitions(self):
        amount = dict(value=100,currency="USD",comparison="exact_reported",basis="contract")
        self.assertEqual(self.evidence(a=dict(amount=amount),b=dict(amount=dict(amount,value=200)))["conflicting"],2)
        self.assertEqual(self.evidence(a=dict(eventOn="2026-12-26"),b=dict(eventOn="2026-12-27"))["conflicting"],2)
        for field in ("published","available"):
            later = dict(self.notice,headline="Customer order",**{field:"2026-12-29T00:00:00Z"})
            self.assertEqual(self.evidence(extra=[later])["supported"],1)

    def test_financing_is_not_repayment(self):
        self.notice["headline"] = "New credit facility"
        finance = dict(type="financing",status="reported_financing")
        self.assertEqual(self.evidence(a=finance,b=finance,title="Loan financing")["supported"],1)
        self.assertEqual(self.evidence(a=finance,b=finance,title="Bond redemption")["conflicting"],1)
        repayment = dict(type="debt_repayment",status="reported_repayment")
        self.assertEqual(self.evidence(a=repayment,b=repayment,title="Bond redemption")["supported"],0)

    def test_reconcile_every_issuer_without_publishing(self):
        def load(path):
            return json.loads((d.ROOT/"data"/path).read_bytes())
        companies = load("company-directory-v1.json")["companies"]
        listings = load("listing-coverage-v1.json")["records"]
        graph = load("company-relationships.json")
        rows = list(d.archived_items(d.ROOT))
        def replay(items):
            return d.commercial_evidence(companies,items,graph,"2026-12-28",listings=listings)
        result = replay(rows)
        self.assertEqual(result,replay(reversed(rows)))
        self.assertEqual(result["issuers"],len(companies))
        self.assertTrue(all(type(x) is int and x >= 0 for x in result.values()))
        if load("news-store/index.json")["generated"]=="2026-12-28T18:00:28+00:00" and graph["compiledOn"]=="2026-12-16":
            self.assertEqual((result["notices"],result["missing"],result["supported"]),(21,21,0))



class RegisterReviewTests(unittest.TestCase):
    def setUp(self):
        def lei(n):
            base = str(n).zfill(18)
            return base + str(98 - int(base + "00") % 97).zfill(2)
        self.today = "2026-12-29"
        self.a, self.b, self.c = map(lei, (1, 2, 3))
        common = dict(public=True, checkedOn="2026-12-27", validUntil="2027-01-02")
        self.entities = [dict(common, lei=x, status="ISSUED", active=True)
                         for x in (self.a, self.b, self.c)]
        self.entities[0]["registry"] = "RA000472:001 234 567"
        self.match = dict(common, issuer="issuer-a", registry="RA000472:001234567", reviewed=True)
        self.direct = dict(common, child=self.b, parent=self.a, status="PUBLISHED", active=True,
                           kind="IS_DIRECTLY_CONSOLIDATED_BY", record="rr-1")
        self.ultimate = dict(self.direct, kind="IS_ULTIMATELY_CONSOLIDATED_BY", record="rr-2")
        self.event = dict(common, subject=self.a, eventOn="2021-05-01", record="case-1",
                          reviewed=True, role="subject")

    def review(self, matches=None, links=(), events=()):
        return d.register_review(self.entities, [self.match] if matches is None else matches,
                                 links, events, as_of=self.today)

    def test_pair_review_only(self):
        links = [self.direct, self.ultimate, self.direct]
        result = self.review(links=links)
        self.assertEqual(result, self.review(links=reversed(links)))
        pair, = result["accounting"]
        self.assertEqual((pair["child"], pair["parent"]), (self.b, self.a))
        self.assertEqual((pair["childIssuer"], pair["parentIssuer"]), (None, "issuer-a"))
        self.assertEqual([r["record"] for r in pair["references"]], ["rr-1", "rr-2"])
        self.assertEqual(result["status"], "review_only")
        self.assertNotRegex(json.dumps(result).lower(), "beneficial|percent|votes|ownership")

    def test_lei_check_digits(self):
        self.assertTrue(d._register_lei("32".zfill(18) + "02"))
        self.assertFalse(d._register_lei("32".zfill(18) + "99"))

    def test_exact_identity(self):
        for change in [dict(lei=self.c), dict(lei=self.a[:-1]+"X"), dict(lei="0"*20),
                       dict(registry="001234567"), dict(registry="RA000472:1234567"),
                       dict(registry="RA000523:001234567"), dict(reviewed=1), dict(public=False)]:
            self.assertFalse(self.review([dict(self.match, **change)], [self.direct])["accounting"])
        self.assertFalse(self.review([self.match, dict(self.match, issuer="second")],
                                     [self.direct])["accounting"])
        self.entities[2]["registry"] = self.entities[0]["registry"]
        self.assertFalse(self.review(links=[self.direct])["accounting"])

    def test_conflicting_versions_cannot_restore_uniqueness(self):
        other = dict(self.match, lei=self.c, reviewed=False)
        del other["registry"]
        self.assertFalse(self.review([self.match, other], [self.direct])["accounting"])
        self.entities[2]["registry"] = self.entities[0]["registry"]
        self.entities.append(dict(self.entities[2], checkedOn="2026-12-26"))
        result = self.review(links=[self.direct], events=[self.event])
        self.assertEqual((result["accounting"], result["events"]), ([], []))

    def test_tracked_lei_only_and_freshness_boundary(self):
        binding = dict(self.match, lei=self.a, checkedOn="2026-11-29")
        del binding["registry"]
        self.assertEqual(len(self.review([binding], [self.direct])["accounting"]), 1)
        binding["checkedOn"] = "2026-11-28"
        self.assertFalse(self.review([binding], [self.direct])["accounting"])

    def test_block_invalid_or_restricted(self):
        for change in [dict(public=False), dict(public=1), dict(private=True),
                       dict(checkedOn="2027-01-01"), dict(checkedOn="2026-02-31"),
                       dict(validUntil=self.today), dict(checkedOn="2025-01-01")]:
            for row in [self.direct, self.entities[1], self.event]:
                original = row.copy()
                row.update(change)
                result = self.review(links=[self.direct], events=[self.event])
                self.assertFalse(result["events" if row is self.event else "accounting"])
                row.clear()
                row.update(original)
        for change in [dict(status="LAPSED"), dict(active=False), dict(parent=self.b),
                       dict(kind="OWNS"), dict(child=self.c, parent=self.b)]:
            self.assertFalse(self.review(links=[dict(self.direct, **change)])["accounting"])
        self.entities[1]["status"] = "LAPSED"
        self.assertFalse(self.review(links=[self.direct])["accounting"])

    def test_conflicting_links(self):
        for other in [dict(self.direct, parent=self.c, record="rr-3"),
                      dict(self.direct, child=self.a, parent=self.b, record="rr-4"),
                      dict(self.direct, child=self.c)]:
            self.assertFalse(self.review(links=[self.direct, other])["accounting"])

    def test_event_never_inherited(self):
        sub = dict(self.event, subject=self.b)
        self.assertFalse(self.review(links=[self.direct], events=[sub])["events"])
        for change in [dict(reviewed=False), dict(eventOn="2026-12-28"),
                       dict(role="hypothesis"), dict(subject=self.c), dict(ownership=100)]:
            self.assertFalse(self.review(events=[dict(self.event, **change)])["events"])
        result = self.review(events=[self.event, self.event])
        self.assertFalse(result["accounting"])
        event, = result["events"]
        self.assertEqual((event["issuer"], event["eventOn"]), ("issuer-a", "2021-05-01"))
        self.assertFalse(self.review(events=[self.event, dict(self.event, eventOn="2020-01-01")])["events"])

class DatedHoldingTests(unittest.TestCase):
    def setUp(self):
        self.company = dict(id="A", kind="listed", listingIds=["STO:A"], isin="SE0000108656")
        self.notice = dict(ticker="STO:A", identityTier="issuer_verified", match="issuer_code",
                           type="disclosure", published="2025-03-11T00:00:00Z",
                           url="https://example.org/1", headline="Change in share capital and voting rights")
        self.claim = dict(issuerId="A", listingId="STO:A", isin=self.company["isin"],
                          published="2025-03-11", observedOn="2025-03-10",
                          holderId="h:8", role="registered", reviewed=True, rights="private_review",
                          basis="share_capital", denominator="class_outstanding_shares",
                          percent=12.5, sourceUrl=self.notice["url"])

    def check(self, *rows, notices=None, funds=(), companies=None):
        return d.corroborate_holdings(companies or [self.company],
                                      [self.notice] if notices is None else notices,
                                      funds, rows, "2025-06-30")

    def test_exact_notice_and_security(self):
        for key, value in (("issuerId","B"), ("listingId","STO:B"), ("isin","NO0010096985"),
                           ("sourceUrl","https://example.org/2"), ("published","2025-03-12"),
                           ("observedOn","2025-02-29"), ("observedOn","2025-03-12"),
                           ("holderId"," "), ("rights","public"), ("reviewed",1),
                           ("reviewRequired",True), ("private",True), ("role","accounting_parent")):
            self.assertFalse(self.check(dict(self.claim, **{key:value})), key)
        self.assertFalse(self.check(self.claim, companies=[self.company,dict(self.company,id="B")]))
        mention = dict(self.notice, identityTier="named_reference", match="headline_search")
        self.assertFalse(self.check(self.claim, notices=[mention]))
        self.assertFalse(self.check(self.claim, notices=[dict(self.notice,headline="Change in voting rights")]))

    def test_percent_is_explicit_and_bounded(self):
        for val in (None, -1, 101, float("nan"), float("inf"), True, "12%", [], 10**500):
            self.assertFalse(self.check(dict(self.claim, percent=val)))
        self.assertFalse(self.check({k:v for k,v in self.claim.items() if k!="percent"}))
        self.assertEqual(self.check(dict(self.claim, percent=0))[0]["percent"], 0)

    def test_keep_votes_apart_from_capital(self):
        votes = dict(self.claim, basis="voting_rights", percent=9)
        self.assertFalse(self.check(votes))
        votes["denominator"] = "class_voting_rights"
        result = self.check(self.claim, votes, self.claim)
        self.assertEqual([x["percent"] for x in result], [12.5,9])
        self.assertTrue(all(x["reviewRequired"] for x in result))
        self.assertNotIn("retail", str(result))

    def test_conflicts_and_history(self):
        old = dict(self.claim, observedOn="2024-10-01", percent=3)
        other = dict(self.claim, percent=14)
        self.assertEqual(self.check(other,old,self.claim),self.check(old))
        self.assertEqual(len(self.check(old,self.claim)),2)
        self.assertFalse(self.check(self.claim,dict(self.claim, role="nominee")))
        self.assertFalse(self.check(self.claim,dict(self.claim, role="custodian")))

    def test_roles_cannot_be_promoted(self):
        for role in ("manager", "custodian", "accounting_parent", "beneficial", "retail"):
            self.assertFalse(self.check(dict(self.claim,role=role)))
        held = self.check(dict(self.claim,role="nominee"))
        self.assertEqual(held[0]["role"],"nominee")
        self.assertNotIn("beneficial",str(held))
        self.assertNotIn("current",str(held))

    def test_fund_position_without_percent_or_manager_attribution(self):
        fund = dict(period="2025-03-31", isin=self.company["isin"], fundId="12",
                    managerId="345", fundName="Example")
        claim = {k:v for k,v in self.claim.items() if k not in ("sourceUrl","percent","denominator")}
        claim.update(source="FI", role="fund", holderId="12", managerId="345", published="2025-05-02",
                     observedOn=fund["period"], basis="reported_position")
        result = self.check(claim, funds=[fund])
        self.assertEqual(result[0]["holderId"],"12")
        self.assertNotIn("345",str(result))
        self.assertNotIn("percent",result[0])
        for key, val in (("holderId","345"),("managerId","12"),("percent",10),("role","registered"),
                         ("source","other"),("observedOn","2024-12-31"),("published","2025-07-01")):
            self.assertFalse(self.check(dict(claim,**{key:val}),funds=[fund]))
        self.assertFalse(self.check(claim, funds=[fund, fund]))
        self.assertFalse(self.check(claim, funds=[dict(fund, managerId="12")]))


    def test_secondary_class_needs_its_own_evidence(self):
        alias = "registry:XHEL:SECOND"
        co = dict(self.company, id="STO:A", listingIds=["STO:A",alias], aliases=["SE0000171100"])
        listing = dict(id=alias, mic="XHEL", isin=co["aliases"][0], identityStatus="isin_and_mic")
        pair = dict(anchor=co["id"], alias=alias)
        claim = dict(self.claim, issuerId=co["id"], listingId=alias, isin=listing["isin"])

        def replay(row, pairs=(pair,)):
            return d.corroborate_holdings([co], [dict(self.notice,ticker=alias)], [], [row], "2025-06-30",
                                          listings=[listing], reviewed_classes=pairs)

        self.assertEqual(replay(claim)[0]["isin"],listing["isin"])
        self.assertFalse(replay(dict(claim,isin=co["isin"])))
        self.assertFalse(replay(claim, pairs=[]))

    def test_denied_or_contested_evidence_blocks_both_orders(self):
        fund = dict(period="2025-03-31", isin=self.company["isin"], fundId="12",
                    managerId="345", fundName="Example")
        fi = {k:v for k,v in self.claim.items() if k not in ("sourceUrl","percent","denominator")}
        fi.update(source="FI", role="fund", holderId="12", managerId="345", published="2025-05-02",
                  observedOn=fund["period"], basis="reported_position")
        for original in (self.claim,fi):
            for changes in (dict(rights="denied"), dict(reviewed=False), dict(reviewRequired=True),
                            dict(private=True), dict(denied=True)):
                bad = dict(original, **changes)
                self.assertFalse(self.check(original,bad,funds=[fund]))
                self.assertFalse(self.check(bad,original,funds=[fund]))
        self.assertFalse(self.check(fi,dict(fi,published="2025-05-03"),funds=[fund]))
        self.assertEqual(len(self.check(fi,fi,funds=[fund])),1)

    def report(self, *rows, funds=(), notices=None):
        other = dict(id="Z", kind="unlisted", listingIds=[])
        return d.holding_review_report([self.company, other], [self.notice] if notices is None else notices,
                                       funds, rows, "2025-06-30")

    def test_private_fund_receipt_and_empty_issuer(self):
        fund = dict(period="2025-03-31", isin=self.company["isin"], fundId="12", managerId="345", fundName="Example")
        claim = {k:v for k,v in self.claim.items() if k not in ("sourceUrl","percent","denominator")}
        claim.update(source="FI", role="fund", holderId="12", managerId="345", published="2025-05-02",
                     observedOn=fund["period"], basis="reported_position")
        report = self.report(claim, claim, funds=[fund])
        record, = report["records"]
        self.assertEqual((record["holderId"], record["managerId"], record["source"]), ("12","345","FI"))
        self.assertNotIn("percent", record)
        self.assertEqual(report["issuers"]["Z"]["gaps"], ["no_leads"])
        self.assertNotIn("managerId", self.check(claim,funds=[fund])[0])
        for bad in (dict(claim,managerId="777"),dict(claim,rights="revoked"),dict(claim,published="2025-06-01")):
            for rows in ((bad,claim),(claim,bad)):
                self.assertFalse(self.report(*rows,funds=[fund])["records"])
        self.assertFalse(self.report(claim,funds=[dict(fund,revoked=True)])["records"])
        self.assertFalse(self.report(claim,funds=[dict(fund,rights="denied")])["records"])
        stale = dict(claim,observedOn="2024-09-30")
        report = self.report(stale,funds=[dict(fund,period=stale["observedOn"])])
        self.assertFalse(report["records"])
        self.assertIn("stale_position",report["issuers"]["A"]["gaps"])

    def test_private_conflict_reasons_and_no_leak(self):
        for delta,reason in ((dict(role="nominee"),"role_conflict"),(dict(percent=14),"amount_conflict"),
                             (dict(revoked=True),"review_or_rights"),(dict(rights="denied"),"review_or_rights")):
            rows = [self.claim,dict(self.claim,**delta)]
            value = self.report(*rows)
            self.assertEqual(value,self.report(*reversed(rows)))
            self.assertEqual(value["records"],[])
            self.assertIn(reason,value["issuers"]["A"]["gaps"])
            self.assertNotIn("h:8",str(value))
        self.assertEqual(self.report(dict(self.claim,issuerId="foreign"),None)["unassigned"],2)

    def test_partial_review_counts_distinct_sources_and_respects_denials(self):
        other = dict(self.notice, url="https://example.org/2")
        mention = dict(self.notice, url="https://example.org/3",identityTier="named_reference",match="headline_search")
        votes = dict(self.claim,basis="voting_rights",denominator="class_voting_rights",percent=0)
        report = self.report(self.claim,votes,notices=[self.notice, other, mention])
        row = report["issuers"]["A"]
        self.assertEqual((row["reviewedLeads"],row["outstanding"],row["mentions"]),(1,1,1))
        self.assertEqual(row["gaps"],["mention_only","no_reviewed_extract"])
        self.assertFalse(self.report(self.claim,notices=[self.notice,dict(self.notice,rights="revoked")])["records"])
        revoked = dict(self.notice,revoked=True)
        for pair in ([revoked,self.notice],[self.notice,revoked]):
            self.assertFalse(self.report(self.claim,notices=pair)["records"])

    def test_private_disclosure_scope(self):
        for delta,reason in ((dict(isin="bad"),"security"),(dict(published="2026-01-01"),"date_or_holder"),
                             (dict(sourceUrl="https://example.org/2"),"notice_or_basis"),
                             (dict(percent=False),"role_or_amount")):
            report = self.report(dict(self.claim,**delta))
            self.assertFalse(report["records"])
            self.assertIn(reason,report["issuers"]["A"]["gaps"])
        votes=dict(self.claim,basis="voting_rights",denominator="class_voting_rights",percent=0)
        r=self.report(self.claim,votes)
        self.assertEqual(r["issuers"]["A"]["matched"],2)
        self.assertEqual(r["issuers"]["A"]["gaps"],[])
        self.assertIn("no_reviewed_extract",self.report()["issuers"]["A"]["gaps"])

    def test_cross_document_disagreement(self):
        other = dict(self.notice, url="https://example.org/3", published="2025-04-01T12:30:00Z")
        conflict = dict(self.claim, sourceUrl=other["url"], published="2025-04-01", percent=50)
        for rows in ((self.claim,conflict), (conflict,self.claim)):
            self.assertFalse(self.check(*rows, notices=[self.notice,other]))


class PositionChangeTests(unittest.TestCase):
    def setUp(self):
        self.first = dict(investorId="INV001", holderId="entity:1", holderName="Synthetic Holder",
                          role="registered", memberIds=[], managerId=None, issuerId="issuer:1",
                          listingId="ref:XSTO:TEST", shareClass="B", isin="SE0000108656", mic="XSTO",
                          basis="shares", denominator="class_shares", shares="22",
                          asOf="2024-12-31", filedOn="2025-03-01", reviewedOn="2026-06-01",
                          reviewed=True, rights="private_review", amendment="original", withdrawn=False,
                          ambiguous=False, corporateAction="none", source="https://example.org/a.pdf#page=7",
                          locator="p. 7 table 1", sha256="a"*64)
        self.last = dict(self.first, asOf="2025-12-31", filedOn="2026-03-01", sha256="b"*64,
                         source="https://example.org/b.pdf", locator="p. 9 table 2", shares="0")

    def compare(self, **changes):
        return d.review_position_change(self.first, dict(self.last, **changes), as_of="2026-06-02")

    def held(self, **changes):
        result = self.compare(**changes)
        self.assertEqual(result["status"], "held")
        self.assertFalse(result["publicPublication"])
        self.assertNotIn("delta", result)

    def test_exact_quantity_zero_and_no_transaction_inference(self):
        result = self.compare()
        self.assertEqual((result["delta"], result["unit"]), ("-22", "shares"))
        self.assertEqual([x["locator"] for x in result["disclosures"]], ["p. 7 table 1", "p. 9 table 2"])
        self.assertEqual(self.compare(shares="22")["delta"], "0")
        self.assertEqual(self.compare(shares="99000000000000000001")["delta"], "98999999999999999979")
        self.assertFalse(result["publicPublication"])
        for key in ("trade", "purchases", "sales", "personalHoldings"):
            self.assertNotIn(key, result)
        for raw in ("", None, False, "1.0", "-1", "1E5", 13.5):
            self.held(shares=raw)
        self.last.pop("shares")
        self.held()

    def test_class_and_holder_are_not_substitutable(self):
        for key,value in dict(investorId="INV002", holderId="entity:2", holderName="Proxy",
                              issuerId="issuer:2", listingId="ref:XSTO:TEST-A", shareClass="A",
                              mic="XHEL", isin="NL0000334118", role="nominee", managerId="entity:4").items():
            with self.subTest(key=key):
                self.held(**{key:value})
        for key, value in (("shareClass", "all"), ("shareClass", "unknown"), ("shareClass", "A/B"),
                           ("isin", "SE0000108655"), ("mic", "XHEL"), ("holderId", "INV001")):
            first = dict(self.first, **{key:value})
            last = dict(self.last, **{key:value})
            self.assertEqual(d.review_position_change(first, last, as_of="2026-06-02")["status"], "held")

    def test_identical_malformed_identity_is_not_corroboration(self):
        examples = {
            "listingId": ("ref", "registry", "registry:XSTO", "REF:XSTO:", "ref::TEST",
                          "REF:XNAS:TEST", "Registry:XNAS:TEST", "ref:XSTO:---", "ref:XSTO:T:",
                          "ref:XSTO:pending", "ref:XSTO:N_A", "ref:XSTO:ABC-", "ref:XSTO:HM B",
                          "INV002", "pending", "ref:XSTO:TEST:EXTRA"),
            "issuerId": ("INV001", "iNv002", "issuer:pending", "inv-003", "unknown"),
            "holderId": ("holder:NA", "unverified", "T.B.D", "holder:"),
            "shareClass": ("pending", "TBA", "not_available", "unknown", "Class-pending", "A-B",
                           "aggregate", "All_Classes", "total", "combined", "aLL", "mixed"),
            "holderName": ("Pending", "Not available", "INV001", "inv-002", "TBA"),
        }
        for key, values in examples.items():
            for value in values:
                with self.subTest(key=key, value=value):
                    result = d.review_position_change(dict(self.first, **{key:value}),
                                                       dict(self.last, **{key:value}), as_of="2026-06-02")
                    self.assertEqual(result["status"], "held")
                    self.assertFalse(result["publicPublication"])
                    self.assertNotIn("delta", result)

    def test_complete_symbols_stay_literal_and_case_changes_do_not_rebind(self):
        for listing in ("ref:XSTO:TEST-B", "ReF:XSTO:TEST_B", "REGISTRY:XSTO:BBG000000000",
                        "TEST.ST", "TEST-B", "0123", "ALL"):
            with self.subTest(listing=listing):
                result = d.review_position_change(dict(self.first, listingId=listing),
                                                   dict(self.last, listingId=listing), as_of="2026-06-02")
                self.assertEqual(result["delta"], "-22")
                self.assertEqual(result["identity"]["listingId"], listing)
        self.held(listingId="REF:XSTO:TEST")

    def test_roster_keys_cannot_bind_legal_entities(self):
        for fields in (dict(investorId="INV000"), dict(holderId="INV002"),
                       dict(holderId="inv002"), dict(managerId="InV012", role="managed"),
                       dict(role="family_group", memberIds=["legal:first", "INV999"])):
            with self.subTest(fields=fields):
                result = d.review_position_change(dict(self.first, **fields), dict(self.last, **fields),
                                                  as_of="2026-06-02")
                self.assertEqual(result["status"], "held")
                self.assertNotIn("delta", result)

    def test_managed_positions_require_same_fund_and_manager(self):
        for row in (self.first, self.last):
            row.update(role="managed", managerId="manager:1")
        self.assertEqual(self.compare()["identity"]["role"], "managed")
        self.held(managerId="manager:2")
        self.held(managerId=None)
        self.held(managerId="entity:1")
        self.held(role="registered", managerId=None)

    def test_reported_totals_and_votes_have_distinct_denominators(self):
        for row in (self.first, self.last):
            row.pop("shares")
            row.update(role="family_group", memberIds=["vehicle:1","family:1"], basis="share_capital",
                       denominator="total_issued_shares", shareClass="all", listingId=None, isin=None,
                       mic=None, percent="6.987654321234")
        result = self.compare(percent="7.100000000001")
        self.assertEqual((result["delta"], result["unit"]), ("0.112345678767", "percentage_points"))
        self.assertEqual(result["identity"]["role"], "family_group")
        self.held(memberIds=["vehicle:1","family:2"])
        self.held(memberIds=[])
        self.held(basis="voting_rights", denominator="votes_excluding_treasury")
        self.held(denominator="votes_excluding_treasury")
        self.held(shares="4")
        for row in (self.first, self.last):
            row.update(basis="voting_rights", denominator="votes_excluding_treasury")
        self.assertEqual(self.compare(percent="0")["delta"], "-6.987654321234")
        for raw in ("100.1", "12e-1", -1, False, "NaN", "Infinity"):
            self.held(percent=raw)

    def test_deny_unsafe_review_conditions_on_either_date(self):
        for key, value in dict(rights=None, withdrawn=True, ambiguous=True, corporateAction="split",
                               reviewed=1, amendment="amended", reviewedOn="2027-01-01", locator="N/A",
                               source="https://user@example.org/1", sha256="abc").items():
            with self.subTest(key=key):
                self.held(**{key:value})
                changed = dict(self.first, **{key:value})
                self.assertEqual(d.review_position_change(changed, self.last, as_of="2026-06-02")["status"], "held")
        self.last.pop("rights")
        self.held()

    def test_temporal_conflicts_and_duplicate_sources(self):
        self.held(asOf="2024-12-31")
        self.held(asOf="2026-02-29")
        self.held(asOf="2026-03-02")
        self.held(filedOn="2025-01-01")
        self.held(source="https://example.org/a.pdf#page=91")
        self.held(sha256=self.first["sha256"])
        self.assertEqual(d.review_position_change(self.last, self.first, as_of="2026-06-02")["status"], "held")


if __name__=="__main__":unittest.main()
