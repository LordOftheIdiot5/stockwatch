import json
import sys
import tempfile
import unittest
from datetime import date, timedelta
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
import intelligence_n46 as m


class PilotTests(unittest.TestCase):
    as_of = date(2026, 12, 1)

    def test_conflicting_duplicates_and_future(self):
        for rows in ([{"date":"2026-11-30","value":1},{"date":"2026-11-30","value":2}],
                     [{"date":"2026-12-02","value":1}],
                     [{"date":"2026-11-30","value":True}]):
            with self.assertRaises(ValueError):
                m.history(rows, self.as_of)

    def freight(self):
        start = date(2025, 11, 26)
        rows = [{"date":(start+timedelta(days=7*i)).isoformat(),"value":100+i/10}
                for i in range(53)]
        rows[-1]["value"] = 135
        return {"source":{"status":"ok"}, "series":[{"key":"sample",
            "frequency":"weekly","unit":"index, 2017 = 100",
            "sourceUrl":"https://example.com","period":rows[-1]["date"],
            "value":135,"history":rows}]}

    def test_freight_annual_and_strict_record(self):
        out = m.weekly_freight(self.freight(), self.as_of)
        self.assertEqual({f["kind"] for f in out}, {"52_week_change","sample_high"})
        annual = next(f for f in out if f["kind"]=="52_week_change")
        self.assertEqual(annual["baselineDate"],"2025-11-26")
        self.assertAlmostEqual(annual["changePct"],35)
        self.assertEqual(annual["publication"],"private_review_only")

    def test_freight_stale_and_wrong_unit(self):
        self.assertEqual(m.weekly_freight(self.freight(),date(2027,1,1)),[])
        d=self.freight()
        d["series"][0]["unit"]="USD"
        with self.assertRaises(ValueError):
            m.weekly_freight(d,self.as_of)

    def test_no_record_on_tie(self):
        d=self.freight()
        d["series"][0]["history"][-2]["value"]=135
        self.assertNotIn("sample_high", {x["kind"] for x in m.weekly_freight(d,self.as_of)})

    def test_spreads_matched_only(self):
        start=date(2026,11,18)
        rows=[{"date":(start+timedelta(days=i)).isoformat(),"scanDate":(start+timedelta(days=i)).isoformat(),"value":1.02}
              for i in range(10)]
        rows[-1]["value"]=.99
        d={"sessionPairs":{"A/B":rows},"pairs":{"legacy":[{"date":"2026-12-01","value":2}]}}
        out=m.share_spreads(d,self.as_of)
        self.assertEqual({x["kind"] for x in out},{"parity_cross","sample_low"})
        self.assertTrue(all(x["series"]=="A/B" for x in out))

    def test_nav_and_stress(self):
        inputs=dict(price=353.2,nav=523,price_date="2026-11-30",nav_date="2026-09-30",
                    currency="DKK",nav_currency="DKK",as_of=self.as_of,
                    price_source="synthetic price fixture",nav_source="synthetic NAV fixture")
        r=m.nav_scenario(**inputs)
        self.assertAlmostEqual(r["discountPct"],32.46654,places=4)
        self.assertAlmostEqual(r["scenarioChangePct"],48.07474,places=4)
        self.assertLess(m.nav_scenario(**inputs,nav_factor=.6,multiple=.8)["scenarioChangePct"],0)
        for override in ({"nav_currency":"USD"},{"nav":0},{"price_date":"2026-12-02"},
                         {"price_source":""},{"price_date":"2026-11-01"},{"nav_factor":float("nan")}):
            with self.assertRaises(ValueError):
                m.nav_scenario(**(inputs | override))

    def test_scan_missing_datasets_not_zero_signals(self):
        with tempfile.TemporaryDirectory() as tmp:
            p=Path(tmp)
            (p/"shipping-open.json").write_text(json.dumps(self.freight()),encoding="utf-8")
            report=m.scan(p,self.as_of)
        self.assertEqual(report["coverage"]["spread-observations.json"]["status"],"unavailable_or_invalid")
        self.assertEqual(report["coverage"]["shipping-open.json"]["status"],"evaluated")
        self.assertEqual(len(report["findings"]),2)


class BriefTests(unittest.TestCase):
    stamp = '2026-06-12T12:00:00Z'

    def write(self, rel, doc):
        path = self.data / rel
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(doc), encoding='utf8')

    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.data = Path(folder.name)
        self.header = dict(generation=7, payloadHash='b' * 64)
        self.write('onboarding-registry.json', dict(self.header, companyCoverage={'total': 2}))
        self.write('company-directory-v1.json', dict(self.header, coverage={'total': 2}, companies=[
            dict(id=k, listingIds=[k], kind='listed', members=['listing:XNAS:' + k])
            for k in ('X', 'Y')]))
        self.event = dict(ticker='X', identityTier='issuer_verified', type='disclosure',
                          published='2026-06-11', url='https://issuer.example/a', title='secret copy')
        for name in ('news-store', 'news-universe'):
            self.write(name + '/index.json', dict(generated=self.stamp))
            self.write(name + '/2026-06.json', dict(items=[self.event]))

    def brief(self):
        return m.ai5_briefs(self.data, self.stamp)['companies']['X']

    def test_exact_disclosures_deduplicated_no_text(self):
        first = self.brief()
        self.assertEqual(first, self.brief())
        self.assertEqual(len(first['disclosures']), 1)
        fact, = first['disclosures']
        self.assertEqual((fact['companyId'], fact['listingId'], fact['published'], fact['source']),
                         ('X', 'X', '2026-06-11', self.event['url']))
        self.assertNotIn('secret copy', json.dumps(first))
        self.assertIn('no_eligible_accounts', first['holds'])

    def test_conflicting_or_withheld_disclosures(self):
        for patch in (dict(ticker='Y'), dict(private=True), dict(companyId='Y')):
            with self.subTest(patch=patch):
                self.write('news-store/2026-06.json', dict(items=[dict(self.event, **patch)]))
                self.assertEqual(self.brief()['disclosures'], [])

    def test_future_mentions_and_missing_sources(self):
        self.write('news-store/2026-06.json', dict(items=[]))
        for patch in (dict(published='2026-06-13'), dict(identityTier='named_reference'),
                      dict(url='http://issuer.example/a'), dict(withdrawn=True)):
            self.write('news-universe/2026-06.json', dict(items=[dict(self.event, **patch)]))
            self.assertEqual(self.brief()['disclosures'], [])
        (self.data / 'news-universe/index.json').unlink()
        self.assertIn('incomplete_disclosure_window', self.brief()['holds'])

    def test_restricted_or_misaligned_disclosure_file(self):
        for patch in (dict(revoked=True), dict(generation=2, payloadHash='a' * 64)):
            for folder in ('news-store', 'news-universe'):
                self.write(folder + '/2026-06.json', dict(items=[self.event], **patch))
            self.assertIn('invalid_disclosure_snapshot', self.brief()['holds'])

    def test_directory_drift(self):
        self.write('onboarding-registry.json', dict(self.header, generation=8, companyCoverage={'total': 2}))
        with self.assertRaises(ValueError):
            self.brief()

    def sec(self):
        cik, acc = '0000000021', '0000000021-26-000001'
        url = f"https://www.sec.gov/Archives/edgar/data/21/{acc.replace('-', '')}/{acc}-index.htm"
        ref = dict(accession=acc, published='2026-03-24', url=url)
        meta = dict(path=f'data/sec-companyfacts/{cik}.json', status='ok', lastSuccess=self.stamp,
                    records=2, listingIds=['XNAS:X'])
        self.write('sec-companyfacts/index.json', dict(issuers={cik: meta}))
        common = dict(form='10-K', unit='USD', end='2025-12-31', filed=ref['published'],
                      accession=acc, sourceUrl=url)
        records = {'a': dict(common, tag='Assets', value=37),
                   'b': dict(common, start='2025-01-01', tag='NetIncomeLoss', value=0)}
        self.write(f'sec-companyfacts/{cik}.json', dict(records=records, taxonomy='us-gaap',
                                                        lastSuccess=self.stamp, cik=cik))
        row = dict(listingIds=['X'], issuerCik=cik, periodStart='2025-01-01',
                   periodEnd='2025-12-31', currency='USD', filings=[ref],
                   metrics=dict(assets='37', parentNetIncome='0'),
                   identityMatch='sec_issuer_listing', consolidationVerified=True)
        return dict(dataset='sec-annual-fundamentals', generated=self.stamp, companies=[row])

    def test_sec_rechecked_and_cited(self):
        doc = self.sec()
        self.write('fundamentals-sec-v1.json', doc)
        account = self.brief()['accounts']
        self.assertEqual((account['assets'], account['currency']), ('37', 'USD'))
        self.assertEqual(account['citations'][0]['source'], doc['companies'][0]['filings'][0]['url'])

    def test_sec_record_conflict_and_restriction(self):
        for patch in (dict(value=28), dict(private=True), dict(filed='2026-08-07')):
            doc = self.sec()
            self.write('fundamentals-sec-v1.json', doc)
            path = 'sec-companyfacts/0000000021.json'
            source = json.loads((self.data / path).read_bytes())
            source['records']['a'].update(patch)
            self.write(path, source)
            self.assertIn('invalid_annual_evidence', self.brief()['holds'])

    def test_mismatched_restricted_and_ambiguous_accounts(self):
        for patch in (dict(listingIds=['X', 'Y']), dict(companyId='Y'), dict(restricted=True),
                      dict(issuerCik='0000000022'), dict(generation=8), dict(metrics={}),
                      dict(currency='EUR'), dict(periodEnd='2026-08-28')):
            with self.subTest(patch=patch):
                doc = self.sec()
                doc['companies'][0].update(patch)
                self.write('fundamentals-sec-v1.json', doc)
                self.assertIsNone(self.brief()['accounts'])
        doc = self.sec()
        doc['companies'] *= 2
        self.write('fundamentals-sec-v1.json', doc)
        self.assertIn('conflicting_accounts', self.brief()['holds'])

    def test_unreviewed_esef_never_promotes_figures(self):
        lei = '12345678901234567890'
        ref = dict(url=f'https://filings.xbrl.org/filing/{lei}-2025-12-31-ESEF-NO-0',
                   published='2026-03-01', available='2026-03-03')
        row = dict(listingIds=['X'], issuerLei=lei, periodStart='2025-01-01', periodEnd='2025-12-31',
                   consolidationVerified=False, identityMatch='exact_isin_mic_figi_to_lei_unreviewed',
                   filings=[ref], metrics={'assets': '9999999999'})
        doc = dict(dataset='esef-annual-fundamentals', generated=self.stamp, companies=[row])
        self.write('fundamentals-esef-v1.json', doc)
        result = self.brief()
        self.assertIsNone(result['accounts'])
        self.assertNotIn('9999999999', json.dumps(result))
        self.assertEqual(result['unverifiedFiling']['citations'][0]['source'], ref['url'])
        for patch in (dict(published=None), dict(available='2026-08-01'), dict(private=True),
                      dict(url=ref['url'] + '.example')):
            row['filings'] = [dict(ref, **patch)]
            self.write('fundamentals-esef-v1.json', doc)
            self.assertNotIn('unverifiedFiling', self.brief())


if __name__=="__main__":
    unittest.main()
