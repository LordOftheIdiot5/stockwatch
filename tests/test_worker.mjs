import assert from 'node:assert/strict';
import test from 'node:test';
import {readFileSync} from 'node:fs';
const content=readFileSync(new URL('../worker/index.js',import.meta.url),'utf8');
const {default:worker}=await import('data:text/javascript;charset=utf-8,'+encodeURIComponent(content));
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
  const db={prepare(sql){query=sql;return {bind(...xs){bound=xs;return {}}}},async batch(x){batches++;assert.equal(x.length,1)}};
  const data={items:[{id:'ABC:hash',ticker:'ABC.OL',name:'ABC',sector:'Energy',headline:'ABC reports earnings',type:'news',url:'https://issuer.example.org/news',published:'2026-11-12T10:00:00Z',match:'name_mentioned'}]};
  const result=await worker.fetch(req('/api/news/ingest',{method:'POST',headers:{authorization:'Bearer secret','content-type':'application/json'},body:JSON.stringify(data)}),{DB:db,NEWS_INGEST_TOKEN:'secret'});
  assert.equal(result.status,200);assert.equal((await result.json()).accepted,1);
  assert.match(query,/ON CONFLICT\(id\)/);assert.equal(bound[1],'ABC.OL');assert.equal(batches,1);
});

test('ingestion compares normalized BOM-prefixed secret without accepting wrong tokens',async()=>{
  const db={prepare(sql){return {bind(...v){return {}}}},async batch(stmts){}};
  const data={items:[{id:'A',ticker:'A.OL',headline:'Valid news',type:'news',url:'https://example.com/news',published:'2026-11-13T00:00:00Z'}]};
  const good=await worker.fetch(req('/api/news/ingest',{method:'POST',headers:{authorization:'Bearer secret'},body:JSON.stringify(data)}),{DB:db,NEWS_INGEST_TOKEN:'\ufeffsecret\n'});
  assert.equal(good.status,200);
  const bad=await worker.fetch(req('/api/news/ingest',{method:'POST',headers:{authorization:'Bearer wrong'},body:JSON.stringify(data)}),{DB:db,NEWS_INGEST_TOKEN:'\ufeffsecret\n'});
  assert.equal(bad.status,403);
});

test('public catalog matches metadata file without D1 or restricted payloads',async()=>{const r=await worker.fetch(req('/api/catalog'),{});assert.equal(r.status,200);const data=await r.json();assert.deepEqual(data,JSON.parse(readFileSync(new URL('../data/research-product-catalog.json',import.meta.url),'utf8')));assert.ok(data.datasets.every(x=>x.sourceUrl&&x.accessPolicy));assert.equal((await worker.fetch(req('/api/catalog',{method:'POST'}),{})).status,503)});

test('health fails closed for missing or invalid count, never falls back to full scan',async()=>{for(const row of [null,{articles:-1},{articles:'22'}]){let n=0;const DB={prepare(sql){n++;assert.equal(sql,'SELECT articles FROM news_archive_count WHERE singleton=1');return {first:async()=>row}}};const response=await worker.fetch(req('/api/health'),{DB});assert.equal(response.status,503);assert.equal(n,1)}});
