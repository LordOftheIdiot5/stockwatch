"""Offline tests: validated observations, safe errors, real source matching."""
import json,os,sys,tempfile,unittest,urllib.error
from pathlib import Path
from unittest import mock
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'scripts'))
import economic_feeds as m
class EconomicFeedsTests(unittest.TestCase):
    def test_fred_skips_missing_values(self):
        payload={'observations':[{'date':'2026-11-11','value':'4.1'},{'date':'2026-11-12','value':'.'},{'date':'2026-11-13','value':'4.2'}]}
        with mock.patch.object(m,'request',return_value=payload) as req:
            result=m.fred('DO-NOT-LOG','DGS10')
        self.assertEqual(result['value'],4.2)
        self.assertEqual(len(result['history']),2)
        self.assertNotIn('DO-NOT-LOG',json.dumps(result))
        self.assertIn('api_key=DO-NOT-LOG',req.call_args.args[0])
    def test_eia_facets_and_units(self):
        payload={'response':{'data':[{'series':'RWTC','period':'2026-11-13','value':'72.15'},
           {'series':'RBRTE','period':'2026-11-13','value':'75.42'}]}}
        with mock.patch.object(m,'request',return_value=payload) as req:
            result=m.eia('DO-NOT-LOG','RBRTE')
        self.assertEqual(result['value'],75.42)
        self.assertEqual(result['unit'],'USD/barrel')
        self.assertEqual(len(result['history']),1)
        self.assertIn('facets%5Bseries%5D%5B%5D=RBRTE',req.call_args.args[0])
    def test_eia_routes_per_series(self):
        payload={'response':{'data':[{'series':'RNGWHHD','period':'2026-12-08','value':'3.09'}]}}
        with mock.patch.object(m,'request',return_value=payload) as req:
            result=m.eia('DO-NOT-LOG','RNGWHHD')
        self.assertIn('/v2/natural-gas/pri/fut/data/',req.call_args.args[0])
        self.assertEqual((result['key'],result['unit'],result['value']),('eia:RNGWHHD','USD/MMBtu',3.09))
        payload={'response':{'data':[{'series':'EER_EPD2F_PF4_Y35NY_DPG','period':'2026-12-08','value':'3.309'},
            {'series':'EER_EPMRU_PF4_Y35NY_DPG','period':'2026-12-08','value':'2.289'}]}}
        for code,value in (('EER_EPD2F_PF4_Y35NY_DPG',3.309),('EER_EPMRU_PF4_Y35NY_DPG',2.289)):
            with mock.patch.object(m,'request',return_value=payload) as req:
                result=m.eia('DO-NOT-LOG',code)
            self.assertIn('/v2/petroleum/pri/spt/data/',req.call_args.args[0])
            self.assertEqual((result['unit'],result['value']),('USD/gallon',value))
        self.assertEqual(set(m.EIA),set(m.EIA_ROUTE))
        self.assertEqual(set(m.EIA),set(m.EIA_HISTORY))
    def test_eia_history_checks_series_unit(self):
        weeks=['2026 Oct-26 to Oct-30','2026 Nov- 2 to Nov- 6','2026 Nov- 9 to Nov-13','2026 Nov-16 to Nov-20','2026 Nov-23 to Nov-27']
        rows=''.join('<tr><td>'+w+'</td>'+'<td>3.10</td>'*5+'</tr>' for w in weeks)
        def page(unit):
            return '<h1>Henry Hub Natural Gas Spot Price ('+unit+')</h1><table>'+rows+'</table><p>Release Date: 12/2/2026</p>'
        from datetime import date
        got,_=m.parse_eia_history(page('Dollars per Million Btu'),'RNGWHHD',date(2026,12,3))
        self.assertEqual(got[-1],{'date':'2026-11-27','value':3.1})
        with self.assertRaises(ValueError):m.parse_eia_history(page('Dollars per Barrel'),'RNGWHHD',date(2026,12,3))
    def test_eia_has_long_timeout_and_bounded_retries(self):
        payload={'response':{'data':[{'series':'RBRTE','period':'2026-11-12','value':'80.50'}]}}
        with mock.patch.object(m,'request',return_value=payload) as req:
            result=m.eia('TEST-SECRET','RBRTE')
        self.assertEqual(result['value'],80.5)
        self.assertEqual(req.call_args.kwargs,{'timeout':60,'attempts':2})
        self.assertNotIn('TEST-SECRET',json.dumps(result))

    def test_temporary_timeout_is_retried_not_http_401(self):
        class Response:
            def __enter__(self):return self
            def __exit__(self,*args):return False
            def read(self,n):return b'{"response":{"data":[]}}'
        with mock.patch.object(m.urllib.request,'urlopen',side_effect=[TimeoutError('timeout'),Response()]) as op, \
             mock.patch.object(m.time,'sleep') as sleep:
            self.assertEqual(m.request('https://example.org',attempts=2,timeout=60),{'response':{'data':[]}})
            self.assertEqual(op.call_count,2)
            sleep.assert_called_once()
        denied=urllib.error.HTTPError('https://example.org',401,'Unauthorized',None,None)
        with mock.patch.object(m.urllib.request,'urlopen',side_effect=denied) as op:
            with self.assertRaises(urllib.error.HTTPError):
                m.request('https://example.org',attempts=2)
            self.assertEqual(op.call_count,1)

    def test_missing_keys_are_not_failures(self):
        with tempfile.TemporaryDirectory() as tmp, mock.patch.dict(os.environ,{},clear=True):
            result=m.build(Path(tmp))
            self.assertEqual(result['sources']['fred']['status'],'awaiting_key')
            self.assertEqual(result['sources']['eia']['status'],'awaiting_key')
    def test_failed_fetch_preserves_old_values_and_never_leaks_key(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp);(root/'data').mkdir()
            old={'series':[{'key':'fred:DGS10','value':4.1,'observedAt':'2026-11-10T00:00:00Z'}]}
            (root/'data/economic-feeds.json').write_text(json.dumps(old))
            error=urllib.error.HTTPError('https://api.example.com/?api_key=SENSITIVE',401,'unauthorized',None,None)
            with mock.patch.dict(os.environ,{'STOCKWATCH_FRED_API_KEY':'SENSITIVE'},clear=True),mock.patch.object(m,'fred',side_effect=error):
                result=m.build(root)
            self.assertEqual(result['sources']['fred']['status'],'error')
            self.assertEqual(result['sources']['fred']['errors'][0]['httpStatus'],401)
            self.assertEqual(result['series'][0]['observedAt'],'2026-11-10T00:00:00Z')
            self.assertNotIn('SENSITIVE',json.dumps(result))

    def test_eia_history_exact_series_and_weekday_alignment(self):
        def fixture(title='Europe Brent Spot Price FOB',last=''):
            weeks=['2026 Oct-26 to Oct-30','2026 Nov- 2 to Nov- 6','2026 Nov- 9 to Nov-13','2026 Nov-16 to Nov-20','2026 Nov-23 to Nov-27']
            rows=''.join('<tr><td>'+week+'</td>'+''.join('<td>'+value+'</td>' for value in ('90.10','91.20','92.30','93.40','94.50'))+'</tr>' for week in weeks)
            return '<html><h1>'+title+' (Dollars per Barrel)</h1><table>'+rows+'<tr><td>2026 Nov-30 to Dec- 4</td><td>99.13</td><td>98.28</td><td></td><td></td><td>'+last+'</td></tr></table><p>Release Date: 12/2/2026</p></html>'
        from datetime import date
        rows,release=m.parse_eia_history(fixture(),'RBRTE',date(2026,12,3))
        self.assertEqual(release,'2026-12-02')
        self.assertEqual(rows[-1],{'date':'2026-12-01','value':98.28})
        self.assertEqual(len(rows),27)
        with self.assertRaises(ValueError):m.parse_eia_history(fixture('Wrong series'),'RBRTE',date(2026,12,3))
        with self.assertRaises(ValueError):m.parse_eia_history(fixture(last='99.00'),'RBRTE',date(2026,12,3))
        with self.assertRaises(ValueError):m.parse_eia_history(fixture().replace('Nov-30 to Dec- 4','Nov-30 to Dec- 5'),'RBRTE',date(2026,12,3))
    def test_eia_freshness_prefers_newer_and_never_regresses(self):
        from datetime import datetime,timezone,timedelta
        today=datetime.now(timezone.utc).date()
        old={'period':(today-timedelta(days=9)).isoformat(),'value':80}
        new={'period':(today-timedelta(days=2)).isoformat(),'value':82,'sourceUrl':m.EIA_HISTORY['RBRTE'][0]}
        with mock.patch.object(m,'eia',return_value=old),mock.patch.object(m,'eia_history',return_value=new) as h:
            self.assertEqual(m.newest_eia('SECRET','RBRTE'),new)
            h.assert_called_once_with('RBRTE')
        with mock.patch.object(m,'eia',return_value=old),mock.patch.object(m,'eia_history',side_effect=TimeoutError):
            retained=m.newest_eia('SECRET','RBRTE',new)
            self.assertEqual(retained['period'],new['period'])
            self.assertEqual(retained['freshnessCheck']['status'],'retained_newer_observation')
        with mock.patch.object(m,'eia',return_value=new),mock.patch.object(m,'eia_history') as h:
            self.assertEqual(m.newest_eia('SECRET','RBRTE'),new);h.assert_not_called()

if __name__=='__main__':unittest.main()
