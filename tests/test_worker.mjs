import assert from 'node:assert/strict';
import test from 'node:test';
import {readFileSync} from 'node:fs';
const content=readFileSync(new URL('../worker/index.js',import.meta.url),'utf8');
const {default:worker}=await import(new URL('../worker/index.js',import.meta.url));
const url='https://research.example.workers.dev';
function req(path,init={}){return new Request(url+path,init)}
test('unbound D1 fails closed',async()=>{
  const response=await worker.fetch(req('/api/health'),{});
  assert.equal(response.status,503);
  assert.deepEqual(await response.json(),{status:'unconfigured',storage:'d1'});
  assert.equal((await worker.fetch(req('/api/news'),{})).status,503);
});
test('health reads actual database row count',async()=>{
  const db={prepare(sql){assert.equal(sql,'SELECT articles FROM news_archive_count WHERE singleton=1');return {first:async()=>({articles:22})}}};
  const result=await worker.fetch(req('/api/health'),{DB:db});
  assert.equal(result.status,200);assert.equal((await result.json()).articles,22);
});
test('ingestion rejects bad auth/body and oversize',async()=>{
  const db={prepare:()=>{throw Error('must not touch DB')},batch:()=>{throw Error('must not batch')}};
  const un=await worker.fetch(req('/api/news/ingest',{method:'POST',body:'{}'}),{DB:db,NEWS_INGEST_TOKEN:'secret'});
  assert.equal(un.status,403);
  const bad=await worker.fetch(req('/api/news/ingest',{method:'POST',headers:{authorization:'Bearer secret'},body:'null'}),{DB:db,NEWS_INGEST_TOKEN:'secret'});
  assert.equal(bad.status,400);
  const big=await worker.fetch(req('/api/news/ingest',{method:'POST',headers:{authorization:'Bearer secret'},body:'x'.repeat(450001)}),{DB:db,NEWS_INGEST_TOKEN:'secret'});
  assert.equal(big.status,413);
});
test('valid article upsert is idempotent',async()=>{
  let query='',bound=null,batches=0;
  const db={prepare(sql){query=sql;return {bind(...xs){bound=xs;return {}}}},async batch(x){batches++;assert.equal(x.length,1);return x.map(()=>({success:true}))}};
  const data={items:[{id:'ABC:hash',ticker:'ABC.OL',name:'ABC',sector:'Energy',headline:'ABC reports earnings',type:'news',url:'https://issuer.example.org/news',published:'2026-11-12T10:00:00Z',match:'name_mentioned'}]};
  const result=await worker.fetch(req('/api/news/ingest',{method:'POST',headers:{authorization:'Bearer secret','content-type':'application/json'},body:JSON.stringify(data)}),{DB:db,NEWS_INGEST_TOKEN:'secret'});
  assert.equal(result.status,200);assert.equal((await result.json()).accepted,1);
  assert.match(query,/ON CONFLICT\(id\)/);assert.equal(JSON.parse(bound[0])[0][1],'ABC.OL');assert.equal(batches,1);
});

test('ingestion compares normalized BOM-prefixed secret without accepting wrong tokens',async()=>{
  const db={prepare(sql){return {bind(...v){return {}}}},async batch(stmts){return stmts.map(()=>({success:true}))}};
  const data={items:[{id:'A',ticker:'A.OL',headline:'Valid news',type:'news',url:'https://example.com/news',published:'2026-11-13T00:00:00Z'}]};
  const good=await worker.fetch(req('/api/news/ingest',{method:'POST',headers:{authorization:'Bearer secret'},body:JSON.stringify(data)}),{DB:db,NEWS_INGEST_TOKEN:'\ufeffsecret\n'});
  assert.equal(good.status,200);
  const bad=await worker.fetch(req('/api/news/ingest',{method:'POST',headers:{authorization:'Bearer wrong'},body:JSON.stringify(data)}),{DB:db,NEWS_INGEST_TOKEN:'\ufeffsecret\n'});
  assert.equal(bad.status,403);
});

test('public catalog matches metadata file without D1 or restricted payloads',async()=>{const r=await worker.fetch(req('/api/catalog'),{});assert.equal(r.status,200);const data=await r.json();assert.deepEqual(data,JSON.parse(readFileSync(new URL('../data/research-product-catalog.json',import.meta.url),'utf8')));assert.ok(data.datasets.every(x=>x.sourceUrl&&x.accessPolicy));assert.equal((await worker.fetch(req('/api/catalog',{method:'POST'}),{})).status,503)});

test('health fails closed for missing or invalid count, never falls back to full scan',async()=>{for(const row of [null,{articles:-1},{articles:'22'}]){let n=0;const DB={prepare(sql){n++;assert.equal(sql,'SELECT articles FROM news_archive_count WHERE singleton=1');return {first:async()=>row}}};const response=await worker.fetch(req('/api/health'),{DB});assert.equal(response.status,503);assert.equal(n,1)}});

test('batch dedup preserves first metadata and first verified source upgrade; bounded UTF-8 statements',async()=>{
 const writes=[];let calls=0;
 const DB={prepare(sql){assert.match(sql,/FROM json_each\(\?\)/);return {bind(body){assert.ok(Buffer.byteLength(body)<=64000);const rows=JSON.parse(body);assert.ok(rows.length<=50);return rows}}},async batch(stmts){calls++;writes.push(...stmts.flat());return stmts.map(()=>({success:true}))}};
 const base={id:'a',ticker:'A',headline:'first',type:'news',url:'https://example.test/a',published:'2026-12-05T00:00:00Z'};
 const items=[base,{...base,headline:'second',match:'name_mentioned'},{...base,match:'issuer_code'},...Array.from({length:120},(_,i)=>({...base,id:'row'+i,headline:'ø'.repeat(1000)}))];
 const response=await worker.fetch(req('/api/news/ingest',{method:'POST',headers:{authorization:'Bearer secret'},body:JSON.stringify({items})}),{DB,NEWS_INGEST_TOKEN:'secret'});
 assert.equal(response.status,200);assert.equal((await response.json()).accepted,123);assert.equal(writes.length,121);assert.equal(calls,1);assert.equal(writes[0][5],'first');assert.equal(writes[0][12],'name_mentioned');
});
test('failed batch is not acknowledged',async()=>{
 const DB={prepare(){return {bind(){return {}}}},async batch(){return [{success:false}]}};
 const items=[{id:'a',ticker:'A',headline:'first',type:'news',url:'https://example.test/a',published:'2026-12-05T00:00:00Z'}];
 const response=await worker.fetch(req('/api/news/ingest',{method:'POST',headers:{authorization:'Bearer secret'},body:JSON.stringify({items})}),{DB,NEWS_INGEST_TOKEN:'secret'});
 assert.equal(response.status,503);
});



const reviewHeaders={authorization:'Bearer reader'};
const privateEnv=DB=>({DB,NEWS_INGEST_TOKEN:'secret',MARKET_REVIEW_TOKEN:'reader',MARKET_INTELLIGENCE_ENABLED:'1'});
test('market intelligence stays disabled until opt-in, then requires private access for reads and writes',async()=>{
 let touched=0;
 const DB={prepare(){touched++;throw Error('private data')}};
 for(const route of ['/api/ownership?issuer=A','/api/events?ticker=A','/api/ownership/ingest','/api/events/ingest']){
  const method=route.endsWith('/ingest')?'POST':'GET';
  const disabled=await worker.fetch(req(route,{method,headers:reviewHeaders}),{DB,NEWS_INGEST_TOKEN:'secret'});
  assert.equal(disabled.status,404);
  const wrongRole=method==='POST'?reviewHeaders:{authorization:'Bearer secret'};
  assert.equal((await worker.fetch(req(route,{method,headers:wrongRole}),privateEnv(DB))).status,403);
  if(method==='GET'){
   for(const token of ['', 'secret']){
    const env={...privateEnv(DB),MARKET_REVIEW_TOKEN:token};
    assert.equal((await worker.fetch(req(route,{headers:{authorization:'Bearer secret'}}),env)).status,403);
   }
  }
  assert.equal((await worker.fetch(req(route,{method}),privateEnv(DB))).status,403);
 }
 assert.equal(touched,0);
});
test('reject impossible filters, invalid instants and conflicting identities before a database call',async()=>{
 let touched=0;
 const DB={prepare(){touched++;throw Error('invalid')}};
 for(const route of ['/api/ownership?issuer=A&before=2026-02-29','/api/events?before=2026-04-31T12:00:00Z','/api/events?before=2026-01-01T25:30:00Z']){
  assert.equal((await worker.fetch(req(route,{headers:reviewHeaders}),privateEnv(DB))).status,400);
 }
 const event={eventId:'n1:block_sale',newsItemId:'n1',ticker:'A',eventType:'block_sale',classifierVersion:1,evidenceBasis:'statement',classifiedAt:'2026-02-28T08:00:00Z'};
 const obs={observationId:'one',issuerId:'A',holderName:'Holder',holderRole:'unknown',shares:0,asOfDate:'2026-02-28',sourceId:'issuer',sourceUrl:'https://example.test/filing',confidence:'provisional',rightsPolicyId:'review',collectedAt:event.classifiedAt};
 for(const [route,payload] of [['events',{events:[{...event,classifiedAt:'2026-02-30T12:00:00Z'}]}],
  ['events',{events:[event,{...event,ticker:'B'}]}],['ownership',{observations:[obs,{...obs,shares:1}]}],
  ['ownership',{observations:[{...obs,publishedAt:'2026-02-31T12:00:00Z'}]}]]){
  const res=await worker.fetch(req('/api/'+route+'/ingest',{method:'POST',headers:{authorization:'Bearer secret'},body:JSON.stringify(payload)}),privateEnv(DB));
  assert.equal(res.status,400);
 }
 assert.equal(touched,0);
});
test('large multi-byte events stay inside the UTF-8 statement budget',async()=>{
 const parts=[];
 const DB={prepare(){return {bind(v){parts.push(v);return {}}}},async batch(stmts){return stmts.map(()=>({success:true}))}};
 const events=Array.from({length:50},(_,i)=>({eventId:'n'+i,newsItemId:'n'+i,ticker:'A',eventType:'block_sale',
  classifierVersion:1,evidenceBasis:'株'.repeat(490),classifiedAt:'2026-02-28T08:00:00Z'}));
 const res=await worker.fetch(req('/api/events/ingest',{method:'POST',headers:{authorization:'Bearer secret'},body:JSON.stringify({events})}),privateEnv(DB));
 assert.equal(res.status,200);
 assert.ok(parts.length>1&&parts.every(v=>Buffer.byteLength(v)<=64000));
 assert.equal(parts.flatMap(v=>JSON.parse(v)).length,50);
});

test('event ingestion requires authentication and validates the complete event envelope',async()=>{
 let touched=0;
 const DB={prepare(){touched++;return {bind(){return {}}}},async batch(){touched++;return [{success:true}]}};
 const event={eventId:'news-1:accelerated_bookbuild',newsItemId:'news-1',ticker:'INSTA.OL',eventType:'accelerated_bookbuild',classifierVersion:1,evidenceBasis:'headline phrase: accelerated bookbuilding',classifiedAt:'2026-12-18T08:00:00Z'};
 const denied=await worker.fetch(req('/api/events/ingest',{method:'POST',body:JSON.stringify({events:[event]})}),privateEnv(DB));
 assert.equal(denied.status,403);assert.equal(touched,0);
 const invalid=await worker.fetch(req('/api/events/ingest',{method:'POST',headers:{authorization:'Bearer secret'},body:JSON.stringify({events:[{...event,eventType:'insider_guilt'}]})}),privateEnv(DB));
 assert.equal(invalid.status,400);assert.equal(touched,0);
});

test('event ingestion deduplicates event IDs and writes bounded idempotent batches',async()=>{
 let sql='',bound=null,batches=0;
 const DB={prepare(q){sql=q;return {bind(v){bound=v;return {}}}},async batch(stmts){batches++;assert.equal(stmts.length,1);return [{success:true}]}};
 const event={eventId:'news-1:block_sale',newsItemId:'news-1',ticker:'INSTA.OL',eventType:'block_sale',classifierVersion:1,evidenceBasis:'headline phrase: block sale',classifiedAt:'2026-12-18T08:00:00Z'};
 const response=await worker.fetch(req('/api/events/ingest',{method:'POST',headers:{authorization:'Bearer secret'},body:JSON.stringify({events:[event,event]})}),privateEnv(DB));
 assert.equal(response.status,200);assert.equal((await response.json()).accepted,2);
 assert.match(sql,/ON CONFLICT\(event_id\) DO NOTHING/);
 assert.match(sql,/FROM json_each\(\?\)/);
 const rows=JSON.parse(bound);assert.equal(rows.length,1);assert.equal(rows[0][3],'block_sale');assert.equal(batches,1);
});

test('event read endpoint filters by issuer and event type with bounded result size',async()=>{
 let sql='',args=[];
 const DB={
  prepare(q){
   sql=q;
   return {bind(...v){
    args=v;
    return {all:async()=>({results:[{eventId:'e1',ticker:'INSTA.OL',eventType:'block_sale'}]})};
   }};
  }
 };
 const response=await worker.fetch(req('/api/events?ticker=INSTA.OL&type=block_sale&limit=999',{headers:reviewHeaders}),privateEnv(DB));
 assert.equal(response.status,200);const body=await response.json();assert.equal(body.count,1);assert.equal(body.limit,100);
 assert.match(sql,/JOIN news_items/);assert.deepEqual(args,['INSTA.OL','block_sale',100]);
});

test('event read endpoint rejects unknown event types and malformed dates',async()=>{
 let touched=0;const DB={prepare(){touched++;throw Error('must not query')}};
 const badType=await worker.fetch(req('/api/events?type=made_up',{headers:reviewHeaders}),privateEnv(DB));
 const badDate=await worker.fetch(req('/api/events?before=yesterday',{headers:reviewHeaders}),privateEnv(DB));
 assert.equal(badType.status,400);assert.equal(badDate.status,400);assert.equal(touched,0);
});


test('ownership ingestion requires auth and rejects invalid beneficial claims before storage',async()=>{
 let touched=0;const DB={prepare(){touched++;return {bind(){return {}}}},async batch(){touched++;return [{success:true}]}};
 const observation={observationId:'obs-1',issuerId:'listing:XOSL:INSTA',holderName:'Nominee Custodian',holderRole:'nominee_custodian',shares:1000000,ownershipPercent:null,denominatorShares:null,asOfDate:'2026-12-17',sourceId:'issuer-register',sourceUrl:'https://issuer.example/shareholders',confidence:'verified_primary',rightsPolicyId:'public-register',collectedAt:'2026-12-18T08:00:00Z'};
 const denied=await worker.fetch(req('/api/ownership/ingest',{method:'POST',body:JSON.stringify({observations:[observation]})}),privateEnv(DB));
 assert.equal(denied.status,403);assert.equal(touched,0);
 const invalid=await worker.fetch(req('/api/ownership/ingest',{method:'POST',headers:{authorization:'Bearer secret'},body:JSON.stringify({observations:[{...observation,ownershipPercent:120}]})}),privateEnv(DB));
 assert.equal(invalid.status,400);assert.equal(touched,0);
});

test('ownership ingestion persists dated nominee observations idempotently',async()=>{
 let sql='',bound=null,batches=0;
 const DB={prepare(q){sql=q;return {bind(v){bound=v;return {}}}},async batch(stmts){batches++;return stmts.map(()=>({success:true}))}};
 const observation={observationId:'obs-1',issuerId:'listing:XOSL:INSTA',issuerListingId:'listing:XOSL:INSTA',shareClassId:'security:NO0010762792',holderEntityId:null,holderLei:null,holderName:'Nominee Custodian',holderRole:'nominee_custodian',shares:1000000,ownershipPercent:null,denominatorShares:null,currency:'NOK',asOfDate:'2026-12-17',publishedAt:'2026-12-18T08:00:00Z',sourceId:'issuer-register',sourceUrl:'https://issuer.example/shareholders',sourceRecordId:'snapshot-2026-12-17',confidence:'verified_primary',rightsPolicyId:'public-register',collectedAt:'2026-12-18T08:01:00Z',supersedesObservationId:null};
 const response=await worker.fetch(req('/api/ownership/ingest',{method:'POST',headers:{authorization:'Bearer secret'},body:JSON.stringify({observations:[observation,observation]})}),privateEnv(DB));
 assert.equal(response.status,200);assert.equal((await response.json()).accepted,2);assert.match(sql,/ON CONFLICT\(observation_id\) DO NOTHING/);
 const rows=JSON.parse(bound);assert.equal(rows.length,1);assert.equal(rows[0][9],'nominee_custodian');assert.equal(rows[0][11],null);assert.equal(batches,1);
});

test('ownership read endpoint requires an issuer or holder and bounds results',async()=>{
 let sql='',args=[];const DB={prepare(q){sql=q;return {bind(...v){args=v;return {all:async()=>({results:[{observationId:'obs-1',holderRole:'nominee_custodian'}]})}}}}};
 const missing=await worker.fetch(req('/api/ownership',{headers:reviewHeaders}),privateEnv(DB));assert.equal(missing.status,400);
 const response=await worker.fetch(req('/api/ownership?issuer=listing%3AXOSL%3AINSTA&limit=500',{headers:reviewHeaders}),privateEnv(DB));
 assert.equal(response.status,200);const body=await response.json();assert.equal(body.count,1);assert.equal(body.limit,100);
 assert.match(sql,/FROM ownership_observations/);assert.deepEqual(args,['listing:XOSL:INSTA',100]);
});

test('ownership ingestion rejects impossible dates and non-HTTPS source URLs',async()=>{
 let touched=0;const DB={prepare(){touched++;throw Error('must not write')}};
 const base={observationId:'bad-date',issuerId:'listing:XOSL:INSTA',holderName:'Holder',holderRole:'direct_registered',shares:100,ownershipPercent:null,asOfDate:'2026-02-30',sourceId:'register',sourceUrl:'https://issuer.example/register',confidence:'verified_primary',rightsPolicyId:'public-register',collectedAt:'2026-12-18T08:00:00Z'};
 for(const observation of [base,{...base,observationId:'bad-url',asOfDate:'2026-02-28',sourceUrl:'http://issuer.example/register'}]){
  const response=await worker.fetch(req('/api/ownership/ingest',{method:'POST',headers:{authorization:'Bearer secret'},body:JSON.stringify({observations:[observation]})}),privateEnv(DB));
  assert.equal(response.status,400);
 }
 assert.equal(touched,0);
});
