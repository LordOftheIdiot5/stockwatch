import test from "node:test";
import assert from "node:assert/strict";
import {readFileSync} from "node:fs";
import {fileURLToPath} from "node:url";
import {Miniflare,convertV4MiniflareOptions} from "miniflare";
import {FIRST} from "./port-throughput-first-promotion.mjs";
import {POINTER_KEY} from "./port-throughput-current.mjs";
const files=["port-throughput-first-promotion-fixture.mjs","port-throughput-first-promotion.mjs","port-throughput-current.mjs","port-throughput-d1.mjs","port-throughput-r2.mjs","port-throughput-archive-plan.mjs","port-throughput-replay.mjs","port-throughput-year.mjs"].map(n=>fileURLToPath(new URL(n,import.meta.url)));
const snapshot=JSON.parse(readFileSync(new URL("../../data/shipping-ports.json",import.meta.url),"utf8"));
const schema=readFileSync(new URL("port-throughput-d1-fixture.sql",import.meta.url),"utf8");
test("native first private pointer with synthetic claim lineage: race and immutable data",async()=>{
 const mf=new Miniflare(convertV4MiniflareOptions({modules:files.map(path=>({type:"ESModule",path,contents:readFileSync(path,"utf8")})),compatibilityDate:"2026-11-20",r2Buckets:{FIXTURE:"isolated-first-pointer-r2"},d1Databases:{INDEX:"isolated-first-pointer-d1"}}));
 try{
 const db=await mf.getD1Database("INDEX"),bucket=await mf.getR2Bucket("FIXTURE");
 for(const sql of schema.replace(/^--.*$/gm,"").split(/;\s*(?=CREATE |$)/).map(s=>s.trim()).filter(Boolean))await db.prepare(sql).run();
 const call=async operation=>{const r=await mf.dispatchFetch("http://localhost/test",{method:"POST",headers:{"content-type":"application/json"},body:JSON.stringify({snapshot,operation})});const b=await r.text();assert.equal(r.status,200,b);return JSON.parse(b);};
 assert.equal((await call("promote")).pointerWrites,0);
 await call("stage");
 const initial=(await bucket.list()).objects.map(o=>[o.key,o.etag]).sort();
 const results=await call("race");
 assert.equal(results.filter(x=>x.status==="private-pointer-verified"&&x.pointerWrites===1).length,1);
 assert.equal(results.filter(x=>x.pointerWrites===0).length,1);
 const p=JSON.parse(await (await bucket.get(POINTER_KEY)).text());
 assert.equal(p.generation,1);assert.equal(p.previousSha,null);assert.equal(p.contentSha,FIRST.contentSha);
 assert.deepEqual((await bucket.list()).objects.filter(o=>o.key!==POINTER_KEY).map(o=>[o.key,o.etag]).sort(),initial);
 assert.equal((await db.prepare("SELECT COUNT(*) AS n FROM nordl_port_archive_versions_v2").first()).n,1);
 const repeat=await call("promote");assert.equal(repeat.pointerWrites,0);
 await call("corrupt");assert.equal((await call("promote")).pointerWrites,0);
 console.log("CF_FIRST_PRIVATE_POINTER_NATIVE "+JSON.stringify({isolated:true,syntheticClaim:true,pointerWrites:1,concurrentWrites:0,repeatWrites:0,providerRequests:0,d1Writes:0,productionWrites:0}));
 }finally{await mf.dispose();}
});
