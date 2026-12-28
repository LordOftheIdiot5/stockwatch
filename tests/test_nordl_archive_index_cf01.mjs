import test from 'node:test';
import assert from 'node:assert/strict';
import {readFileSync} from 'node:fs';
import {createHash} from 'node:crypto';
import {archiveIndexPlan,indexArchiveReceipt,privateArchiveReceiptReader} from '../scripts/nordl-archive-index-cf01.mjs';
import {privateR2Store} from '../scripts/nordl-r2-store-v122.mjs';
const names='eurostat-roro usda-grain-indices worldbank-port-traffic unctad-connectivity official-energy-macro official-fx-macro entsoe-open twse-taiex tpex-tpex twse-formosa esma-identity housing-n77 housing-norway-n77 housing-uk-h93-compact housing-sweden-n79 housing-denmark-n80 housing-netherlands-n85 housing-history-h109 housing-finland-h110 housing-mortgage-h113 housing-mortgage-h114 housing-geography-n77 materials-n77 mineral-facility-summary-n78 mineral-geography-n82'.split(' ');
function fixture(){
 return {schemaVersion:1,scope:'private_archive_verification_metadata',runId:'123',attempt:'1',revision:'a'.repeat(40),checkedAt:'2026-12-07T21:40:00+00:00',verifiedObjects:25,verifiedBytes:2500,createdObjects:0,reusedObjects:25,scannerRetentionStatuses:['permission_pending'],publicPublication:false,datasets:[...names.map(n=>({dataset:n,status:'already_present',readbackVerified:true,bytes:100,sha256:'b'.repeat(64),privateValue:'never index'})),{dataset:'scanner-observations',status:'permission_pending',readbackVerified:false}]};
}
function encoded(doc){
 const bytes=Buffer.from(JSON.stringify(doc));
 const key='archive-verification/v1/2026-12-07/'+createHash('sha256').update(bytes).digest('hex')+'.json';
 return {bytes,key};
}
test('hash, complete scope, dates and counts validated before indexing',()=>{
 const x=encoded(fixture()),p=archiveIndexPlan(x.key,x.bytes);
 assert.equal(p.rows.length,26);assert.equal(p.run[6],25);
 assert.ok(!JSON.stringify(p).includes('never index'));
 assert.throws(()=>archiveIndexPlan(x.key,Buffer.from('{}')),/hash_mismatch/);
 for(const mutate of [d=>d.verifiedObjects++,d=>d.datasets.pop(),d=>d.datasets.push(d.datasets[0]),d=>d.publicPublication=true,d=>d.datasets[0].readbackVerified=false,d=>d.datasets[0].day='2026-02-31']){
  const d=fixture();mutate(d);const y=encoded(d);
  assert.throws(()=>archiveIndexPlan(y.key,y.bytes),/invalid_archive_receipt/);
 }
});
test('scanner counts preserve dates on replay and legacy absence stays null',()=>{
 const doc=fixture();
 const scanner={dataset:'scanner-observations',status:'already_present',readbackVerified:true,bytes:900};
 doc.datasets.pop();
 doc.datasets.push({...scanner,day:'2026-12-01',records:2},{...scanner,day:'2026-12-02',records:1});
 Object.assign(doc,{scannerRetentionStatuses:['already_present'],verifiedObjects:27,reusedObjects:27,verifiedBytes:4300});
 function plan(){
   const {key,bytes}=encoded(doc);
   return archiveIndexPlan(key,bytes).rows.filter(r=>r[1]===scanner.dataset).map(r=>[r[2],r[5]]);
 }
 const first=plan();
 assert.deepEqual(first,[['2026-12-01',2],['2026-12-02',1]]);
 assert.deepEqual(plan(),first);
 doc.datasets.at(-1).day='2026-12-01';
 assert.throws(plan,/invalid_archive_receipt/);
 doc.datasets.at(-1).day='2026-12-02';
 for(const value of [-1,1.5,true,1000001]){
   doc.datasets.at(-1).records=value;
   assert.throws(plan,/invalid_archive_receipt/);
 }
 for(const row of doc.datasets) delete row.records;
 assert.deepEqual(plan(),[['2026-12-01',null],['2026-12-02',null]]);
});
test('isolated D1/R2 replay, conflict rejection and indexed lookup',async()=>{
 const {Miniflare,convertV4MiniflareOptions}=await import('miniflare');
 const mf=new Miniflare(convertV4MiniflareOptions({modules:true,script:'export default {fetch(){return new Response("Not found",{status:404})}}',compatibilityDate:'2026-11-21',cf:false,r2Buckets:{ARCHIVE:'receipt-pilot'},d1Databases:{DB:'receipt-pilot'}}));
 try{
  const db=await mf.getD1Database('DB'),bucket=await mf.getR2Bucket('ARCHIVE'),store=privateArchiveReceiptReader(bucket);
  const sql=readFileSync(new URL('../docs/nordl-schema/0004_archive_verification.sql',import.meta.url),'utf8').replace(/^--.*$/gm,'');
  for(const stmt of sql.split(';').map(x=>x.trim()).filter(Boolean)){await db.prepare(stmt).run();await db.prepare(stmt).run();}
  const x=encoded(fixture());
  await assert.rejects(privateR2Store(bucket).putIfAbsent(x.key,x.bytes),/invalid_archive_key/);
  assert.equal(typeof store.putIfAbsent,'undefined');
  await bucket.put(x.key,x.bytes,{onlyIf:{etagDoesNotMatch:'*'}});
  const first=await indexArchiveReceipt(x.key,{store,db});
  assert.deepEqual(first,await indexArchiveReceipt(x.key,{store,db}));
  assert.equal((await db.prepare('SELECT count(*) AS n FROM nordl_archive_verification_runs').first()).n,1);
  assert.equal((await db.prepare('SELECT count(*) AS n FROM nordl_archive_verification_datasets').first()).n,26);
  const scanner=await db.prepare('SELECT status,verified_bytes FROM nordl_archive_verification_datasets WHERE dataset=?').bind('scanner-observations').first();
  assert.equal(scanner.status,'permission_pending');assert.equal(scanner.verified_bytes,null);
  const changed=fixture();changed.checkedAt='2026-12-07T21:41:00+00:00';
  const y=encoded(changed);await bucket.put(y.key,y.bytes,{onlyIf:{etagDoesNotMatch:'*'}});
  await assert.rejects(indexArchiveReceipt(y.key,{store,db}));
  assert.equal((await db.prepare('SELECT count(*) AS n FROM nordl_archive_verification_runs').first()).n,1);
  assert.equal((await mf.dispatchFetch('http://localhost/private')).status,404);
 }finally{await mf.dispose();}
});

test('receipt reader rejects unrelated keys and oversized objects before reading body',async()=>{
 let gets=0,reads=0;
 const reader=privateArchiveReceiptReader({get:async()=>{gets++;return {size:65537,arrayBuffer:async()=>{reads++;return new ArrayBuffer(1);}};}});
 await assert.rejects(reader.get('nordl/v1/receipts/'+ 'a'.repeat(64)+'.json'),/invalid_archive_receipt/);
 assert.equal(gets,0);
 await assert.rejects(reader.get(encoded(fixture()).key),/invalid_archive_receipt/);
 assert.equal(gets,1);assert.equal(reads,0);
});
