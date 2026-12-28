"""Reproduce the sector browser suite's runpy builder outside scripts/."""
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest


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
