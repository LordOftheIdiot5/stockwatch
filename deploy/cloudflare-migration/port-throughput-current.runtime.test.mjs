import test from "node:test";
import assert from "node:assert/strict";
import {readFileSync} from "node:fs";
import {fileURLToPath} from "node:url";
import {Miniflare,convertV4MiniflareOptions} from "miniflare";
const files=["port-throughput-current-fixture.mjs","port-throughput-dashboard-reader.mjs","port-throughput-dashboard-projection.mjs","port-throughput-current.mjs","port-throughput-d1.mjs","port-throughput-r2.mjs","port-throughput-archive-plan.mjs","port-throughput-replay.mjs","port-throughput-year.mjs"].map(name=>fileURLToPath(new URL(name,import.meta.url)));
const snapshot=JSON.parse(readFileSync(new URL("./port-throughput-accepted-fixture.json",import.meta.url),"utf8"));
const schema=readFileSync(new URL("port-throughput-d1-fixture.sql",import.meta.url),"utf8");
test("native fixture: explicit current selection, CAS, historical readback, coverage and corruption",async()=>{
 const mf=new Miniflare(convertV4MiniflareOptions({modules:files.map(path=>({type:"ESModule",path,contents:readFileSync(path,"utf8")})),compatibilityDate:"2026-11-20",r2Buckets:{FIXTURE:"isolated-port-current-r2"},d1Databases:{INDEX:"isolated-port-current-d1"}}));
 try{
  const db=await mf.getD1Database("INDEX");
  for(const sql of schema.replace(/^--.*$/gm,"").split(/;\s*(?=CREATE |$)/).map(s=>s.trim()).filter(Boolean))await db.prepare(sql).run();
  const call=async(operation,options={},status=200)=>{const r=await mf.dispatchFetch("http://localhost/test",{method:"POST",headers:{"content-type":"application/json"},body:JSON.stringify({snapshot,operation,...options})});const body=await r.text();assert.equal(r.status,status,body);return JSON.parse(body);};
  const [a,b,c,d]=await Promise.all(["base","revision","addition","revision2"].map(variant=>call("stage",{variant})));
  assert.ok([a,b,c,d].every(x=>x.indexed));
  assert.equal(await call("current"),null);
  const race=await call("race",{sha:a.sha});assert.deepEqual(race.map(r=>r.status).sort(),["conflict","promoted"]);
  const p1=(await call("current")).pointer;assert.equal(p1.generation,1);assert.equal(p1.contentSha,a.sha);
  assert.equal((await call("promote",{sha:a.sha,expectedCurrent:p1})).pointerPutAttempts,0);
  assert.equal((await call("promote",{sha:b.sha})).status,"conflict");
  assert.equal((await call("promote",{sha:b.sha,expectedCurrent:p1},422)).error,"nonmonotonic-promotion");
  const p2=(await call("promote",{sha:b.sha,expectedCurrent:p1,approvedAt:"2026-12-08T15:11:00.000Z"})).pointer;assert.equal(p2.generation,2);assert.equal(p2.previousSha,a.sha);
  assert.equal((await call("version",{sha:a.sha})).index.observations,snapshot.source.observations);
  assert.equal((await call("current")).version.sha,b.sha);
  const p3=(await call("promote",{sha:c.sha,expectedCurrent:p2,approvedAt:"2026-12-08T15:12:00.000Z"})).pointer;assert.equal(p3.generation,3);
  assert.equal((await call("promote",{sha:d.sha,expectedCurrent:p3,approvedAt:"2026-12-08T15:13:00.000Z"},422)).error,"missing-current-observations");
  assert.equal((await call("promote",{sha:"f".repeat(64),expectedCurrent:p3,approvedAt:"2026-12-08T15:13:00.000Z"},422)).error,"version-index-invalid");
  assert.equal((await call("current")).version.sha,c.sha);
  await call("corrupt-version",{variant:"base"});assert.equal((await call("version",{sha:a.sha},422)).error,"version-object-digest");
  await call("corrupt-pointer");assert.equal((await call("current",{},422)).error,"pointer-invalid");
  console.log("CF_PORT_CURRENT_FIXTURE",JSON.stringify({versions:4,promotedGenerations:3,unchangedPointerWrites:0,concurrentPromotionProtected:true,historicalReadback:true,missingCoverageRejected:true,unindexedRejected:true,corruptionRejected:true,productionWrites:0}));
 }finally{await mf.dispose();}
});

test("native dashboard verified read, bounded access and safe fallback",async()=>{
 const mf=new Miniflare(convertV4MiniflareOptions({modules:files.map(path=>({type:"ESModule",path,contents:readFileSync(path,"utf8")})),compatibilityDate:"2026-11-20",r2Buckets:{FIXTURE:"isolated-dashboard-r2"},d1Databases:{INDEX:"isolated-dashboard-d1"}}));
 try{
  const db=await mf.getD1Database("INDEX"),bucket=await mf.getR2Bucket("FIXTURE");
  for(const sql of schema.replace(/^--.*$/gm,"").split(/;\s*(?=CREATE |$)/).map(s=>s.trim()).filter(Boolean))await db.prepare(sql).run();
  const call=async(operation,options={})=>{const r=await mf.dispatchFetch("http://localhost/test",{method:"POST",headers:{"content-type":"application/json"},body:JSON.stringify({snapshot,operation,...options})});const body=await r.text();assert.equal(r.status,200,body);return JSON.parse(body);};
  const fallback=(r,reason)=>{assert.equal(r.reason,reason);assert.equal(r.mode,"static-fallback");assert.equal(r.data.source.status,"fallback");assert.equal(r.data.source.lastSuccessAt,snapshot.source.lastSuccessAt);assert.deepEqual(r.data.series,snapshot.series);assert.equal(r.storageWrites,0);};
  const disabled=await call("dashboard");fallback(disabled,"archive-read-disabled");assert.equal(disabled.r2Reads+disabled.d1Queries,0);
  const absent=await call("dashboard",{enabled:true});fallback(absent,"current-pointer-missing");assert.equal(absent.r2Reads,1);assert.equal(absent.d1Queries,0);
  const checkedAt="2026-12-09T01:17:00.000Z",approvedAt="2026-12-09T01:18:00.000Z";
  const stage=await call("stage",{checkedAt});assert.equal(stage.indexed,true);
  const p=(await call("promote",{sha:stage.sha,approvedAt})).pointer;assert.equal(p.generation,1);
  const before=(await bucket.list()).objects.map(o=>[o.key,o.etag]).sort();
  const verified=await call("dashboard",{enabled:true});assert.equal(verified.mode,"verified-archive");assert.equal(verified.r2Reads,2);assert.equal(verified.d1Queries,1);assert.equal(verified.storageWrites,0);
  assert.equal(verified.data.source.observations,225);assert.equal(verified.data.source.series,15);assert.equal(verified.data.source.lastSuccessAt,checkedAt);
  assert.deepEqual(verified.data.series.map(({observedAt,...x})=>x),snapshot.series.map(({observedAt,...x})=>x));
  assert.deepEqual((await bucket.list()).objects.map(o=>[o.key,o.etag]).sort(),before);
  assert.equal((await db.prepare("SELECT COUNT(*) AS n FROM nordl_port_archive_versions_v2").first()).n,1);
  await call("corrupt-version",{checkedAt});const corrupt=await call("dashboard",{enabled:true});fallback(corrupt,"archive-read-unverified");assert.equal(corrupt.r2Reads,2);assert.equal(corrupt.d1Queries,1);
  await call("corrupt-pointer");const invalid=await call("dashboard",{enabled:true});fallback(invalid,"archive-read-unverified");assert.equal(invalid.r2Reads,1);assert.equal(invalid.d1Queries,0);
  console.log("CF_PORT_DASHBOARD_NATIVE "+JSON.stringify({observations:225,series:15,disabledReads:0,verifiedR2Reads:2,verifiedD1Queries:1,missingPointerFallback:true,corruptVersionFallback:true,corruptPointerFallback:true,productionWrites:0}));
 }finally{await mf.dispose();}
});
