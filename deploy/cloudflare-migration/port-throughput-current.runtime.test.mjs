import test from "node:test";
import assert from "node:assert/strict";
import {readFileSync} from "node:fs";
import {fileURLToPath} from "node:url";
import {Miniflare,convertV4MiniflareOptions} from "miniflare";
const files=["port-throughput-current-fixture.mjs","port-throughput-current.mjs","port-throughput-d1.mjs","port-throughput-r2.mjs","port-throughput-archive-plan.mjs","port-throughput-replay.mjs","port-throughput-year.mjs"].map(name=>fileURLToPath(new URL(name,import.meta.url)));
const snapshot=JSON.parse(readFileSync(new URL("../../data/shipping-ports.json",import.meta.url),"utf8"));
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
