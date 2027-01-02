"""Reproduce the sector browser suite's runpy builder outside scripts/."""
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest


class AnnualRecovery(unittest.TestCase):
    def setUp(self):
        sys.path.insert(0, str(Path(__file__).resolve().parents[1]/"scripts"))
        self.addCleanup(sys.path.pop, 0)
        self.lei = "549300W1OGQF5LZIH349"
        self.url = f"https://filings.xbrl.org/filing/{self.lei}-2025-12-31-ESEF-NO-0"
        self.directory = dict(coverage=dict(listed=3), companies=[
            dict(id="Z", kind="listed", listingIds=["Z","Z2"], mic="XOSL", isin="NO0010096985"),
            dict(id="A", kind="listed", listingIds=["A"]),
            dict(id="B", kind="listed", listingIds=["B","B2"]),
            dict(id="C", kind="unlisted", listingIds=[])])
        self.links = [dict(lei=self.lei, listingIds=["Z"], mic="XOSL", isin="NO0010096985",
                           sourceDate="2026-02-02")]
        self.report = dict(issuerLei=self.lei, listingIds=["Z"], currency="EUR",
                           identityMatch="exact_isin_mic_figi_to_lei_unreviewed",
                           periodStart="2025-01-01", periodEnd="2025-12-31",
                           filings=[dict(url=self.url, published="2026-03-01", available="2026-03-01")],
                           metrics=dict(assets="9999", equity="7777", netIncome="0"))
        self.refs = {self.lei: [dict(url=self.url, period="2025-12-31", indexed="2026-03-01")]}

    def audit(self, **options):
        from company_history import annual_recovery
        args = dict(directory=self.directory, published=[dict(listingIds=["B","B2"])],
                    links=self.links, as_of="2026-06-30", retained=[self.report], references=self.refs)
        return annual_recovery(**{**args, **options})

    def test_issuer_totals_and_private_priority(self):
        result = self.audit()
        self.assertEqual([result[k] for k in ("listed","published","gaps","exactIdentity","reviewable")],
                         [3,1,2,1,1])
        self.assertEqual(result["routes"], {"review_stored":1, "missing_identity":1})
        self.assertEqual(result["queue"][0]["id"], "Z")
        self.assertTrue(result["queue"][0]["reviewRequired"])
        self.assertEqual(result["financialFactsPublished"], 0)
        self.assertNotIn("9999", json.dumps(result))

    def test_missing_is_not_zero_and_references_are_not_reports(self):
        for missing, route in ((dict(retained=None),"archive_unavailable"),
                               (dict(references=None),"index_unavailable")):
            result = self.audit(**missing)
            self.assertIsNone(result["reviewable"])
            self.assertEqual(result["routes"][route], 1)
        self.assertEqual(self.audit(retained=[])["routes"]["reference_only"], 1)
        empty = self.audit(retained=[], references={})
        self.assertEqual(empty["reviewable"], 0)
        self.assertEqual(empty["routes"]["report_missing"], 1)

    def test_hold_siblings_conflicts_and_mistimed_links(self):
        base = self.links[0]
        for links in ([base,base], [dict(base, listingIds=["Z2"])], [dict(base, mic="XSTO")],
                      [dict(base, isin="SE0000108656")], [dict(base, sourceDate="2026-07-01")],
                      [dict(base, sourceDate=None)],
                      [base,dict(base, listingIds=["Z2"], lei="213800VGJC18MRKMZC33")]):
            self.assertEqual(self.audit(links=links)["routes"]["identity_conflict"], 1)
        self.assertEqual(self.audit(links=[dict(base,listingIds=["Z","A"])])["routes"]["identity_conflict"],2)
        self.assertEqual(self.audit(published=[dict(listingIds=["B"],issuerLei=self.lei)])["reviewable"],0)

    def test_hold_incomplete_superseded_or_ambiguous_reports(self):
        base = self.report
        for retained in ([base,base], [base,dict(base,issuerLei="213800VGJC18MRKMZC33")],
                         [dict(base, listingIds=["Z2"])], [dict(base, mic="XSTO")],
                         [dict(base, metrics=dict(assets="9999",equity="7777"))],
                         [dict(base, revoked=True)], [dict(base,filings=base["filings"]*2)]):
            self.assertEqual(self.audit(retained=retained)["routes"]["report_hold"], 1)
        for change in (dict(published=None), dict(status="Void"), dict(held=True), dict(superseded=True), dict(restated=True),
                       dict(available="2026-07-02"), dict(url=self.url[:-1]+"1")):
            row = dict(base,filings=[dict(base["filings"][0],**change)])
            self.assertEqual(self.audit(retained=[row])["routes"]["report_hold"], 1)

    def test_index_must_uniquely_confirm_the_exact_report(self):
        ref = self.refs[self.lei][0]
        for choices in ([], [ref,ref], [dict(ref,url=self.url[:-1]+"1")],
                        [dict(ref,indexed="2026-03-04")], [dict(ref,period="2024-12-31")]):
            self.assertEqual(self.audit(references={self.lei:choices})["routes"]["report_hold"],1)

    def test_invalid_populations_fail_closed(self):
        with self.assertRaises(ValueError):
            self.audit(published=[dict(listingIds=["B"]),dict(listingIds=["B2"])])
        with self.assertRaises(ValueError):
            self.audit(published=[dict(listingIds=["B","Z"])])
        self.directory["companies"][1]["listingIds"].append("Z")
        with self.assertRaises(ValueError):
            self.audit()


class ReviewTests(unittest.TestCase):
    def test_retained_separate_from_index(self):
        sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"scripts"))
        try:
            from company_history import retained_filings
        finally:
            sys.path.pop(0)
        lei = "549300W1OGQF5LZIH349"
        url = f"https://filings.xbrl.org/filing/{lei}-2025-12-31-ESEF-NO-0"
        report = dict(issuerLei=lei, identityMatch="exact_isin_mic_figi_to_lei_unreviewed",
                      periodEnd="2025-12-31", listingIds=["A"],
                      filings=[dict(url=url,published="2026-03-01")])
        def run(**overrides):
            row=dict(id="A",kind="listed",route="review_filing",filings=[])
            row.update(overrides)
            return retained_filings([row],dict(companies=[dict(id="A",listingIds=["A"])]),
                                    [report,report],"2026-03-31")[0]
        self.assertEqual(len(run()["provisional"]),1)
        self.assertFalse(run()["filings"])
        self.assertFalse(run(filings=[dict(url=url)])["provisional"])
        self.assertFalse(run(kind="unlisted")["provisional"])
        self.assertEqual(run(lei="213800VGJC18MRKMZC33")["route"],"review_identity")
        report["filings"][0]["published"]="2025-12-01"
        self.assertFalse(run()["provisional"])

    def test_filings_backlog(self):
        sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"scripts"))
        try:
            from company_history import filing_backlog
        finally:
            sys.path.pop(0)
        a=dict(id="A",kind="listed",mic="XSTO",isin="SE0000108656",listingIds=["a","b"])
        b=dict(id="B",kind="unlisted",members=["entity:SE:1234567890"],listingIds=[])
        lei="549300W1OGQF5LZIH349"
        item=dict(listingIds=["a"],mic="XSTO",isin=a["isin"],lei=lei)
        def run(companies, links, stale=False):
            d=dict(companies=companies,generation=1,payloadHash="ok")
            h=dict(generation=1,payloadHash="bad" if stale else "ok",
                   coverage={c["id"]:dict(review="missing",needs=["issuerUpdate"]) for c in companies},
                   research={c["id"]:{} for c in companies})
            return {r["id"]:r for r in filing_backlog(d,h,links,{lei:[dict(reviewRequired=True)]})}
        out=run([a,b],[item])
        self.assertEqual(out["A"]["route"],"review_index")
        self.assertEqual(out["B"]["route"],"issuer_announcements")
        self.assertFalse(out["B"]["filings"])
        with self.assertRaises(ValueError):run([a],[item],True)
        for link in (dict(item,mic="XOSL"),dict(item,isin="SE0000108657")):
            self.assertFalse(run([a],[link])["A"]["filings"])
        self.assertFalse(run([a],[item,dict(item,listingIds=["b"],lei="213800VGJC18MRKMZC33")])["A"]["filings"])
        self.assertFalse(run([a,dict(a,id="C")],[item])["A"]["filings"])
        self.assertFalse(run([a,dict(a,id="C",listingIds=["c"])],[item,dict(item,listingIds=["c"])])["A"]["filings"])
        self.assertEqual(len(run([dict(b,id=str(i)) for i in range(1001)],[])),1001)


class SyncEvidence(unittest.TestCase):
    def setUp(self):
        import hashlib
        from datetime import datetime, timezone
        sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"scripts"))
        self.addCleanup(sys.path.pop,0)
        import company_history
        self.module=company_history
        self.now=datetime(2026,12,28,12,tzinfo=timezone.utc)
        self.at="2026-12-28T10:00:00Z"
        self.work=tempfile.TemporaryDirectory()
        self.addCleanup(self.work.cleanup)
        self.root=Path(self.work.name)
        self.data=self.root/"data"
        (self.data/"news-universe").mkdir(parents=True)
        a=dict(id="A",kind="listed",name="Alpha",listingIds=["A","A2"],aliases=["Z","Alpha B"],members=["listing:XHEL:A"])
        b=dict(id="unlisted:b",kind="unlisted",name="Beta",listingIds=[],members=["entity:NO:000123456"])
        coverage=dict(total=2,generation=4,listed=1,unlisted=1)
        self.directory=dict(generation=4,payloadHash="fixture",companies=[a,b],coverage=coverage)
        self.reg=dict(generation=4,payloadHash="fixture",signed=True,companyCoverage=coverage,
                      added=[dict(id=c['members'][0],kind=c['kind'],status='enabled',admittedGeneration=4)
                             for c in (a,b)])
        self.history=dict(generation=4,payloadHash="fixture",coverage={"A":{"review":"aging"},
                          "unlisted:b":{"review":"missing"}})
        self.put("../watchlist",dict(tickers=[dict(ticker="A",name="Alpha",onboarding="listing:XHEL:A")]))
        self.put("signals",dict(generated=self.at,companies=[dict(ticker="A",name="Alpha",stories=[])]))
        self.put("listing-coverage-v1",dict(records=[dict(id="A2",name="Alpha B",venue="Helsinki")]))
        self.put("grid-listing-expansion-v1",dict(records=[]))
        def digest(parts):return hashlib.sha256(json.dumps(parts).encode()).hexdigest()
        self.query=dict(identity=digest(["Alpha B","Helsinki"]),status="complete",attempted=self.at,
                        success=self.at,raw="never copy")
        self.index=dict(generated=self.at,rotation=["A2","Z"],queries={"A2":self.query,"Z":self.query})
        self.card=dict(id="b",aliases=["Beta"],onboarding="entity:NO:000123456")
        self.put("unlisted-news-reviewed-n41",dict(companies=[self.card]))
        self.outcome=dict(identity=digest(["entity:NO:000123456",["Beta"]]),
                          status="no_usable_results_or_unconfirmed",lastAttempt=self.at,
                          lastSuccess=self.at,freshNamedReferences=0,raw="never copy")
        self.latest=dict(attemptedAt=self.at,coverage={"b":self.outcome})

    def put(self,name,value):
        (self.data/(name+".json")).write_text(json.dumps(value),encoding="utf8")

    def snapshot(self):
        self.put("unlisted-news-latest-n41",self.latest)
        self.put("news-universe/index",self.index)
        return self.module.sync_evidence(self.data,self.directory,self.reg,self.history,self.now,
                                         primary_receipt=getattr(self,"receipt",None))

    def test_exact_classes_no_alias_or_inferred_success(self):
        rows=self.snapshot()
        self.assertEqual(set(rows),{"A","unlisted:b"})
        self.assertEqual(rows["A"]["history"],"aging")
        self.assertEqual(set(rows["A"]["primary"]),{"A"})
        self.assertEqual(rows["A"]["primary"]["A"]["status"],"signal_observed")
        self.assertNotIn("success",rows["A"]["primary"]["A"])
        self.assertEqual(set(rows["A"]["rotating"]),{"A2"})
        self.assertEqual(rows["A"]["rotating"]["A2"]["status"],"complete")
        self.assertEqual(rows["unlisted:b"]["unlisted"]["status"],"no_usable_results")
        self.assertEqual(rows["unlisted:b"]["unlisted"]["freshNamedReferences"],0)
        self.assertNotIn("never copy",json.dumps(rows))

    def primary(self,codes,stamp=None):
        import sources
        stamp=stamp or self.at
        entry=dict(ticker="A",name="Alpha",onboarding="listing:XHEL:A",locales=["en","no"])
        self.put("../watchlist",dict(tickers=[entry]))
        self.put("signals",dict(generated=stamp,companies=[dict(ticker="A",name="Alpha")]))
        scope,jobs=sources._primary_roster([entry],[],stamp,self.reg)
        record=dict(at=stamp,rotation=jobs["A"],outcomes=codes,deferred=codes.count("D"),
                    empty=codes.count("E"),succeeded=codes.count("E")+codes.count("N"),
                    attempted=2-codes.count("D"),scanScope=sources._job_key([scope,jobs["A"],codes]))
        record["status"]=("queued" if codes=="DD" else "unavailable" if codes=="FF" else
                          "complete" if record["succeeded"]==2 else "partial")
        self.receipt=record
        return self.snapshot()

    def test_listing_and_company_results_are_distinct(self):
        for codes,state in (("EE","empty"),("EN","nonempty"),("FF","failed"),
                            ("DE","partial"),("EF","partial"),("DD","deferred")):
            rows=self.primary(codes)
            self.assertEqual(rows["A"]["primary"]["A"]["search"],state)
            self.assertEqual(rows["A"]["search"],"complete" if codes in ("EE","EN") else "partial")
            self.assertEqual(rows["unlisted:b"]["search"],"no_usable_results")
            self.assertNotIn("Alpha",json.dumps(rows))
        self.query["status"]="needs_search_alias"
        self.assertEqual(self.primary("EE")["A"]["search"],"partial")
        self.card.update(aliases=[],name="Beta")
        self.put("unlisted-news-reviewed-n41",dict(companies=[self.card]))
        self.assertEqual(self.snapshot()["unlisted:b"]["search"],"needs_search_alias")

    def test_primary_receipt_stale_tampered_and_missing(self):
        rows=self.primary("EE","2026-12-20T09:00:00Z")
        self.assertEqual(rows["A"]["primary"]["A"]["search"],"stale")
        for change in (dict(at="2026-12-29T00:00:00Z"),dict(outcomes="bad"),dict(private=True)):
            self.primary("EE")
            self.receipt.update(change)
            self.assertNotIn("search",self.snapshot()["A"]["primary"]["A"])
        self.primary("EE")
        self.put("signals",dict(generated=self.at,companies=[dict(ticker="A",name="Alpha",onboarding="wrong")]))
        self.assertNotIn("search",self.snapshot()["A"]["primary"]["A"])

    def test_search_falls_back_without_dropping_prior_sync(self):
        legacy=self.module.with_sync(self.history,self.snapshot())
        rows=self.primary("EE")
        self.assertEqual(self.module.with_sync(self.history,rows),legacy)
        self.assertEqual(self.module.with_sync(self.history,rows,len(legacy)),legacy)
        self.index["primarySearch"]=self.receipt
        self.receipt=None
        self.assertNotIn("search",self.snapshot()["A"])
        self.assertEqual(rows["A"]["primary"]["A"]["search"],"empty")


    def test_previous_success_cannot_turn_a_deferral_into_a_zero(self):
        self.outcome["status"]="provider_skipped_after_error"
        self.query.update(status="retry",success="2026-12-26T10:00:00Z")
        rows=self.snapshot()
        self.assertEqual(rows["A"]["rotating"]["A2"]["status"],"retry")
        unlisted=rows["unlisted:b"]["unlisted"]
        self.assertEqual(unlisted["status"],"deferred")
        self.assertNotIn("freshNamedReferences",unlisted)
        self.assertEqual(unlisted["lastSuccess"],self.at)

    def test_reject_stale_snapshot_and_conflicting_identity(self):
        for obj,key,value in ((self.reg,"signed",False),(self.history,"generation",True),
                              (self.directory,"payloadHash","stale")):
            before=obj[key]
            obj[key]=value
            self.assertIsNone(self.snapshot())
            obj[key]=before
        self.query["identity"]="wrong"
        self.outcome["identity"]="wrong"
        self.put("signals",dict(generated=self.at,generation=3,payloadHash="old",
                                companies=[dict(ticker="A",name="Alpha")]))
        rows=self.snapshot()
        self.assertEqual(rows["A"]["primary"]["A"]["status"],"missing")
        self.assertEqual(rows["A"]["rotating"]["A2"]["status"],"missing")
        self.assertEqual(rows["unlisted:b"]["unlisted"]["status"],"missing")

    def test_unknown_zero_and_restricted_results_do_not_count(self):
        del self.outcome["lastSuccess"]
        self.query["reviewRequired"]=True
        rows=self.snapshot()
        self.assertEqual(rows["A"]["rotating"]["A2"]["status"],"missing")
        self.assertEqual(rows["unlisted:b"]["unlisted"],{"status":"missing"})

    def test_repeated_tickers_and_flagged_signals_cannot_prove_scan_success(self):
        signal=dict(ticker="A",name="Alpha")
        for companies in ([signal,signal],[dict(signal,private=True)],[dict(signal,name="Other")]):
            self.put("signals",dict(generated=self.at,companies=companies))
            self.assertEqual(self.snapshot()["A"]["primary"]["A"],{"status":"missing"})
        self.history["coverage"]["A"]["review"]="private note"
        self.assertIsNone(self.snapshot())

    def test_bad_optional_input_preserves_unrelated_routes(self):
        for rotation in (None, {}, "A2", [["A2"]], ["A2","A2"]):
            self.index["rotation"]=rotation
            rows=self.snapshot()
            self.assertNotIn("rotating",rows["A"])
            self.assertIn("primary",rows["A"])
        self.index["rotation"]=["A2"]
        self.put("grid-listing-expansion-v1",dict(records=[None]))
        self.assertNotIn("rotating",self.snapshot()["A"])
        self.put("signals",dict(generated=self.at,companies=[{},None]))
        self.assertEqual(self.snapshot()["A"]["primary"]["A"],{"status":"missing"})
        (self.data/"news-universe/index.json").write_text("bad",encoding="utf8")
        self.assertEqual(self.module._optional_input(self.data/"news-universe/index.json",self.directory),{})

    def test_optional_status_never_truncates_prior_evidence(self):
        rows=self.snapshot()
        full=self.module.with_sync(self.history,rows)
        self.assertEqual(json.loads(full)["sync"],rows)
        self.assertEqual(self.module.with_sync(self.history,rows,len(full)),full)
        fallback=self.module.with_sync(self.history,rows,len(full)-1)
        self.assertEqual(json.loads(fallback),self.history)
        self.assertNotIn("sync",self.history)

    def test_old_future_and_missing_results_stay_distinct(self):
        self.query.update(success="2026-11-11T00:00:00Z",attempted="2026-11-11T00:00:00Z")
        self.outcome.update(lastSuccess="2026-12-30T12:00:00Z")
        rows=self.snapshot()
        self.assertEqual(rows["A"]["rotating"]["A2"]["status"],"stale")
        self.assertEqual(rows["unlisted:b"]["unlisted"]["status"],"missing")
        self.latest={}
        self.index={}
        (self.root/"watchlist.json").unlink()
        rows=self.snapshot()
        self.assertEqual(rows["unlisted:b"]["unlisted"]["status"],"missing")
        self.assertNotIn("primary",rows["A"])
        self.assertNotIn("rotating",rows["A"])


class IsolatedCompanyBuild(unittest.TestCase):
    def test_runpy_with_no_scripts_on_import_path(self):
        root = Path(__file__).resolve().parents[1]
        script = root / "scripts/build_public_pages_v122.py"
        manifest = {
            "files": ["data/company-directory-v1.json", "data/onboarding-registry.json",
                      "data/unlisted-news-reviewed-n41.json", "data/unlisted-news-latest-n41.json"],
            "patterns": [],
            "derived": ["data/company-history-v1.json"],
        }
        code = ("import json,runpy,sys; before=sys.path.copy(); "
                "runpy.run_path(sys.argv[1])['build'](sys.argv[2],sys.argv[3],json.loads(sys.argv[4])); "
                "assert before==sys.path")
        with tempfile.TemporaryDirectory() as work:
            out = Path(work) / "site"
            subprocess.run([sys.executable, "-I", "-c", code, str(script), str(root),
                            str(out), json.dumps(manifest)], cwd=work, check=True, timeout=30)
            result = json.loads((out / "data/company-history-v1.json").read_text(encoding="utf-8"))
            directory = json.loads((out / "data/company-directory-v1.json").read_text(encoding="utf-8"))
            self.assertEqual(result["generation"], directory["generation"])
            self.assertEqual(set(result["periods"]), {c["id"] for c in directory["companies"]})
            self.assertTrue(set(result["addedAt"]) <= result["periods"].keys())
            self.assertFalse((out / "scripts").exists())


class CompanyEvidence(unittest.TestCase):
    def setUp(self):
        sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'scripts'))
        self.addCleanup(sys.path.pop, 0)
        from company_history import archive
        self.archive = archive
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.data = Path(tmp.name)
        for k in ('reviewed','latest'):
            self.put('unlisted-news-'+k+'-n41', {'items': []})
        self.rows = [{'id':'A','listingIds':['A','ALT']},{'id':'unlisted:b','listingIds':[]}]
        self.quarter = dict(asOf='2025-03-31',period='Q1 2025 (three months)',currency='USD',
                            sourceUrl='https://example.org/results',metrics={'netIncome':0})

    def put(self, name, data):
        p = self.data / (name+'.json')
        p.parent.mkdir(exist_ok=True)
        p.write_text(json.dumps(data))

    def result(self):
        return self.archive(self.data, dict(companies=self.rows, generation=3, payloadHash='fixture'))['coverage']

    def test_missing_fields_are_per_company_and_recomputed_with_each_build(self):
        self.rows[0].update(kind='listed', sector='Industrials', aliases=['AA','A'])
        self.rows[1].update(kind='unlisted')
        missing = self.result()
        self.assertEqual(set(missing), {'A','unlisted:b'})
        self.assertEqual(set(missing['A']['needs']), {'registry','quarter','issuerUpdate'})
        self.assertEqual(set(missing['unlisted:b']['needs']), {'activity','registry','issuerUpdate'})
        self.put('fundamentals', {'companies': {'ALT': self.quarter}})
        refreshed = self.result()
        self.assertNotIn('quarter', refreshed['A']['needs'])
        self.assertIn('registry', refreshed['A']['needs'])
        self.assertEqual(refreshed['A']['quarter']['metrics']['netIncome'], 0)
        self.put('fundamentals', {'companies': {}})
        self.assertIn('quarter', self.result()['A']['needs'])

    def test_boolean_and_wrong_snapshot_generation_cannot_publish_registry_facts(self):
        from datetime import datetime, timezone
        from company_history import company_key
        self.rows[1].update(kind='unlisted', members=['entity:NO:916922140'])
        row = dict(identity=company_key(self.rows[1]), status='retry',
                   matched=datetime.now(timezone.utc).date().isoformat(),
                   facts=dict(organisation='916922140'))
        for gen, digest, valid in ((1,'fixture',True), (True,'fixture',False), (1,'other',False)):
            self.put('news-universe/index',dict(official=dict(generation=gen, payloadHash=digest,
                                                       records={'unlisted:b':row})))
            result = self.archive(self.data, dict(companies=self.rows, generation=1, payloadHash='fixture'))
            facts = result['coverage']['unlisted:b']
            self.assertEqual('registry' in facts,valid)
            self.assertIn('registryRetry' if valid else 'registry', facts['needs'])

    def test_relationship_publication_preserves_issuer_gap(self):
        graph=json.loads((Path(__file__).resolve().parents[1]/'data/company-relationships.json').read_text(encoding='utf8'))
        graph['entities']=[dict(id='parent', name='Parent', aliases=['Parent'], listingId='ALT'),
                           dict(id='child', name='Child', aliases=['Child'], profileId='unlisted:b')]
        e=dict(graph['relationships'][0], **{'from':'parent','to':'child'})
        graph['relationships']=[e]
        self.put('company-relationships',graph)
        rows=self.result()
        for row in rows.values():
            self.assertEqual(row['lastEvidence'],e['disclosedOn'])
            self.assertNotIn('lastIssuerReference',row)
            self.assertIn('issuerUpdate',row['needs'])
            self.assertEqual(row['sources'][0]['kind'],'Relationship disclosure')
        e['candidate']=True
        self.put('company-relationships',graph)
        self.assertEqual(self.result()['A']['review'],'missing')

    def test_utc_day_of_first_verified_release(self):
        x=dict(ticker='ALT',url='https://example.org/a',published='2025-02-01T00:40:00+02:00',identityTier='issuer_verified')
        self.put('news-store/2025-02',{'items':[dict(x,published='2025-02-01T01:40:00Z'),x]})
        row=self.result()['A']
        self.assertEqual(row['lastPublication'],'2025-01-31')
        self.assertEqual(row['lastIssuerReference'],'2025-01-31')

    def test_recent_period_without_publication_stays_queued(self):
        from datetime import datetime, timedelta, timezone
        stamp = datetime.now(timezone.utc).date() - timedelta(days=1)
        self.put('fundamentals',{'companies':{'ALT':dict(self.quarter, asOf=stamp.isoformat())}})
        row=self.result()['A']
        self.assertIn('issuerUpdate',row['needs'])
        self.assertNotIn('lastPublication',row)
        self.assertEqual(row['lastEvidence'],stamp.isoformat())

    def test_period_is_not_a_release_and_per_share_is_not_a_total(self):
        report = dict(self.quarter,metrics={'eps':0,'dividendPerShare':0.1,'netIncome':-20})
        self.put('fundamentals',{'companies':{'ALT':report}})
        row = self.result()['A']
        self.assertNotIn('lastPublication', row)
        self.assertEqual(row['quarter']['units'],dict(eps='USD/share',dividendPerShare='USD/share',netIncome='USD'))
        self.put('fundamentals',{'companies':{'ALT':dict(report,published='2025-05-01')}})
        row = self.result()['A']
        self.assertEqual(row['lastPublication'],'2025-05-01')
        self.assertEqual(row['lastEvidence'],'2025-05-01')
        self.assertEqual(row['quarter']['asOf'],'2025-03-31')
        self.assertNotIn('lastPublication',self.result()['unlisted:b'])

    def test_arrival_and_rebuild(self):
        self.rows.extend(dict(id=str(i), listingIds=[str(i)]) for i in range(610))
        self.assertEqual(len(self.result()),612)
        self.assertEqual(self.result()['609']['review'],'missing')
        self.put('fundamentals',{'companies':{'609':self.quarter}})
        self.assertEqual(self.result()['609']['quarter']['metrics']['netIncome'],0)
        self.assertEqual(self.result()['609']['review'],'aging')
        self.assertNotIn('published',self.result()['609']['quarter'])

    def test_ambiguous_and_invalid_reports(self):
        for bad in [dict(currency='usd'),dict(sourceUrl='http://x'),dict(asOf='2099-01-01'),
                    dict(metrics={'netIncome':True}),dict(published='2025-02-01')]:
            self.put('fundamentals',{'companies':{'ALT':dict(self.quarter,**bad)}})
            self.assertNotIn('quarter',self.result()['A'])
        self.put('fundamentals',{'companies':{'A':self.quarter,'ALT':dict(self.quarter,currency='EUR')}})
        self.assertNotIn('quarter',self.result()['A'])

    def test_source_links_exclude_mentions_and_duplicates(self):
        item = dict(ticker='ALT',url='https://example.org/a',published='2025-01-01',identityTier='issuer_verified')
        self.put('news-store/2025-01',{'items':[item, item,dict(item,published='2025-01-06',identityTier='named_reference',url='https://example.org/b'),
                dict(item,url='https://example.org/c',routine=True),dict(item,url='https://x@y.org/')]})
        self.assertEqual(self.result()['A']['lastIssuerReference'],'2025-01-01')
        self.assertFalse(self.result()['A']['sources'])
        self.assertNotIn('https://',json.dumps(self.result()))

    def test_unique_sec_match(self):
        issuer = dict(issuerCik='0000000001', listingIds=['ALT'], identityMatch='sec_issuer_listing',consolidationVerified=True)
        item = dict(sourceIssuer=issuer['issuerCik'],sourceAccession='0000000001-25-123456',
                    sourceFeed='sec_edgar',match='issuer_code',filingDate='2025-01-01',form='10-K',
                    url='https://www.sec.gov/Archives/edgar/data/1/000000000125123456/0000000001-25-123456-index.htm')
        self.put('sec-filings',{'items':[item,dict(item,url='https://other.example/')]})
        self.assertFalse(self.result()['A']['sources'])
        self.put('fundamentals-sec-v1',{'companies':[issuer]})
        self.assertEqual(self.result()['A']['sources'][0]['kind'],'SEC 10-K')
        self.rows.append(dict(id='B',listingIds=['B']))
        self.put('fundamentals-sec-v1',{'companies':[issuer,dict(issuer,listingIds=['B'])]})
        self.assertFalse(self.result()['A']['sources'])

    def sec_inputs(self):
        self.rows[0].update(kind='listed', mic='XNYS')
        self.rows[1]['kind'] = 'unlisted'
        cik, acc = '0000000001', '0000000012-25-123456'
        url = f"https://www.sec.gov/Archives/edgar/data/1/{acc.replace('-', '')}/{acc}-index.htm"
        filing = dict(sourceIssuer=cik, sourceAccession=acc, sourceFeed='sec_edgar',
                      match='issuer_code', filingDate='2025-05-01', form='10-Q', url=url)
        meta = dict(listingIds=['XNYS:A'], status='ok', records=1, lastSuccess='2025-05-02T10:00:00Z',
                    path=f'data/sec-companyfacts/{cik}.json')
        row = dict(tag='NetIncomeLoss', unit='USD', start='2025-01-01', end='2025-03-31',
                   filed=filing['filingDate'], sourceUrl=url, accession=acc, form='10-Q', value=0)
        return meta, filing, row

    def sec_run(self, meta, filing, rows, extra=(), doc_changes=None):
        cik = '0000000001'
        def key(x):
            return '|'.join(x[k] for k in ('tag','unit','start','end','accession'))
        doc = dict(cik=cik, taxonomy='us-gaap', lastSuccess=meta['lastSuccess'],
                   records={key(x): x for x in rows})
        doc.update(doc_changes or {})
        self.put('sec-companyfacts/index', dict(issuers={cik:meta}))
        self.put('sec-companyfacts/'+cik, doc)
        self.put('sec-filings', dict(items=[filing, *extra]))
        return self.result()['A']

    def test_quarter_filing_exact_period_units_and_comparatives(self):
        meta, filing, row = self.sec_inputs()
        rows = [row, dict(row, tag='EarningsPerShareDiluted', unit='USD/shares', value=-0.25),
                dict(row, tag='Revenues', value=50),
                dict(row, start='2024-01-01', end='2024-03-31', value=99),
                dict(row, start='2024-10-01', value=100)]
        result = self.sec_run(dict(meta,records=len(rows)), filing, rows)
        self.assertNotIn('quarter', result['needs'])
        q = result['quarter']
        self.assertEqual(q['metrics'], {'eps':-0.25, 'revenue':50, 'netIncome':0})
        self.assertEqual(q['units'], {'eps':'USD/share','revenue':'USD','netIncome':'USD'})
        self.assertEqual(q['published'], filing['filingDate'])
        self.assertEqual(q['sourceUrl'], filing['url'])
        self.assertEqual(q['periodStart'], row['start'])
        self.assertEqual(q['asOf'], row['end'])
        self.assertEqual(q['accession'], filing['sourceAccession'])
        self.assertNotIn('Q1', q['period'])

    def test_unmatched_and_competing_issuers_do_not_inherit_quarters(self):
        meta, filing, row = self.sec_inputs()
        for bad in (dict(listingIds=['A']),dict(listingIds=['XNAS:A']),dict(status='deferred'),
                    dict(path='data/sec-companyfacts/0000000002.json'),dict(records=True),
                    dict(records=2),dict(lastSuccess='2025-04-30T12:05:01Z')):
            with self.subTest(bad=bad):
                self.assertIn('quarter', self.sec_run(dict(meta,**bad),filing,[row])['needs'])
        for changes in (dict(taxonomy='ifrs'),dict(cik='0000000002'),dict(lastSuccess='2025-05-01T10:00:00Z')):
            self.assertNotIn('quarter', self.sec_run(meta,filing,[row],doc_changes=changes))
        self.put('fundamentals-sec-v1',dict(companies=[dict(issuerCik='0000000002',
                 listingIds=['ALT'], identityMatch='sec_issuer_listing',consolidationVerified=True)]))
        self.assertNotIn('quarter', self.sec_run(meta,filing,[row]))

    def test_quarter_invalid_values_dates_and_sources(self):
        meta, filing, row = self.sec_inputs()
        for bad in (dict(value=True),dict(value=2**53),dict(value=float('inf')),dict(unit='EUR'),
                    dict(start='2024-10-01'),dict(start='2024-01-01',end='2024-03-31'),
                    dict(start='2025-02-01',end='2025-05-02'),dict(filed='2025-05-02'),
                    dict(end='2025-02-29'),dict(sourceUrl='https://example.org/'),
                    dict(accession='0000000002-25-123456'),dict(form='10-K')):
            with self.subTest(bad=bad):
                self.assertNotIn('quarter',self.sec_run(meta,filing,[dict(row,**bad)]))
        for bad in (dict(sourceIssuer='0000000002'),dict(sourceFeed='other'),dict(match='mention'),
                    dict(url='https://example.org/'),dict(filingDate='2099-01-01')):
            self.assertNotIn('quarter',self.sec_run(meta,dict(filing,**bad),[row]))

    def test_quarter_conflict_amendment_and_review_precedence(self):
        meta, filing, row = self.sec_inputs()
        for extra in ([dict(row,start='2025-01-02')], [dict(row,form='10-Q/A',accession='0000000002-25-222222')],
                      [dict(row,tag='Revenues',value=20),dict(row,tag='SalesRevenueNet',value=30)]):
            self.assertNotIn('quarter',self.sec_run(dict(meta,records=1+len(extra)),filing,[row,*extra]))
        self.assertNotIn('quarter',self.sec_run(meta,filing,[row],[dict(filing,form='10-Q/A')]))
        self.put('fundamentals',{'companies':{'ALT':self.quarter}})
        self.assertEqual(self.sec_run(meta,filing,[row])['quarter']['sourceUrl'],self.quarter['sourceUrl'])
        self.put('fundamentals',{'companies':{'ALT':self.quarter,'A':dict(self.quarter,currency='EUR')}})
        self.assertNotIn('quarter',self.sec_run(meta,filing,[row]))

    def test_quarter_grid_identity_and_later_filings(self):
        meta, filing, row = self.sec_inputs()
        self.rows[0]['listingIds'] = ['grid:XNYS:A']
        meta['listingIds'] = ['grid:XNYS:A']
        self.assertIn('quarter', self.sec_run(meta,filing,[row]))
        other = '0000000012-25-123457'
        new = dict(filing, form='10-Q/A', filingDate='2025-05-02', sourceAccession=other,
                   url=f"https://www.sec.gov/Archives/edgar/data/1/000000001225123457/{other}-index.htm")
        self.assertNotIn('quarter', self.sec_run(meta,filing,[row],[new]))
        newer = dict(row, accession=other, filed='2025-05-02', sourceUrl=new['url'])
        self.assertNotIn('quarter', self.sec_run(dict(meta,records=2),filing,[row,newer]))
        self.rows[0]['reviewRequired'] = True
        self.assertNotIn('quarter', self.sec_run(meta,filing,[row]))

    def test_quarter_publication_flags_and_missing_index(self):
        meta, filing, row = self.sec_inputs()
        for bad in (dict(held=True), dict(reviewRequired=True), dict(private=True),
                    dict(public=False), dict(status='held'), dict(visibility='private')):
            with self.subTest(bad=bad):
                self.assertNotIn('quarter',self.sec_run(dict(meta,**bad),filing,[row]))
                self.assertNotIn('quarter',self.sec_run(meta,filing,[row],doc_changes=bad))
                self.assertNotIn('quarter',self.sec_run(meta,filing,[dict(row,**bad)]))
                self.assertNotIn('quarter',self.sec_run(meta,filing,[row],[dict(filing,**bad)]))
        self.sec_run(meta,filing,[row])
        index = self.data/'sec-companyfacts/index.json'
        self.put('sec-companyfacts/index',dict(private=True,issuers={'0000000001':meta}))
        self.assertNotIn('quarter',self.result()['A'])
        index.write_text('{')
        self.assertNotIn('quarter',self.result()['A'])
        index.unlink()
        self.assertNotIn('quarter',self.result()['A'])

    def test_quarter_bounded_optional_cache(self):
        meta, filing, row = self.sec_inputs()
        self.assertIn('quarter',self.sec_run(meta,filing,[row]))
        path = self.data/'sec-companyfacts/0000000001.json'
        path.write_bytes(path.read_bytes().ljust(2_000_001,b' '))
        self.assertIn('quarter',self.result()['A']['needs'])
        path.write_text('{')
        self.assertIn('quarter',self.result()['A']['needs'])
        path.unlink()
        self.assertIn('quarter',self.result()['A']['needs'])

    def test_full_venue_symbol_pair(self):
        self.rows[0]['mic']='XNYS'
        self.put('sec-companyfacts/index',dict(issuers={'0000000001':{'listingIds':['XNYS:A'],'status':'ok'}}))
        self.put('sec-filings',{'items':[dict(sourceIssuer='0000000001',sourceAccession='0000000001-25-123456',
                    sourceFeed='sec_edgar',match='issuer_code',filingDate='2025-01-01',form='10-Q',
                    url='https://www.sec.gov/Archives/edgar/data/1/000000000125123456/0000000001-25-123456-index.htm')]})
        self.assertEqual(self.result()['A']['sources'][0]['kind'],'SEC 10-Q')
        self.rows[0]['mic']='XNAS'
        self.assertFalse(self.result()['A']['sources'])

    def test_esef_does_not_confirm_identity(self):
        lei = '12345678901234567890'
        url = 'https://filings.xbrl.org/filing/'+lei+'-2025-01-01-ESEF-0'
        self.put('fundamentals-esef-v1',dict(companies=[dict(issuerLei=lei,listingIds=['A'],
            periodEnd='2025-01-01',identityMatch='exact_isin_mic_figi_to_lei_unreviewed',
            filings=[dict(url=url,published='2025-03-01')])]))
        row = self.result()['A']
        self.assertIn('filingReview',row['needs'])
        self.assertEqual(row['review'],'missing')
        self.assertEqual(row['sources'][0]['kind'],'ESEF candidate')

    def test_issuer_activity_separate_from_mentions_and_duplicate_urls(self):
        stamp = '2025-01-01T10:00:00Z'
        issuer = dict(ticker='ALT', published=stamp, url='https://example.org/report',
                      category='Contracts', identityTier='issuer_verified')
        mention = dict(issuer, ticker='A', published='2025-03-01T10:00:00Z',
                       url='https://example.org/mention', identityTier='named_reference')
        self.put('news-store/2025-01', {'items': [issuer, dict(issuer, ticker='A'), mention,
                  dict(issuer, published='2099-01-01', url='https://future.example/'),
                  dict(issuer, url='https://example.org/other', routine=True)]})
        self.put('unlisted-news-reviewed-n41', {'items': [dict(company='b', tier='issuer announcement',
                  date='2025-02-01', category='Products', url='https://example.org/product')]})
        self.put('unlisted-news-latest-n41', {'items': [dict(company='b', tier='named reference',
                  date='2025-04-01', category='Funding', url='https://news.google.com/rss/articles/id')]})
        data = self.archive(self.data, dict(companies=self.rows, generation=3, payloadHash='fixture'))
        self.assertEqual(data['research']['A']['evidence']['issuer'],
                         {'latest':'2025-01-01', 'topics':['Contracts'], 'count':1})
        self.assertEqual(data['research']['A']['evidence']['mention']['latest'], '2025-03-01')
        private = data['research']['unlisted:b']['evidence']
        self.assertEqual(private['issuer']['topics'], ['Products'])
        self.assertEqual(private['mention']['latest'], '2025-04-01')
        self.assertEqual(data['coverage']['A']['lastEvidence'], '2025-01-01')
        self.assertEqual(data['coverage']['unlisted:b']['lastEvidence'], '2025-02-01')
        self.assertNotIn('https://example.org/report', json.dumps(data['research']))

    def test_mixed_tier_duplicates_are_order_independent(self):
        item = dict(ticker='ALT', url='https://example.org/a', published='2025-02-01',
                    identityTier='issuer_verified', category='Products')
        rows = [dict(item, identityTier='named_reference', category='Funding', published='2025-01-02'),
                dict(item, published='2025-03-04'), item]
        outputs = []
        for items in (rows, rows[::-1]):
            self.put('news-store/2025-01', {'items':items})
            doc = self.archive(self.data, dict(companies=self.rows, generation=3, payloadHash='fixture'))
            outputs.append(doc)
            self.assertEqual(doc['coverage']['A']['lastIssuerReference'], '2025-02-01')
            self.assertEqual(doc['research']['A']['evidence'],
                             {'issuer':{'count':1,'latest':'2025-02-01','topics':['Products']}})
            self.assertEqual(doc['periods']['A'], {'2025-02':1})
        self.assertEqual(*outputs)

    def test_unlisted_identity(self):
        self.rows[1]['name']='Fixture'
        self.put('unlisted-news-reviewed-n41',dict(companies=[dict(id='b',activityEvidence=dict(
            name='Fixture',label='Industry',date='2025-01-01',url='https://example.org/'))],items=[]))
        self.assertEqual(self.result()['unlisted:b']['activity']['label'],'Industry')
        self.rows[1]['name']='Another'
        self.assertNotIn('activity',self.result()['unlisted:b'])


class IntelligenceTests(unittest.TestCase):
    def setUp(self):
        from datetime import datetime, timezone
        from unittest.mock import patch
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.data = Path(self.temp.name) / "data"
        self.data.mkdir()
        with patch.object(sys, "path", [str(Path(__file__).resolve().parents[1] / "scripts"), *sys.path]):
            import company_history
        self.module = company_history
        self.now = datetime(2026, 1, 3, 10, tzinfo=timezone.utc)
        self.directory = dict(generation=7, payloadHash="test", coverage=dict(total=2,generation=7,listed=1,unlisted=1), companies=[
            dict(id="A", kind="listed", listingIds=["A", "B"]),
            dict(id="unlisted:x", kind="unlisted", listingIds=[])])
        self.base = dict(ticker="A", identityTier="issuer_verified", type="disclosure",
                         published="2025-12-30T12:00:00Z", url="https://example.org/1",
                         headline="Do not copy", category="Do not copy")

    def write(self, name, obj):
        path = self.data / (name + ".json")
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(obj), encoding="utf-8")

    def daily(self, *rows, extra=(), reviewed=()):
        self.directory['payloadHash'] = 'a' * 64
        self.write('company-directory-v1', self.directory)
        self.write('onboarding-registry', dict(signed=True, generation=7, payloadHash='a' * 64,
                                               companyCoverage=self.directory['coverage']))
        for folder in ('news-store', 'news-universe'):
            self.write(folder + '/index', dict(generated='2026-01-03T09:00:00Z'))
            self.write(folder + '/2025-12', dict(items=list(rows if folder == 'news-store' else extra)))
            self.write(folder + '/2026-01', dict(items=[]))
        self.write('unlisted-news-reviewed-n41', dict(reviewed='2026-01-03', items=list(reviewed)))
        return self.rebuild_daily()

    def rebuild_daily(self):
        import hashlib
        self.module.publish_intelligence(self.data.parent, daily=True, now=self.now)
        parent = json.loads((self.data / 'company-intelligence-v1.json').read_bytes())
        raw = (self.data / 'company-issuer-daily-v1.json').read_bytes()
        self.assertEqual(parent['issuerDailySha256'], hashlib.sha256(raw).hexdigest())
        self.assertLessEqual(len(raw), self.module.ISSUER_DAILY_LIMIT)
        return raw, json.loads(raw)

    def test_bad_issuer_clock_isolates_listed_month(self):
        bad = dict(self.base, url='https://example.org/bad')
        bad.pop('published')
        for fields in ({}, {'published': None}, {'published': 0},
                       {'published': '2026-02-30'}, {'published': '2025-12-30T01:02:03'}):
            with self.subTest(fields=fields):
                _, doc = self.daily(self.base, extra=[dict(bad, **fields)])
                for d in doc['days']:
                    expected = ({'status': 'unavailable'} if d['date'] < '2026-01-01'
                                else {'status': 'available', 'items': []})
                    self.assertEqual(d['listed'], expected)
                    self.assertEqual(d['unlisted'], {'status': 'available', 'items': []})
        self.daily(self.base)
        self.write('news-store/2026-01', {'items': [bad]})
        days = self.rebuild_daily()[1]['days']
        self.assertEqual(days[2]['listed']['items'][0]['companyId'], 'A')
        self.assertTrue(all(d['listed'] == {'status': 'unavailable'} for d in days[4:]))

    def test_bad_reviewed_clock_isolates_full_unlisted_window(self):
        bad = dict(company='x', tier='issuer publication', dateType='publication date',
                   url='https://example.org/unlisted')
        for row in (bad, dict(bad, date='not-a-date')):
            _, doc = self.daily(self.base, reviewed=[row])
            self.assertTrue(all(d['unlisted'] == {'status': 'unavailable'} for d in doc['days']))
            self.assertEqual(doc['days'][2]['listed']['items'][0]['companyId'], 'A')
        _, doc = self.daily(dict(self.base, identityTier='named_reference', published=None))
        self.assertTrue(all(d['listed'] == {'status': 'available', 'items': []} for d in doc['days']))

    def test_daily_rollover_and_public_projection(self):
        unlisted = dict(company='x', tier='issuer publication', dateType='publication date',
                        date='2026-01-01', url='https://example.org/private-test', detail='Do not copy')
        raw, doc = self.daily(dict(self.base, identityTier='named_reference', url='https://example.org/r'),
                              dict(self.base, ticker='B', secret='Do not copy'), reviewed=[unlisted])
        self.assertEqual(raw, self.rebuild_daily()[0])
        for forbidden in (b'example.org', b'Do not copy', b'secret', b'headline'):
            self.assertNotIn(forbidden, raw)
        self.assertEqual([d['date'] for d in doc['days']],
                         ['2025-12-28','2025-12-29','2025-12-30','2025-12-31',
                          '2026-01-01','2026-01-02','2026-01-03'])
        self.assertEqual(doc['days'][1]['listed'], dict(status='available', items=[]))
        item, = doc['days'][2]['listed']['items']
        self.assertEqual((item['companyId'], item['listingId'], item['row']), ('A', 'B', 1))
        self.assertEqual(doc['inputs'][item['file']]['capturedAt'], '2026-01-03T09:00:00Z')
        other, = doc['days'][4]['unlisted']['items']
        self.assertEqual((other['companyId'], other['listingId']), ('unlisted:x', None))
        self.assertEqual((doc['generation'], doc['payloadHash']), (7, 'a' * 64))

    def test_daily_missing_stale_truncated_or_future_source_is_not_zero(self):
        for change in ('missing', 'stale', 'future', 'truncated', 'count', 'private', 'invalid'):
            with self.subTest(change=change):
                self.daily(self.base)
                if change == 'missing':
                    (self.data / 'news-store/2025-12.json').unlink()
                elif change == 'truncated':
                    self.write('news-universe/2025-12', dict(items=[], truncated=True))
                elif change == 'count':
                    self.write('news-store/index', dict(generated='2026-01-03T09:00:00Z',
                                                       months=[dict(month='2025-12', count=7)]))
                elif change == 'private':
                    self.write('news-store/index', dict(generated='2026-01-03T09:00:00Z', private=True))
                elif change == 'invalid':
                    self.write('news-store/2025-12', dict(items=[False]))
                else:
                    stamp = '2025-12-29T15:00:00Z' if change == 'stale' else '2026-01-03T11:00:00Z'
                    self.write('news-store/index', dict(generated=stamp))
                day = self.rebuild_daily()[1]['days'][2]
                self.assertEqual(day['listed'], dict(status='unavailable'))
                self.assertEqual(day['unlisted'], dict(status='available', items=[]))

    def test_daily_issuer_conflicts_and_flags(self):
        self.directory['companies'].append(dict(id='C', kind='listed', listingIds=['C']))
        self.directory['coverage'].update(total=3, listed=2)
        for extra in [dict(ticker='C'), dict(companyId='C'), dict(listingId='C')]:
            with self.subTest(extra=extra):
                _, doc = self.daily(dict(self.base, **extra), extra=[self.base])
                self.assertEqual(doc['days'][2]['listed'], dict(status='unavailable'))
        _, doc = self.daily(self.base, extra=[dict(self.base, private=True)])
        self.assertNotIn(b'issuer_disclosure', json.dumps(doc).encode())

    def test_daily_post_capture_and_unmapped_signals_are_not_zero(self):
        for changes in [dict(published='2026-01-03T09:15:00Z'), dict(published='2026-01-03T11:00:00Z'),
                        dict(ticker='UNKNOWN', published='2026-01-03T08:00:00Z')]:
            self.daily()
            self.write('news-universe/2026-01', dict(items=[dict(self.base, **changes)]))
            self.assertEqual(self.rebuild_daily()[1]['days'][-1]['listed'], dict(status='unavailable'))

    def test_daily_rejects_bad_identifiers_and_duplicate_fields(self):
        self.daily(self.base)
        (self.data / 'news-store/2025-12.json').write_text(
            '{"items":[{"private":true,"private":false}]}', encoding='utf8')
        with self.assertRaisesRegex(ValueError, 'ambiguous issuer'):
            self.rebuild_daily()
        for bad in [' A', 'A\x00B', '<script>', 'B' * 257]:
            self.directory['companies'][0]['listingIds'] = ['A', bad]
            with self.assertRaisesRegex(ValueError, 'invalid issuer identifier'):
                self.daily(dict(self.base, ticker=bad))

    def test_daily_oversize_withholds_instead_of_partial_zero(self):
        from unittest.mock import patch
        with patch.object(self.module, 'ISSUER_DAILY_LIMIT', 2400):
            _, doc = self.daily(*(dict(self.base, url='https://example.org/' + str(i)) for i in range(30)))
            self.assertTrue(doc['truncated'])
            for day in doc['days']:
                for key in ('listed', 'unlisted'):
                    self.assertEqual(day[key], dict(status='unavailable'))
        with patch.object(self.module, 'ISSUER_DAILY_LIMIT', 10), self.assertRaises(ValueError):
            self.rebuild_daily()

    def result(self, *rows):
        self.write("news-store/2025-12", dict(items=list(rows)))
        return self.module.intelligence(self.data, self.directory, self.now)

    def test_share_class_and_month_rollover(self):
        other = dict(self.base, ticker="B", identityTier="named_reference", type="news",
                     published="2026-01-02T00:00:00+01:00", url=self.base["url"]+"#copy")
        self.write("news-universe/2026-01", dict(items=[other, dict(other, url="https://example.org/2")]))
        feed = self.result(self.base, dict(self.base, ticker="B"))
        self.assertEqual([(x["companyId"], x["kind"], x["published"]) for x in feed["items"]],
                         [("A", "named_mention", "2026-01-01T23:00:00Z"),
                          ("A", "issuer_disclosure", self.base["published"])])
        self.assertNotIn("Do not copy", json.dumps(feed))
        self.assertNotIn("example.org", json.dumps(feed))
        self.assertEqual(feed["inputs"]["unlisted-news-latest-n41.json"]["status"], "unavailable")

    def test_unlisted_and_deadlines(self):
        row = dict(company="x", tier="issuer announcement", dateType="announcement date",
                   date="2026-01-01", url="https://example.org/company")
        self.write("unlisted-news-reviewed-n41", dict(reviewed="2026-01-03",items=[row,dict(row, dateType="offer deadline",
                   url="https://example.org/deadline"),dict(row, company="X")]))
        self.write("unlisted-news-latest-n41", dict(items=[dict(row,tier="named reference",
                   dateType="reported publication time",url="https://news.google.com/rss/articles/xyz")]))
        feed = self.result(dict(self.base, ticker="unlisted:x"), dict(self.base, ticker="a"))
        self.assertEqual({x["kind"] for x in feed["items"]}, {"issuer_disclosure","named_mention"})
        self.assertEqual([x["companyId"] for x in feed["items"]], ["unlisted:x"]*2)

    def test_conflicting_flags_fail_closed(self):
        for flag in [dict(private=True),dict(reviewOnly=True),dict(identityTier="review_candidate"),
                     dict(reviewRequired=True),dict(reviewStatus="pending"),dict(publishable=False),
                     dict(visibility="internal"),dict(candidate=True),dict(privateLead=True),
                     dict(pending=True),dict(reviewed=False),dict(review="unreviewed"),dict(unverified=True)]:
            other = dict(self.base, ticker="B", **flag)
            with self.subTest(flag=flag):
                for pair in [(self.base, other), (other, self.base)]:
                    self.assertFalse(self.result(*pair)["items"])

    def test_restrictions_across_archives(self):
        self.write("news-universe/2026-01", dict(items=[dict(self.base, reviewOnly=True)]))
        self.assertFalse(self.result(self.base)["items"])
        self.write("unlisted-news-reviewed-n41", dict(reviewed=False,items=[]))
        self.assertEqual(self.result()["inputs"]["unlisted-news-reviewed-n41.json"]["status"],"unavailable")

    def test_future_review_date_is_relative_to_replay(self):
        self.write("unlisted-news-reviewed-n41", dict(reviewed="2026-01-04",items=[]))
        self.assertEqual(self.result()["inputs"]["unlisted-news-reviewed-n41.json"]["status"],"unavailable")

    def test_bad_directory_shapes(self):
        for ids in ["AB", ["B"], ["A", "unlisted:x"], [], ["A", None]]:
            self.directory["companies"][0]["listingIds"] = ids
            with self.assertRaises(ValueError):
                self.result(self.base)

    def test_byte_budget_reports_truncation(self):
        from unittest.mock import patch
        self.write("company-directory-v1", self.directory)
        self.write("onboarding-registry", dict(signed=True,generation=7,payloadHash="test",
                                                 companyCoverage=self.directory["coverage"]))
        real = self.result(*(dict(self.base,url="https://example.org/"+str(n)) for n in range(25)))
        with patch.object(self.module, "intelligence", return_value=real), patch.object(
                self.module, "INTELLIGENCE_LIMIT", 2000):
            self.module.publish_intelligence(self.data.parent)
        payload = (self.data/"company-intelligence-v1.json").read_bytes()
        feed = json.loads(payload)
        self.assertLessEqual(len(payload),2000)
        self.assertTrue(feed["truncated"])
        self.assertEqual(feed["eligible"],25)
        self.assertGreater(len(feed["items"]),0)

    def test_invalid_stale_and_future(self):
        for patch in [dict(published="2025-12-27"),dict(published="2026-01-03T11:00:00Z"),
                      dict(published="2026-01-03T09:00:00"),dict(published="2025-12-32"),
                      dict(duplicate=True),dict(routine=True),dict(type="news"),dict(url="http://example.org"),
                      dict(url="https://user@example.org"),dict(url="https://example.org:8080/a")]:
            with self.subTest(patch=patch):
                self.assertFalse(self.result(dict(self.base, **patch))["items"])

    def test_mixed_generations_and_ambiguous_mappings(self):
        self.write("company-directory-v1", self.directory)
        for replacement in [dict(generation=8),dict(payloadHash="other"),dict(signed=False)]:
            reg = dict(signed=True,generation=7,payloadHash="test",companyCoverage=self.directory["coverage"])
            self.write("onboarding-registry", {**reg, **replacement})
            with self.assertRaises(ValueError):
                self.module.publish_intelligence(self.data.parent)
            self.assertFalse((self.data / "company-intelligence-v1.json").exists())
        self.directory["companies"][0]["listingIds"].append("B")
        with self.assertRaises(ValueError):
            self.result(self.base)


if __name__ == "__main__":
    unittest.main()
