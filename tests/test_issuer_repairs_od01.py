"""Offline regression for the two reviewed exchange identities."""
import json
import sys
import unittest
from pathlib import Path
ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT/'scripts'))
from scan_listing_identity import build, names_agree
from news_quality import identity_evidence
from build_research_data import confidence, issuer_record
from last_known import company_row


class Repairs(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.watch = {r['ticker']: r for r in json.loads((ROOT/'watchlist.json').read_bytes())['tickers']}
        cls.scan = build(ROOT)

    def test_exchange_pairs(self):
        for ticker, name, mic, isin, sector in (
            ('EIOF.OL','Eidesvik Offshore ASA','XOSL','NO0010263023','Shipping & offshore'),
            ('ELLOS.ST','Ellos Holding AB','XSTO','SE0028799429','Retail')):
            w = self.watch[ticker]
            with self.subTest(ticker=ticker):
                self.assertEqual([w.get(k) for k in ('name','mic','isin','sector')], [name,mic,isin,sector])
                self.assertTrue(w['securityEvidence'].startswith('https://'))
                self.assertEqual([x for x in self.watch if self.watch[x].get('isin')==isin], [ticker])

    def test_scan_rejects_different_group_company(self):
        matches = {m['listingId']: m for m in self.scan['matched']}
        self.assertFalse('ELLOS.ST' in matches)
        self.assertEqual(matches['EIOF.OL']['directoryName'], 'EIDESVIK OFFSHORE ASA')

    def test_numbered_entities_are_distinct(self):
        for name in ('Ellos', 'Ellos Holding AB', 'Ellos 2 AB'):
            self.assertFalse(names_agree(name, 'ELLOS 3 AB'))
        self.assertTrue(names_agree('Ellos 3 AB', 'ELLOS 3 AB (publ)'))

    def test_retained_labels_cannot_transfer(self):
        for ticker, name, text in [('EIOF.OL','Eiendomsspar','Eiendomsspar reports results'),
                                   ('ELLOS.ST','Ellos','Entre ellos dos personas'),
                                   ('ELLOS.ST','Ellos Holding AB','Ellos 3 AB reports results')]:
            x = dict(ticker=ticker, name=name, headline=text, english=self.watch[ticker]['name'])
            self.assertEqual(identity_evidence(x)[0], 'review')
        old = dict(ticker='EIOF.OL',name='Eiendomsspar',match='issuer_code',type='disclosure',
                   sourceIssuer='EIOF',sourceFeed='newsweb')
        self.assertEqual(identity_evidence(old)[0], 'review')
        new = dict(old, name='Eidesvik Offshore ASA')
        self.assertEqual(identity_evidence(new)[0], 'strong')
        for change in [dict(sourceIssuer='EISP'), dict(sourceFeed=None)]:
            self.assertEqual(identity_evidence(dict(new, **change))[0], 'review')

    def test_identity_rebuild_cannot_reuse_old_bars_or_stale_identifiers(self):
        for ticker, old in [('EIOF.OL','Eiendomsspar'),('ELLOS.ST','Ellos')]:
            watch=self.watch[ticker]
            identity=issuer_record(watch)
            self.assertEqual((identity['isin'],identity['evidence']), (watch['isin'],watch['securityEvidence']))
            for change in (dict(name=old),dict(isin=None),dict(mic='OTHER'),dict(securityEvidence=None)):
                with self.assertRaises(ValueError):
                    issuer_record(dict(watch,**change))
            quote=dict(ticker=ticker,name=old,close=93,volume=10,currency='SEK',date='2026-12-15')
            row=company_row(watch,None,quote,'2026-12-16','2026-12-16T01:00:00Z','2026-12-15T23:00:00Z')
            self.assertFalse(row and row.get('close'))

    def test_qualified_titles_only(self):
        for ticker, name in [('ELLOS.ST','Ellos Holding AB'), ('EIOF.OL','Eidesvik Offshore ASA')]:
            row = dict(ticker=ticker,name=name,headline=name+' reports results',type='news')
            self.assertEqual(identity_evidence(row)[0], 'mentioned')
            self.assertEqual(confidence(ticker,name,row),'name_mentioned')


if __name__=='__main__':
    unittest.main()
