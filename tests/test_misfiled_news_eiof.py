"""News filed under another company's name: Eidesvik Offshore's ticker once carried the name Eiendomsspar."""
import json
import sys
import tempfile
import unittest
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'scripts'))
import resolve
from build_monthly_archive import build
from news_quality import annotate
from push_archive import load_items


def story(n, headline, **more):
    return dict(dict(id=f'EIOF.OL:{n}', ticker='EIOF.OL', name='Eiendomsspar', sector='Property', type='news', headline=headline,
                     english=None, publisher='x', url=f'https://example.com/{n}', published=f'2026-11-{20 + n}T07:00:00Z',
                     lang='no', regulatory=False, sourceIssuer=None, sourceFeed=None, match='name_mentioned'), **more)


FILING = dict(type='disclosure', match='issuer_code', sourceFeed='newsweb', sourceIssuer='EIOF', regulatory=True)
STORIES = [story(1, 'EIOF - Contract extension for Seven Viking', **FILING),
           story(2, 'Resultathopp for Eiendomsspar: Kan takke datterselskapene'),
           story(3, 'Victoria Eiendom : Higher consolidated profit', match='unverified'),
           story(4, 'EIOF - Ex-dividend today', **dict(FILING, sourceIssuer='EISP')),
           story(5, 'Eidesvik Offshore ASA wins contract', name='Eidesvik Offshore ASA', sector='Shipping & offshore')]


class MisfiledNews(unittest.TestCase):
    def check(self, rows):
        self.assertEqual({x['id'][-1]: (x['ticker'], x['name'], x['relevance']) for x in rows}, {
            '1': ('EIOF.OL', 'Eidesvik Offshore ASA', 'strong'),
            '2': (None, 'Eiendomsspar', 'review'),
            '3': (None, 'Victoria Eiendom', 'review'),
            '4': (None, '', 'review'),
            '5': ('EIOF.OL', 'Eidesvik Offshore ASA', 'mentioned')})
        self.assertEqual({x['sector'] for x in rows if x['ticker']}, {'Shipping & offshore'})

    def test_only_the_exchange_code_moves_a_story_to_the_listed_company(self):
        first = annotate(STORIES)
        self.check(first)
        self.check(annotate(first))
        self.assertEqual([(x['id'], x['url'], x['headline']) for x in first], [(x['id'], x['url'], x['headline']) for x in STORIES])

    def test_stored_month_is_repaired_and_nothing_is_lost(self):
        with tempfile.TemporaryDirectory() as tmp:
            data = Path(tmp) / 'data'
            (data / 'news-store').mkdir(parents=True)
            for name, doc in (('signals.json', {'companies': []}), ('news-archive.json', {'items': STORIES[1:2]}),
                              ('news-store/2026-11.json', {'month': '2026-11', 'items': STORIES})):
                (data / name).write_text(json.dumps(doc), encoding='utf-8')
            build(Path(tmp), datetime(2026, 12, 25, tzinfo=timezone.utc))
            self.check(json.loads((data / 'news-store/2026-11.json').read_text(encoding='utf-8'))['items'])
            sent = load_items(Path(tmp), backfill=True, now=datetime(2026, 12, 25, tzinfo=timezone.utc))
            self.assertEqual([x['id'][-1] for x in sent], ['1', '5'])

    def test_a_name_never_gets_another_companys_ticker(self):
        self.assertNotIn('eiendomsspar', resolve.OVERRIDES)
        self.assertTrue(resolve.names_differ('Eiendomsspar', 'EIDESVIK OFFSHORE ASA'))
        for name, listed in (('IWS', 'INTEGRATED WIND SOLUTIONS AS'), ('Wilh. Wilhelmsen', 'WILH WILHELMSEN HOLDING-A'),
                             ('Balder', 'FASTIGHETS AB BALDER-B SHRS'), ('CAF', None)):
            self.assertFalse(resolve.names_differ(name, listed), name)
        before = resolve.OVERRIDES, resolve.listed_as, resolve.measure, resolve.candidates
        try:
            resolve.OVERRIDES = {'eiendomsspar': 'EIOF.OL'}
            resolve.listed_as = lambda symbol: 'EIDESVIK OFFSHORE ASA'
            resolve.measure = lambda symbol: self.fail('the wrong listing was used')
            resolve.candidates = lambda name: []
            self.assertEqual(resolve.resolve('Eiendomsspar')['status'], 'not found')
        finally:
            resolve.OVERRIDES, resolve.listed_as, resolve.measure, resolve.candidates = before


if __name__ == '__main__':
    unittest.main()
