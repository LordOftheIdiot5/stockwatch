import json,sys,tempfile,unittest
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"scripts"))
import research_coverage as r
import history_coverage as h
class ResearchCoverageTests(unittest.TestCase):
    def test_mapping_and_outage_history(self):
        with tempfile.TemporaryDirectory() as t:
            root=Path(t);(root/"data").mkdir()
            target={"id":"XOSL:ABC","name":"Example","symbol":"ABC","mic":"XOSL","market":"Norway","isin":None}
            (root/"data/research-targets.json").write_text(json.dumps({"targets":[target]}))
            row={"figi":"BBG000BLNNH6","ticker":"ABC","marketSector":"Equity"}
            def good(j,k):return [{"data":[row]}]
            a=r.build(root,good,"fake")["records"][0]
            self.assertEqual(a["mappingStatus"],"candidate")
            self.assertFalse(a["currentCandidate"]["verified"])
            self.assertEqual(len(a["mappingHistory"]),1)
            self.assertEqual(len(r.build(root,good,"fake")["records"][0]["mappingHistory"]),1)
            def fail(j,k):raise TimeoutError()
            b=r.build(root,fail,"fake")["records"][0]
            self.assertIsNone(b["currentCandidate"])
            self.assertEqual(b["lastCandidate"],a["currentCandidate"])
            self.assertEqual(b["mappingHistory"],a["mappingHistory"])
            self.assertEqual(b["quoteStatus"],"not_connected")
    def test_ambiguity(self):
        t={"symbol":"ABC","mic":"XOSL"}
        a={"figi":"BBG000BLNNH6","ticker":"ABC","marketSector":"Equity"}
        b=dict(a,figi="BBG000BLNNH7")
        self.assertEqual(r.candidate(t,{"data":[a,b]}),("ambiguous",None))
    def test_audit_excludes_unlicensed_historical_price(self):
        with tempfile.TemporaryDirectory() as t:
            root=Path(t);d=root/"data";(d/"history").mkdir(parents=True)
            (root/'watchlist.json').write_text(json.dumps(dict(tickers=[dict(ticker='ABC')])))
            payload={"ticker":"ABC","bars":[{"date":"2025-01-01","close":1}],"source":"Test"}
            (d/"history/ABC.json").write_text(json.dumps(payload))
            self.assertEqual(h.build(root)["licensedEquityHistory"]["observations"],0)
            payload.update(redistributionPermitted=True,licenseReference="https://example.org/licence",sourceUrl="https://example.org",currency="NOK",adjusted=False)
            (d/"history/ABC.json").write_text(json.dumps(payload))
            self.assertEqual(h.build(root)["licensedEquityHistory"]["observations"],1)
    def test_calendar_observations_and_unclassified_basis_are_distinct(self):
        with tempfile.TemporaryDirectory() as t:
            root=Path(t);d=root/'data';(d/'history').mkdir(parents=True)
            codes=('A','B','C','D','E')
            (root/'watchlist.json').write_text(json.dumps(dict(tickers=[dict(ticker=k) for k in codes])))
            self.assertEqual(h.build(root)['licensedEquityHistory']['status'],'missing')
            base=dict(source='Sample',currency='USD',redistributionPermitted=True,sourceUrl='https://example.org',
                      licenseReference='https://example.org/terms',bars=[dict(date='2024-02-29',close=4,volume=0)])
            for ticker,basis in zip(codes,('raw','split_only','dividend_inclusive',None)):
                row=dict(base,ticker=ticker,adjusted=basis!='raw')
                if basis:row['adjustmentBasis']=basis
                (d/'history'/f'{ticker}.json').write_text(json.dumps(row))
            report=h.build(root)['licensedEquityHistory']
            self.assertEqual(report['byAdjustmentBasis'],dict(raw=1,split_only=1,dividend_inclusive=1,unknown=1))
            self.assertEqual((report['observations'],report['unmatched']),(4,1))
            self.assertIn('not certified exchange sessions',report['notice'])
            for changes in (dict(adjusted=1),dict(licenseReference='https://me@example.org'),
                            dict(ticker='Z'),dict(bars=[base['bars'][0],dict(date='2024-02-29',close=5)]),
                            dict(bars=[dict(date='2024-03-01',close=True)]),dict(private=True)):
                row=dict(base,ticker='A',adjusted=False)
                row.update(changes)
                (d/'history/A.json').write_text(json.dumps(row))
                audit=h.build(root)['licensedEquityHistory']
                self.assertEqual((audit['series'],audit['validationIssues']),(3,1))
                self.assertEqual(audit['status'],'partial')

    def test_reference_importer_output_and_display_only_separation(self):
        import import_reference_prices as ref
        for raw in (False, True):
            with self.subTest(raw=raw), tempfile.TemporaryDirectory() as t:
                root=Path(t);d=root/'data';d.mkdir()
                ref.write(d/'research-targets.json',dict(targets=[dict(id='XOSL:EQNR',mic='XOSL')]))
                ref.write(d/'research-expansion.json',dict(records=[]))
                listing='ref:XOSL:EQNR';grant=root/'permission.json';csv=root/'prices.csv'
                ref.write(grant,dict(provider='Fixture',sourceUrl='https://example.org',licenseReference='https://example.org/license',
                          publicRawRedistribution=raw,publicDisplay=True,historicalStorage=True,derivedAnalytics=True,
                          identityReviewed=True,priceType='end_of_day',
                          listings={listing:dict(mic='XOSL',providerSymbol='TEST',currency='NOK',adjusted=True)}))
                csv.write_text('listing_id,date,close,volume\n'+listing+',2025-01-02,100,\n')
                saved=ref.import_batch(root,csv,grant)['records'][0]
                self.assertIsNone(saved['changePct'])
                audit=h.build(root)['licensedReferenceHistory']
                self.assertEqual((audit['series'],audit['displayOnlySeries'],audit['validationIssues']),(int(raw),int(not raw),0))
                self.assertEqual(audit['status'],'available' if raw else 'display_only')
                csv.write_text('listing_id,date,close,volume\n'+listing+',2025-01-03,101,0\n')
                saved=ref.import_batch(root,csv,grant)['records'][0]
                path=root/saved['historyPath'];before=path.read_bytes();doc=json.loads(before)
                audit=h.build(root)['licensedReferenceHistory']
                self.assertEqual(audit['observations'],2 if raw else 0)
                self.assertEqual(audit['byAdjustmentBasis']['unknown'],int(raw))
                self.assertEqual(path.read_bytes(),before)
                for bad in (dict(publicDisplayPermitted=False),dict(currency='SEK'),dict(providerSymbol='wrong'),
                            dict(adjustmentBasis='split_only'),dict(mic='XNYS'),dict(listingId='ref:XOSL:OTHER'),
                            dict(rawRedistributionPermitted=not raw),dict(bars=doc['bars']+[doc['bars'][0]])):
                    ref.write(path,dict(doc,**bad))
                    actual=h.build(root)['licensedReferenceHistory']
                    self.assertEqual((actual['series'],actual['displayOnlySeries']),(0,0))
                    self.assertGreater(actual['validationIssues'],0)
                path.write_bytes(before)
                ref.write(root/ref.OUT,dict(records=[dict(saved,historyPath='../unauthorized.json')]))
                self.assertEqual(h.build(root)['licensedReferenceHistory']['status'],'withheld')
                self.assertEqual(path.read_bytes(),before)

if __name__=="__main__":unittest.main()
