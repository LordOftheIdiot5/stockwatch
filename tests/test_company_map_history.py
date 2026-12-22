import json
from pathlib import Path
import sys
import tempfile
import unittest

sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"scripts"))
from company_history import archive


class MapHistory(unittest.TestCase):
    def test_private_backlog_scales_and_checks_snapshot(self):
        from company_history import research_backlog
        companies=[dict(id=str(n),kind='listed',listingIds=[str(n)]) for n in range(600)]
        companies.append(dict(id='unlisted:new',kind='unlisted',listingIds=[]))
        directory=dict(companies=companies,generation=2,payloadHash='active')
        history=dict(generation=2,payloadHash='active',
                     coverage={c['id']:dict(needs=['issuerUpdate'],review='missing') for c in companies},
                     research={c['id']:{} for c in companies})
        history['coverage']['99']['needs'].append('filingReview')
        queue=research_backlog(directory,history)
        self.assertEqual(len(queue),601)
        self.assertEqual(queue[0]['route'],'review_filing')
        self.assertIn('issuer_announcements',{q['route'] for q in queue})
        with self.assertRaises(ValueError):
            research_backlog(directory,dict(history,generation=1))
        history['coverage'].pop('0')
        with self.assertRaises(ValueError):
            research_backlog(directory,history)

    def test_arrival_shared_reference_pause_and_replay(self):
        a = dict(id='A', listingIds=['A','B'])
        b = dict(id='unlisted:fixture', listingIds=[])
        url = 'https://example.test/announcement'
        item = dict(ticker='B', category='Contracts', published='2026-01-03T11:00:00Z',
                    identityTier='issuer_verified', url=url)
        with tempfile.TemporaryDirectory() as work:
            data = Path(work)
            (data/'news-universe').mkdir()
            def put(path, rows):
                (data/path).write_text(json.dumps({'items':rows}))
            put('news-universe/2026-01.json',[item,dict(item,ticker='A'),dict(item,ticker='removed'),
                dict(item,url=url+'1',identityTier='review_candidate'),dict(item,url=url+'2',routine=True),
                dict(item,url=url+'3',published='2099-01-01'),dict(item,url='javascript:void(0)')])
            put('unlisted-news-latest-n41.json',[])
            put('unlisted-news-reviewed-n41.json',[dict(company='fixture',url=url,date='2026-01-03',category='Partnerships')])
            def run(companies):
                return archive(data,dict(companies=companies,generation=2,payloadHash='test'))['research']
            self.assertEqual(run([a])['A']['shared'],[])
            output=archive(data,dict(companies=[a,b],generation=2,payloadHash='test'))
            self.assertEqual(output['coverage']['A']['lastPublication'],'2026-01-03')
            self.assertNotIn('visits', json.dumps(output))
            result=run([a,b])
            self.assertEqual(result,run([a,b]))
            self.assertEqual(set(result),{'A',b['id']})
            self.assertEqual(result['A']['topics'],{'Contracts':1})
            self.assertEqual(result['A']['shared'][0]['id'],b['id'])
            self.assertEqual(result[b['id']]['shared'][0]['id'],'A')
            self.assertEqual(result[b['id']]['topics'],{'Partnerships':1})
            self.assertEqual(run([b])[b['id']]['shared'],[])
            self.assertEqual(run([a,dict(id='new',listingIds=['new'])])['new'],{'topics':{},'shared':[]})
