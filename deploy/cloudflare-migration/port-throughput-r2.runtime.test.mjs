import test from "node:test";
import assert from "node:assert/strict";
import {readFileSync} from "node:fs";
import {fileURLToPath} from "node:url";
import {Miniflare,convertV4MiniflareOptions} from "miniflare";
const files=["port-throughput-r2-fixture.mjs","port-throughput-r2.mjs","port-throughput-archive-plan.mjs","port-throughput-replay.mjs","port-throughput-year.mjs"].map(name=>fileURLToPath(new URL(name,import.meta.url)));
const snapshot=JSON.parse(readFileSync(new URL("../../data/shipping-ports.json",import.meta.url),"utf8"));
test("isolated native R2 binding: immutable create, reuse, revision, rejection, race and corruption",async()=>{
  const mf=new Miniflare(convertV4MiniflareOptions({modules:files.map(path=>({type:"ESModule",path,contents:readFileSync(path,"utf8")})),compatibilityDate:"2026-11-20",r2Buckets:{FIXTURE:"isolated-port-archive-fixture"}}));
  try{
    const call=async(operation,expected=200)=>{
      const r=await mf.dispatchFetch("http://localhost/test",{method:"POST",headers:{"content-type":"application/json"},body:JSON.stringify({snapshot,operation})});
      const body=await r.text();assert.equal(r.status,expected,body);return JSON.parse(body);
    };
    const race=await call("race");
    assert.equal(race.before,0);assert.equal(race.after,1);
    assert.equal(race.result.reduce((n,r)=>n+r.fixtureObjectsCreated,0),1);
    assert.ok(race.result.every(r=>r.readbackVerified&&r.productionWrites===0&&r.d1Writes===0&&r.publicPublication===false));
    const a=await call("normal");
    assert.equal(a.result.status,"already-present");assert.equal(a.result.fixturePutAttempts,0);
    assert.equal(a.result.observations,snapshot.source.observations);assert.equal(a.after,1);
    const b=await call("revision");
    assert.equal(b.result.status,"created");assert.equal(b.result.sourceChange,"revision-review");assert.notEqual(b.result.objectKey,a.result.objectKey);assert.equal(b.after,2);
    const old=await call("normal");assert.equal(old.result.objectKey,a.result.objectKey);assert.equal(old.result.fixturePutAttempts,0);
    const missing=await call("missing");assert.equal(missing.result.status,"retain-last-good");assert.equal(missing.result.fixturePutAttempts,0);assert.equal(missing.after,2);
    assert.equal((await call("wrong-digest",422)).error,"fixture-digest-not-approved");
    assert.equal((await call("corrupt",422)).error,"archive-readback-mismatch");
    assert.equal((await call("normal",422)).error,"archive-readback-mismatch");
    console.log("CF_PORT_R2_FIXTURE",JSON.stringify({observations:a.result.observations,contentBytes:a.result.bytes,createdVersions:2,unchangedPutAttempts:0,concurrentCreateProtected:true,missingRetained:true,corruptionRejected:true,productionWrites:0,d1Writes:0}));
  }finally{await mf.dispose();}
});
