from __future__ import annotations
import csv,json,sys,tempfile,unittest
from pathlib import Path
from datetime import datetime,timezone
ROOT=Path(__file__).resolve().parents[1];sys.path.insert(0,str(ROOT/'scripts'))
from build_monthly_archive import build as build_monthly
from import_licensed_history import import_csv

class MarketHistoryTests(unittest.TestCase):
 def setUp(self):
  self.temp=tempfile.TemporaryDirectory();self.addCleanup(self.temp.cleanup);self.root=Path(self.temp.name)
  (self.root/'data').mkdir();(self.root/'watchlist.json').write_text(json.dumps({'tickers':[{'ticker':'TEST.OL'}]}))
  (self.root/'data/freight-routes.json').write_text(json.dumps({'routes':[{'code':'C3','unit':'USD/t'}]}))
  self.rows=self.root/'bars.csv';self.manifest=self.root/'manifest.json'
 def write_rows(self,headers,rows):
  with self.rows.open('w',newline='') as f:
   w=csv.DictWriter(f,headers);w.writeheader();w.writerows(rows)
 def manifest_data(self,typ,**kw):
  v={'assetType':typ,'redistributionPermitted':True,'provider':'Licensed Sample Provider','licenseReference':'https://licenses.example.com/stockwatch','sourceUrl':'https://source.example.com/series',**kw};self.manifest.write_text(json.dumps(v))
 def test_refuses_unauthorized_history(self):
  self.write_rows(['date','close','volume'],[{'date':'2026-11-01','close':'10','volume':'100'},{'date':'2026-11-02','close':'12','volume':'100'},{'date':'2026-11-03','close':'11','volume':'100'}]);self.manifest_data('equity',ticker='TEST.OL',currency='NOK',adjusted=False,redistributionPermitted=False)
  with self.assertRaisesRegex(ValueError,'redistribution'):import_csv(self.root,self.rows,self.manifest)
  self.assertFalse((self.root/'data/history').exists())
 def test_import_equity_history_with_license(self):
  self.write_rows(['date','close','volume'],[{'date':'2026-11-03','close':'11','volume':'100'},{'date':'2026-11-01','close':'10','volume':'100'},{'date':'2026-11-02','close':'12','volume':'100'}]);self.manifest_data('equity',ticker='TEST.OL',currency='NOK',adjusted=False)
  out=import_csv(self.root,self.rows,self.manifest);data=json.loads(out.read_text());self.assertEqual(len(data['bars']),3);self.assertTrue(data['redistributionPermitted']);self.assertEqual(data['bars'][0]['date'],'2026-11-01')
 def test_history_refresh_keeps_prior_dates_and_rejects_conflicts(self):
  def dates(start,vals):return [{'date':f'2026-11-{start+i:02d}','close':str(v),'volume':'100'} for i,v in enumerate(vals)]
  self.manifest_data('equity',ticker='TEST.OL',currency='NOK',adjusted=False)
  self.write_rows(['date','close','volume'],dates(1,[10,11,12]))
  out=import_csv(self.root,self.rows,self.manifest)
  self.write_rows(['date','close','volume'],dates(3,[12,13,14]))
  import_csv(self.root,self.rows,self.manifest)
  self.assertEqual(len(json.loads(out.read_text())['bars']),5)
  before=out.read_text()
  self.write_rows(['date','close','volume'],dates(3,[99,13,14]))
  with self.assertRaisesRegex(ValueError,'Conflicting historical observation'):import_csv(self.root,self.rows,self.manifest)
  self.assertEqual(out.read_text(),before)
 def test_reject_wrong_freight_unit(self):
  self.write_rows(['date','value'],[{'date':'2026-11-01','value':'100'},{'date':'2026-11-02','value':'110'},{'date':'2026-11-03','value':'105'}]);self.manifest_data('freight',routeCode='C3',unit='USD/day')
  with self.assertRaisesRegex(ValueError,'unit'):import_csv(self.root,self.rows,self.manifest)

 def equity(self, **kw):
  self.manifest_data('equity',**dict(dict(ticker='TEST.OL',mic='XOSL',currency='NOK',adjusted=False),**kw))

 def bar_rows(self):
  return [{'date':f'2026-11-0{i}','close':str(10+i),'volume':'100'} for i in (4,2,3)]

 def test_explicit_adjustment_basis_and_legacy_unknown(self):
  self.write_rows(['date','close','volume'],self.bar_rows())
  for adjusted,basis in ((False,'raw'),(True,'split_only'),(True,'dividend_inclusive'),(True,'unknown')):
   with self.subTest(basis=basis):
    self.equity(adjusted=adjusted,**({} if basis=='unknown' else {'adjustmentBasis':basis}))
    out=import_csv(self.root,self.rows,self.manifest)
    prior=out.read_bytes()
    self.assertEqual(json.loads(prior)['adjustmentBasis'],basis)
    if basis=='unknown':
     with self.assertRaises(ValueError):import_csv(self.root,self.rows,self.manifest)
    self.equity(adjusted=True,adjustmentBasis='dividend_inclusive' if basis=='split_only' else 'split_only')
    with self.assertRaises(ValueError):import_csv(self.root,self.rows,self.manifest)
    self.assertEqual(out.read_bytes(),prior)
    out.unlink()

 def test_rights_security_and_basis_drift_leave_artifact_intact(self):
  self.equity()
  self.write_rows(['date','close','volume'],self.bar_rows())
  out=import_csv(self.root,self.rows,self.manifest)
  before=out.read_bytes()
  for changes in (dict(mic='XSTO'),dict(isin='NO0010096985'),dict(providerSymbol='OTHER'),dict(currency='SEK'),
                  dict(currency='usd'),dict(adjusted=0),dict(adjustmentBasis='split_only'),
                  dict(adjustmentBasis='estimated'),dict(derivedResearchPermitted=True),dict(derivedResearchPermitted=1),
                  dict(redistributionPermitted=1),dict(publicDisplayPermitted=False),dict(publicRawRedistribution=False),
                  dict(priceType='intraday'),dict(splitAdjusted=True),dict(held=True),
                  dict(reviewRequired=True),dict(validThrough='2001-01-01'),dict(sourceUrl='https://owner@example.org'),
                  dict(licenseReference='https://'),dict(sourceUrl='https://example.org/data?secret=test')):
   with self.subTest(changes=changes):
    self.equity(**changes)
    with self.assertRaises(ValueError):import_csv(self.root,self.rows,self.manifest)
    self.assertEqual(out.read_bytes(),before)

 def test_strict_dates_bar_bounds_and_retained_conflicts(self):
  self.equity()
  self.write_rows(['date','close','volume'],self.bar_rows())
  out=import_csv(self.root,self.rows,self.manifest)
  before=out.read_bytes()
  for changes in (dict(date='20261102'),dict(date='2026-W45-1'),dict(date='2026-02-29'),
                  dict(date='2099-12-01'),dict(date='2026-11-01'),dict(date='2026-11-03'),
                  dict(close='1e-10'),dict(close='NaN'),dict(close='Inf'),dict(close='-2'),
                  dict(volume='-1'),dict(volume='9007199254740992'),dict(volume='101')):
   with self.subTest(changes=changes):
    rows=self.bar_rows()
    rows[0].update(changes)
    self.write_rows(['date','close','volume'],rows)
    with self.assertRaises(ValueError):import_csv(self.root,self.rows,self.manifest)
    self.assertEqual(out.read_bytes(),before)
  self.write_rows(['date','close','volume'],self.bar_rows())
  damaged=json.loads(before)
  damaged['bars'].insert(0,dict(damaged['bars'][0],close=999))
  out.write_text(json.dumps(damaged))
  keep=out.read_bytes()
  with self.assertRaises(ValueError):import_csv(self.root,self.rows,self.manifest)
  self.assertEqual(out.read_bytes(),keep)

 def test_retained_bar_denials_and_basis_never_merge(self):
  self.equity(derivedResearchPermitted=True,priceType='end_of_day')
  self.write_rows(['date','close','volume'],self.bar_rows())
  out=import_csv(self.root,self.rows,self.manifest)
  saved=out.read_bytes()
  for changes in (dict(approved=False),dict(rawRedistributionPermitted=False),dict(held=True),
                  dict(derivedResearchPermitted=False),dict(publicDisplayPermitted=False),
                  dict(priceType='intraday'),dict(basis='split_only'),dict(adjustmentBasis='split_only')):
   with self.subTest(changes=changes):
    prior=json.loads(saved)
    prior['bars'][0].update(changes)
    out.write_text(json.dumps(prior))
    before=out.read_bytes()
    with self.assertRaises(ValueError):import_csv(self.root,self.rows,self.manifest)
    self.assertEqual(out.read_bytes(),before)

 def test_freight_keeps_route_units_and_precision(self):
  self.manifest_data('freight',routeCode='C3',unit='USD/t')
  self.write_rows(['date','value'],[{'date':'2026-11-0'+str(n),'value':'10.212345678'} for n in (1,2,3)])
  artifact=json.loads(import_csv(self.root,self.rows,self.manifest).read_bytes())
  self.assertEqual(artifact['unit'],'USD/t')
  self.assertEqual(artifact['observations'][0]['value'],10.21234568)
  self.assertNotIn('adjustmentBasis',artifact)

 def test_incoming_security_must_match_local_metadata(self):
  (self.root/'watchlist.json').write_text(json.dumps({'tickers':[dict(ticker='TEST.OL',mic='XOSL',currency='NOK')]}))
  self.write_rows(['date','close','volume'],self.bar_rows())
  for changes in (dict(mic='XNYS'),dict(currency='USD'),dict(listingId='ref:XHEL:TEST'),dict(listingId='ref:XOSL:WRONG')):
   self.equity(**changes)
   with self.assertRaises(ValueError):import_csv(self.root,self.rows,self.manifest)
  self.assertFalse((self.root/'data/history').exists())

class DurableArchiveTests(unittest.TestCase):
 def test_two_months_persist_and_deduplicate(self):
  with tempfile.TemporaryDirectory() as d:
   root=Path(d);data=root/'data';data.mkdir()
   def snapshot(day,key):
    return {'generated':day,'companies':[{'ticker':'TEST.OL','name':'Test Company','sector':'Tech','stories':[{'kind':'news','key':key,'headline':'Test Company reports results','url':f'https://sources.example.com/{key}','published':day,'publisher':'Issuer'}]}],'alerts':[]}
   (data/'signals.json').write_text(json.dumps(snapshot('2026-10-15T12:00:00Z','first')))
   one=build_monthly(root,datetime(2026,10,20,tzinfo=timezone.utc));self.assertEqual(one['total'],1)
   (data/'signals.json').write_text(json.dumps(snapshot('2026-11-01T12:00:00Z','second')))
   two=build_monthly(root,datetime(2026,11,5,tzinfo=timezone.utc));self.assertEqual(two['total'],2)
   three=build_monthly(root,datetime(2026,11,5,tzinfo=timezone.utc));self.assertEqual(three['total'],2)
   self.assertEqual([m['month'] for m in three['months']],['2026-11','2026-10'])
if __name__=='__main__':unittest.main()
