"""A listing that changes name or ticker keeps its own records and no one else's."""
import json
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'scripts'))
import open_data
from news_quality import RENAMED, annotate


def story(ticker, name, **more):
    return dict(dict(id=ticker + ':1', ticker=ticker, name=name, sector='Shipping & offshore', type='disclosure',
                     match='issuer_code', sourceFeed='newsweb', sourceIssuer='CADLR', headline='CADLR: Contract signed',
                     url='https://example.com/1', published='2026-11-20T07:00:00Z'), **more)


class RenamedListings(unittest.TestCase):
    def test_cadeler_stories_count_under_todays_ticker(self):
        old, other = annotate([story('CADLR.OL', 'Cadeler'), story('CADLR.OL', 'Another Company')])
        self.assertEqual((old['ticker'], old['id'], old['sourceIssuer'], old['relevance']),
                         ('CDLR.OL', 'CADLR.OL:1', 'CADLR', 'strong'))
        self.assertEqual(other['ticker'], 'CADLR.OL')
        self.assertEqual(annotate([old])[0], old)

    def test_todays_ticker_is_followed_and_the_old_one_is_not(self):
        listed = {x['ticker']: x['name'] for x in json.loads((ROOT / 'watchlist.json').read_text(encoding='utf-8'))['tickers']}
        for (old, name), today in RENAMED.items():
            self.assertEqual(listed.get(today), name)
            self.assertNotIn(old, listed)

    def test_register_suggestions_found_under_a_former_name_are_dropped(self):
        def candidate(ticker, name, provider):
            return dict(ticker=ticker, searchedName=name, provider=provider, legalName=name.upper(), verified=False)
        previous = dict(series=[1], identityCandidates=[candidate('EIOF.OL', 'Eiendomsspar', 'brreg'),
                                                        candidate('EIOF.OL', 'Eiendomsspar', 'gleif'),
                                                        candidate('ANDF.OL', 'Andfjord Salmon', 'brreg'),
                                                        candidate('GONE.OL', 'Gone', 'brreg')],
                        identityLookups=[dict(ticker=t, provider=p) for t, p in (('EIOF.OL', 'brreg'), ('EIOF.OL', 'gleif'),
                                                                                 ('ANDF.OL', 'brreg'), ('ANDF.OL', 'gleif'))])
        watchlist = dict(tickers=[dict(ticker='EIOF.OL', name='Eidesvik Offshore ASA'), dict(ticker='ANDF.OL', name='Andfjord Salmon')])
        now = open_data.for_current_names(previous, watchlist)
        self.assertEqual([x['ticker'] for x in now['identityCandidates']], ['ANDF.OL', 'GONE.OL'])
        self.assertEqual([x['ticker'] for x in now['identityLookups']], ['ANDF.OL', 'ANDF.OL'])
        self.assertEqual(now['series'], [1])
        self.assertEqual(open_data.for_current_names(now, watchlist), now)
        self.assertEqual(open_data.for_current_names(previous, {}), previous)


if __name__ == '__main__':
    unittest.main()
