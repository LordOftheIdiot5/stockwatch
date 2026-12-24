"""Offline publication checks. No keys, service calls or production writes."""
import json
import os
import sys
import tempfile
import unittest
from datetime import datetime, timezone, timedelta
from pathlib import Path
from unittest.mock import patch
from urllib.error import HTTPError

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
import economic_feeds as m
import dataset_store

NOW = datetime(2026, 12, 16, 20, 42, tzinfo=timezone.utc)

class Clock(datetime):
    @classmethod
    def now(cls, tz=None):
        return NOW

def sample(code, days, history=False):
    day = (NOW.date() - timedelta(days=days)).isoformat()
    url = m.EIA_HISTORY[code][0] if history else 'https://www.eia.gov/opendata/'
    record = m.observation('eia', code, *m.EIA[code], [{'date': day, 'value': 0.0}],
                           'Global', url, 'test only')
    if history:
        record.update(sourceReleaseDate=NOW.date().isoformat(), acquisition='official_daily_history')
    return record

class FreshnessTests(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name)
        self.enterContext(patch.object(m, 'datetime', Clock))
        self.enterContext(patch.dict(os.environ, {'STOCKWATCH_EIA_API_KEY': 'never-print'}, clear=True))
        self.enterContext(patch.object(m.urllib.request, 'urlopen', side_effect=AssertionError('network')))

    def test_equal_vintages_then_new_release_and_repeat(self):
        with patch.object(m, 'eia', side_effect=lambda _, k: sample(k, 10)), \
             patch.object(m, 'eia_history', side_effect=lambda k: sample(k, 10, True)) as mirror:
            first = m.build(self.root)
            self.assertEqual(mirror.call_count, 5)
            self.assertEqual(first['sources']['eia']['status'], 'stale')
            self.assertEqual(first['sources']['eia']['records'], 5)
            for s in first['series']:
                self.assertEqual(s['freshnessCheck']['status'], 'history_not_newer')
                self.assertEqual(s['freshnessCheck']['historyPeriod'], '2026-12-06')
            mirror.side_effect = lambda k: sample(k, 1, True)
            second = m.build(self.root)
            self.assertEqual(second['sources']['eia']['status'], 'ok')
            self.assertTrue(all(s['period']=='2026-12-15' and s['value']==0 for s in second['series']))
            self.assertEqual(second, m.build(self.root))
            self.assertEqual(json.loads((self.root/'data/economic-feeds.json').read_text()),second)
            self.assertNotIn('never-print', json.dumps(second))

    def test_normal_weekly_wait_is_not_stale_but_history_is_checked(self):
        for age,checks,status in [(6,0,'ok'),(7,5,'ok'),(8,5,'ok'),(9,5,'ok'),(10,5,'stale')]:
            with self.subTest(age=age), \
                 patch.object(m, 'eia', side_effect=lambda _, k: sample(k, age)), \
                 patch.object(m, 'eia_history', side_effect=lambda k: sample(k, age, True)) as history:
                (self.root/'data/economic-feeds.json').unlink(missing_ok=True)
                out = m.build(self.root)
                self.assertEqual(history.call_count, checks)
                self.assertEqual(out['sources']['eia']['status'], status)
                self.assertEqual(len(out['sources']['eia']['staleSeries']), 5 if status=='stale' else 0)

    def test_mixed_results_do_not_label_other_series_stale(self):
        with patch.object(m, 'eia', side_effect=lambda _, k: sample(k, 10 if k=='RWTC' else 1)), \
             patch.object(m, 'eia_history', side_effect=TimeoutError('never-print')) as h:
            out = m.build(self.root)
            h.assert_called_once_with('RWTC')
            self.assertEqual(out['sources']['eia']['staleSeries'], ['RWTC'])
            self.assertEqual(out['series'][-1]['freshnessCheck']['status'], 'history_unavailable')
            index = dataset_store.index(self.root)
            self.assertEqual([s['id'] for s in index['datasets'] if s['status']=='stale'], ['eia:RWTC'])
            self.assertEqual(sum(s['status']=='ok' for s in index['datasets']), 4)
            self.assertNotIn('never-print', json.dumps(out))

    def test_timeout_recovers_from_official_history_without_bypassing_denial(self):
        with patch.object(m,'eia',side_effect=TimeoutError('never-print')), \
             patch.object(m,'eia_history',side_effect=lambda k:sample(k, 1, True)) as h:
            out = m.build(self.root)
            self.assertEqual(h.call_count,5)
            self.assertTrue(all(s['acquisition']=='official_daily_history' for s in out['series']))
            self.assertNotIn('never-print',json.dumps(out))
            h.reset_mock()
            with patch.object(m,'eia',side_effect=HTTPError('never-print',403,'denied',{},None)):
                failed = m.build(self.root)
                h.assert_not_called()
                self.assertEqual(failed['sources']['eia']['status'],'error')
                self.assertEqual([s['history'] for s in failed['series']],[s['history'] for s in out['series']])
                self.assertNotIn('never-print',json.dumps(failed))
                self.assertTrue(all(s['status']!='ok' for s in dataset_store.index(self.root)['datasets']))

    def test_api_future_invalid_day_and_conflicts_are_rejected(self):
        for days in [['2026-12-17'],['2026-11-31'],['2026-12-01','2026-12-01']]:
            with self.subTest(days=days):
                payload={'response':{'data':[dict(series='RWTC',period=d,value=i) for i,d in enumerate(days)]}}
                with patch.object(m,'request',return_value=payload), self.assertRaises(ValueError):
                    m.eia('never-print','RWTC')

    def test_regression_preserves_previous_timestamp_and_history(self):
        prior=sample('RWTC',1,True)
        prior['observedAt']='2026-12-16T18:00:00Z'
        with patch.object(m,'eia',return_value=sample('RWTC',8)), \
             patch.object(m,'eia_history',return_value=sample('RWTC',3,True)):
            item=m.newest_eia('never-print','RWTC',prior)
            self.assertEqual(item['history'],prior['history'])
            self.assertEqual(item['observedAt'],prior['observedAt'])
            self.assertEqual(item['freshnessCheck']['status'],'retained_newer_observation')

    def test_partial_failure_is_distinct_from_stale_and_rate_limit_is_respected(self):
        def response(_,code):
            if code=='RNGWHHD':
                raise HTTPError('never-print',429,'slow down',{},None)
            return sample(code,10 if code=='RWTC' else 1)
        with patch.object(m,'eia',side_effect=lambda _, k: sample(k,1)):
            m.build(self.root)
        with patch.object(m,'eia',side_effect=response), \
             patch.object(m,'eia_history',return_value=sample('RWTC',10,True)) as history:
            # First drop the recent WTI fixture, leaving the other four intact.
            path=self.root/'data/economic-feeds.json'
            old=json.loads(path.read_text())
            old['series']=[s for s in old['series'] if s['key']!='eia:RWTC']
            path.write_text(json.dumps(old))
            out=m.build(self.root)
            history.assert_called_once_with('RWTC')
            self.assertEqual(out['sources']['eia']['status'],'partial_error')
            self.assertNotIn('never-print',json.dumps(out))
            labels={r['id']:r['status'] for r in dataset_store.index(self.root)['datasets']}
            self.assertEqual(labels['eia:RNGWHHD'],'error')
            self.assertEqual(labels['eia:RWTC'],'stale')
            self.assertEqual(labels['eia:RBRTE'],'ok')
