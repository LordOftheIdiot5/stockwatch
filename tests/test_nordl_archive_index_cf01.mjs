import test from 'node:test';
import assert from 'node:assert/strict';
import {readFileSync} from 'node:fs';
import {createHash} from 'node:crypto';
import {Miniflare,convertV4MiniflareOptions} from 'miniflare';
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
test('isolated D1/R2 replay, conflict rejection and indexed lookup',async()=>{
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
