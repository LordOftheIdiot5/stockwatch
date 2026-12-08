import test from "node:test";
import assert from "node:assert/strict";
import {readFileSync} from "node:fs";
import {fileURLToPath} from "node:url";
import {Miniflare,convertV4MiniflareOptions} from "miniflare";
const files=["port-throughput-d1-fixture.mjs","port-throughput-d1.mjs","port-throughput-r2.mjs","port-throughput-archive-plan.mjs","port-throughput-replay.mjs","port-throughput-year.mjs"].map(name=>fileURLToPath(new URL(name,import.meta.url)));
const snapshot=JSON.parse(readFileSync(new URL("../../data/shipping-ports.json",import.meta.url),"utf8"));
const schema=readFileSync(new URL("port-throughput-d1-fixture.sql",import.meta.url),"utf8");
test("isolated native D1 version index: R2-first, repeat, race, recovery and corruption",async()=>{
  const mf=new Miniflare(convertV4MiniflareOptions({modules:files.map(path=>({type:"ESModule",path,contents:readFileSync(path,"utf8")})),compatibilityDate:"2026-11-20",r2Buckets:{FIXTURE:"isolated-port-index-r2"},d1Databases:{INDEX:"isolated-port-index-d1"}}));
  try{
    const db=await mf.getD1Database("INDEX");
    for(const sql of schema.replace(/^--.*$/gm,"").split(/;\s*(?=CREATE |$)/).map(s=>s.trim()).filter(Boolean))await db.prepare(sql).run();
    const call=async(operation,expected=200)=>{
      const r=await mf.dispatchFetch("http://localhost/test",{method:"POST",headers:{"content-type":"application/json"},body:JSON.stringify({snapshot,operation})});
      const body=await r.text();assert.equal(r.status,expected,body);return JSON.parse(body);
    };
    const race=await call("race");
    assert.deepEqual(race.before,{r2:0,d1:0});assert.deepEqual(race.after,{r2:1,d1:1});
    assert.equal(race.result.reduce((n,r)=>n+r.fixtureD1VersionsCreated,0),1);
    assert.ok(race.result.every(r=>r.indexReadbackVerified&&r.archive.readbackVerified&&r.productionWrites===0&&!r.publicPublication));
    const a=await call("later");assert.equal(a.result.indexStatus,"already-indexed");assert.equal(a.result.fixtureD1InsertAttempts,0);assert.equal(a.result.archive.fixturePutAttempts,0);
    const prior=await db.prepare("SELECT first_indexed_check FROM nordl_port_archive_versions_v2").first();assert.equal(prior.first_indexed_check,"2026-12-08T15:09:24.000Z");
    assert.equal((await call("orphan",422)).error,"fixture-db-required");
    const b=await call("recover");assert.deepEqual(b.before,{r2:2,d1:1});assert.deepEqual(b.after,{r2:2,d1:2});assert.equal(b.result.archive.fixturePutAttempts,0);assert.equal(b.result.fixtureD1VersionsCreated,1);
    const missing=await call("missing");assert.equal(missing.result.indexStatus,"not-indexed");assert.equal(missing.result.fixtureD1InsertAttempts,0);assert.deepEqual(missing.after,{r2:2,d1:2});
    assert.equal((await call("corrupt-d1",422)).error,"version-index-mismatch");
    assert.equal((await call("corrupt-r2",422)).error,"archive-readback-mismatch");
    console.log("CF_PORT_D1_FIXTURE",JSON.stringify({indexedVersions:2,unchangedD1InsertAttempts:0,unchangedR2PutAttempts:0,concurrentIndexProtected:true,orphanRecovered:true,missingNotIndexed:true,indexCorruptionRejected:true,r2CorruptionRejected:true,productionWrites:0}));
  }finally{await mf.dispose();}
});
