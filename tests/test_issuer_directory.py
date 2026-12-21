"""An issuer, its listing classes and the private pipeline must not be conflated."""
import sys, json, unittest, copy
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/'scripts'))
import company_directory as cd
import sync_onboarding_registry as sync
def read(name): return json.loads((ROOT/name).read_text(encoding="utf-8"))
S=read("data/onboarding-registry.json")
W=read("watchlist.json")
P=read("data/unlisted-news-reviewed-n41.json")
def build(s=S,w=W,p=P): return cd.project(s,w,p)
class DirectoryTests(unittest.TestCase):
 def test_proof(self):
  payload={**S["proof"]["fields"],**{k:S[k] for k in ("generation","added","baseline","listingRevision")}}
  doc={"payload":payload,"signature":S["proof"]["signature"]}
  self.assertEqual(sync.verify(doc,S)["payloadHash"],S["payloadHash"])
  self.assertEqual(build(),read("data/company-directory-v1.json"))
 def test_all(self):
  d=build()
  self.assertEqual(len(d['companies']),S["companyCoverage"]["total"])
  self.assertEqual(len(set(c['id'] for c in d['companies'])),len(d['companies']))
  listed=[c for c in d['companies'] if c['kind']=='listed']
  self.assertEqual(len(listed),S['companyCoverage']['listed'])
  self.assertEqual(sum(len(c['listingIds']) for c in listed),len(listed)+len(read('scripts/reviewed-share-classes.json')))
  self.assertTrue(all(c['name'] and c['id'] and c['profile'] for c in d['companies']))
  self.assertEqual(sum(len(c['members']) for c in d['companies']),sum(a['status']=='enabled' for a in S['added']))
  for r in S['listingRevision']['rows']:
   self.assertEqual(next(c for c in listed if c['id']==r['id'])['isin'],r['isin'])
  self.assertNotIn('sourceUrl',json.dumps(d))
 def test_venue_exit_preserves_issuer(self):
  d=build()
  self.assertEqual(d["listingEventsVersion"],1)
  self.assertEqual(d["coverage"],S["companyCoverage"])
  rows=[x for x in d["companies"] if "listingEvents" in x]
  self.assertEqual(len(rows),1)
  r=rows[0]
  self.assertEqual((r["kind"],r["name"]),("listed","AKVA GROUP ASA"))
  self.assertEqual(r["listingEvents"],[{"listingId":"registry:XOSL:BBG000QBN055","status":"delisted","mic":"XOSL","effective":"2026-12-15","lastTradingDay":"2026-12-14","source":"https://newsweb.oslobors.no/message/688789"}])
  self.assertEqual(r["listingIds"],[r["listingEvents"][0]["listingId"]])
 def test_exchange_notice_rejects_identity_drift(self):
  key="registry:XOSL:BBG000QBN055"
  record=dict(mic="XOSL",figi="BBG000QBN055",name="AKVA GROUP ASA")
  group=dict(kind="listed",listingIds=["other",key])
  for patch in [dict(mic="XLON"),dict(figi="other"),dict(name="Wrong"),dict(isin="wrong")]:
   with self.assertRaises(ValueError):cd.attach_listing_events({"other":group},{key:{**record,**patch}})
  with self.assertRaises(ValueError):cd.attach_listing_events({},{key:record})
  cd.attach_listing_events({"other":group},{key:record})
  self.assertEqual([x["listingId"] for x in group["listingEvents"]],[key])
 def test_rebuild_entry_point_matches_committed(self):
  import io, contextlib
  buf=io.StringIO()
  with contextlib.redirect_stdout(buf):self.assertEqual(cd.main([]),0)
  self.assertIn('unchanged',buf.getvalue())
 def test_drift(self):
  for key in ('listed','unlisted','total'):
   s=copy.deepcopy(S);s['companyCoverage'][key]+=1
   with self.assertRaises(ValueError):build(s)
  p=copy.deepcopy(P);p["companies"].pop()
  with self.assertRaises(ValueError):build(p=p)
  w=copy.deepcopy(W);next(c for c in w['tickers'] if c.get('onboarding'))['isin']='NO0010096985'
  with self.assertRaises(ValueError):build(w=w)
 def test_simulated_add_pause_replay(self):
  s=copy.deepcopy(S)
  for kind in ['listed','unlisted']:
   s['generation']+=1;s['companyCoverage']['generation']=s['generation']
   row={'kind':kind,'name':'Fixture '+kind+' Corp','country':'NO','sector':'Energy','id':('listing:XOSL:FXT' if kind=='listed' else 'entity:NO:000000009'),'status':'enabled','mic':'XOSL' if kind=='listed' else None,'isin':'NO0010000019' if kind=='listed' else None,'symbol':'FXT' if kind=='listed' else None,'admittedGeneration':s['generation']}
   s['added'].append(row)
   for field in (kind,'total'):s['companyCoverage'][field]+=1
  w,p,report=sync.sync({'payload':s},W,P);s['links']=report['linked']
  a=build(s,w,p);self.assertEqual(len(a['companies']),len(build()['companies'])+2)
  self.assertEqual(a,build(s,w,p))
  for c in s['added'][-2:]:
   c['status']='paused'
   for field in (c['kind'],'total'):s['companyCoverage'][field]-=1
  w,p,report=sync.sync({'payload':s},w,p);s['links']=report['linked']
  self.assertEqual(build(s,w,p)['companies'],build()['companies'])


class RetainedHistoryTests(unittest.TestCase):
 def test_history(self):
  from company_history import archive
  import tempfile
  with tempfile.TemporaryDirectory() as temp:
   data=Path(temp)
   (data/'news-store').mkdir()
   for kind in ('latest','reviewed'):
    (data/('unlisted-news-'+kind+'-n41.json')).write_text('{"items":[]}')
   issuer=next(c for c in build()['companies'] if len(c['listingIds'])>1)
   row=dict(ticker=issuer['id'],published='2026-11-02',identityTier='issuer_verified',url='https://example.org/a')
   rows=[row,dict(row,ticker=issuer['listingIds'][1]),dict(row,ticker='GHOST'),dict(row,url='https://example.org/b',identityTier='review_candidate'),dict(row,url='https://example.org/c',routine=True)]
   (data/'news-store/2026-11.json').write_text(json.dumps({'items':rows}))
   out=archive(data,build())
   self.assertEqual(len(out['periods']),S['companyCoverage']['total'])
   self.assertEqual(out['periods'][issuer['id']],{'2026-11':1})
   self.assertNotIn('GHOST',out['periods'])
   self.assertNotIn('https://',json.dumps(out))

 def test_disclosed_counterparties(self):
  from find_onboarding_suggestions import counterparties
  item=dict(evidenceStatus='issuer_disclosed',disclosedOn='2026-12-01',sourceUrl='https://issuer.example/a',subject='Equipment order',to='b')
  item['from']='a'
  d=dict(entities=[dict(id='a',name='Parent ASA'),dict(id='b',name='Vendor AB')],relationships=[item,dict(item,evidenceStatus='unconfirmed')])
  self.assertEqual([x['name'] for x in counterparties(d,{'keys':{'PARENT'}},'2026-10-01')],['Vendor AB'])
  self.assertEqual(counterparties(d,{'keys':{'PARENT','VENDOR'}},'2026-10-01'),[])

if __name__=="__main__":unittest.main()
