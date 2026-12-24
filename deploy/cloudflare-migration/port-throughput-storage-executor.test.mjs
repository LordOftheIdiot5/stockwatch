import test from "node:test";
import assert from "node:assert/strict";
import fs from "node:fs/promises";
import {DatabaseSync} from "node:sqlite";
import {executePortStorageCanary} from "./port-throughput-storage-executor.mjs";
import {proposePortCanary} from "./port-throughput-canary-preflight.mjs";
import {makeStorageFixture} from "./port-throughput-storage-test-input.mjs";
const snapshot=JSON.parse(await fs.readFile(new URL("../../data/shipping-ports.json",import.meta.url),"utf8"));
const proposal=await proposePortCanary(snapshot);
const legacy=await fs.readFile(new URL("../../docs/nordl-schema/0004_archive_verification.sql",import.meta.url),"utf8");
const expanded=await fs.readFile(new URL("port-throughput-d1-fixture.sql",import.meta.url),"utf8");
const {at,bytes,key,plan,approval,writeApproval}=makeStorageFixture(proposal);
function fixture({missingReceipt=false,legacyOnly=false,corruptIndex=false}={}){
 const local=new DatabaseSync(":memory:");local.exec(legacy);if(!legacyOnly)local.exec(expanded);
 local.prepare("INSERT INTO nordl_archive_verification_runs VALUES (?,?,?,?,?,?,?,?,?,?)").run(...plan.run);
 for(const r of plan.rows)local.prepare("INSERT INTO nordl_archive_verification_datasets VALUES (?,?,?,?,?,?,?,?,?,?)").run(...r);
 if(corruptIndex)local.exec("UPDATE nordl_archive_verification_runs SET verified_bytes=26");
 const store=new Map(missingReceipt?[]:[[key,bytes]]);let puts=0,inserts=0,fetches=0;
 const bucket={get:async k=>{const b=store.get(k);return b?{key:k,size:b.length,body:new Response(b).body}:null;},put:async(k,b,o)=>{puts++;assert.equal(o.onlyIf.get("If-None-Match"),"*");if(store.has(k))return null;store.set(k,b);return {key:k};}};
 const db={prepare:sql=>({bind:(...a)=>({all:async()=>({success:true,results:local.prepare(sql).all(...a)}),first:async()=>local.prepare(sql).get(...a)||null,run:async()=>{inserts++;return {success:true,meta:{changes:Number(local.prepare(sql).run(...a).changes)}};}})})};
 const rows=snapshot.series.flatMap(s=>s.history.map(p=>({indicator:{id:"IS.SHP.GOOD.TU"},countryiso3code:s.countryCode,date:p.date.slice(0,4),value:p.value})));
 const fetcher=async url=>{fetches++;return {status:200,url,redirected:false,headers:new Headers({"content-type":"application/json"}),body:new Response(JSON.stringify([{pages:1},rows])).body};};
 const args={bucket,db,snapshot,fetcher,approval,writeApproval,clock:()=>at};
 return {local,store,args,counts:()=>({puts,inserts,fetches})};
}
test("real SQLite, verified receipt, one immutable version, no replay writes",async()=>{const f=fixture();try{const r=await executePortStorageCanary(f.args);assert.deepEqual(f.counts(),{puts:1,inserts:1,fetches:1});assert.equal(r.ordinaryArchiveReceiptRows,26);assert.equal(r.productionWrites,2);assert.equal(r.repeat.putAttempts+r.repeat.insertAttempts,0);assert.equal(r.pointerWrites,0);assert.equal(r.publicPublication,false);const again=await executePortStorageCanary(f.args);assert.equal(again.productionWrites,0);assert.deepEqual(f.counts(),{puts:1,inserts:1,fetches:2});}finally{f.local.close();}});
test("reject wrong receipt, legacy schema and missing write approval before network",async()=>{for(const option of [{missingReceipt:true},{legacyOnly:true},{corruptIndex:true},{}]){const f=fixture(option);try{await assert.rejects(executePortStorageCanary({...f.args,...(Object.keys(option).length?{}:{writeApproval:null})}));assert.deepEqual(f.counts(),{puts:0,inserts:0,fetches:0});}finally{f.local.close();}}});
test("orphan recovered without object put and missing indexed object fails closed",async()=>{const f=fixture();try{await executePortStorageCanary(f.args);f.local.exec("DELETE FROM nordl_port_archive_versions_v2");const r=await executePortStorageCanary(f.args);assert.equal(r.first.putAttempts,0);assert.equal(r.first.versionsCreated,1);f.store.delete(proposal.objectKey);await assert.rejects(executePortStorageCanary(f.args),/index-without-object/);assert.equal(f.counts().puts,1);}finally{f.local.close();}});
