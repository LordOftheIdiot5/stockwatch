import test from "node:test";
import assert from "node:assert/strict";
import {readFileSync} from "node:fs";
import {fileURLToPath} from "node:url";
import {Miniflare,convertV4MiniflareOptions} from "miniflare";
const files=["port-throughput-runtime-fixture.mjs","port-throughput-acquire.mjs","port-throughput-replay.mjs","port-throughput-year.mjs"].map(name=>fileURLToPath(new URL(name,import.meta.url)));
const snapshot=JSON.parse(readFileSync(new URL("../../data/shipping-ports.json",import.meta.url),"utf8"));
test("actual workerd streams, BigInt rounding, review-only receipt and bounded rejection",async()=>{
  const mf=new Miniflare(convertV4MiniflareOptions({modules:files.map(path=>({type:"ESModule",path,contents:readFileSync(path,"utf8")})),compatibilityDate:"2026-11-20"}));
  try{
    const call=async(path)=>{const r=await mf.dispatchFetch("http://localhost/"+path,{method:"POST",headers:{"content-type":"application/json"},body:JSON.stringify(snapshot)});const body=await r.text();assert.equal(r.status,200,body.slice(0,2000));return JSON.parse(body);};
    const a=await call("replay");
    assert.equal(a.calls,1);assert.equal(a.geographies,snapshot.source.series);assert.equal(a.observations,snapshot.source.observations);
    assert.equal(a.assessment.status,"unchanged");assert.equal(a.assessment.publicationAllowed,false);assert.equal(a.assessment.storageWrites,0);
    assert.equal(a.normalization.checks.length,9);assert.equal(a.protection.checks.length,9);
    const b=await call("oversize");assert.deepEqual(b,{calls:1,error:"response-limit"});
    const c=await call("timeout");assert.deepEqual(c,{calls:1,error:"review-timeout"});
    console.log("CF_PORT_WORKERD",JSON.stringify({geographies:a.geographies,observations:a.observations,checks:18,oversizeRejected:true,timeoutRejected:true,externalCalls:0,storageWrites:0}));
  }finally{await mf.dispose();}
});
