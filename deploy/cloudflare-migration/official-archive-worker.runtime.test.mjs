import test from "node:test";
import assert from "node:assert/strict";
import {readFileSync,readdirSync} from "node:fs";
import {join} from "node:path";
import {Miniflare,convertV4MiniflareOptions} from "miniflare";
import {makeStorageFixture} from "./port-throughput-storage-test-input.mjs";
import {claimPortOnce} from "./port-throughput-one-shot.mjs";
import {writeGate} from "./port-throughput-storage-executor.mjs";
import {proposePortCanary} from "./port-throughput-canary-preflight.mjs";
const dir=process.env.NORDL_ARCHIVE_DRY_RUN_DIR;
const schema=["../../docs/nordl-schema/0004_archive_verification.sql","port-throughput-d1-fixture.sql"].map(n=>readFileSync(new URL(n,import.meta.url),"utf8")).join("\n");
const snapshot=JSON.parse(readFileSync(new URL("../../data/shipping-ports.json",import.meta.url),"utf8"));
const caller=`export default {async fetch(request,env){const path=new URL(request.url).pathname;return path==="/status"?Response.json(await env.ARCHIVE.storageStatus()):path==="/canary"?Response.json(await env.ARCHIVE.runPortCanaryOnce()):path==="/pointer"?Response.json(await env.ARCHIVE.promoteFirstPortPointer()):path==="/source-check"?Response.json(await env.ARCHIVE.runFirstPortSourceCheck()):env.ARCHIVE.fetch(request);}}`;
test("bundled private Worker denies HTTP, leaves disabled canary inert, verifies exact schema and rejects old receipts",async()=>{
 assert.ok(dir,"dry-run bundle required");
 const scripts=readdirSync(dir).filter(x=>/\.(m?js)$/.test(x));assert.equal(scripts.length,1);
 const mf=new Miniflare(convertV4MiniflareOptions({workers:[
  {name:"caller",modules:true,script:caller,compatibilityDate:"2026-11-20",serviceBindings:{ARCHIVE:"archive"}},
  {name:"archive",modulesRoot:dir,modules:[{type:"ESModule",path:join(dir,scripts[0]),contents:readFileSync(join(dir,scripts[0]),"utf8")}],compatibilityDate:"2026-11-20",compatibilityFlags:["nodejs_compat"],bindings:{PORT_CANARY_ENABLED:"0",PORT_FIRST_POINTER_ENABLED:"0",PORT_RESEARCH_READ_ENABLED:"0",PORT_SOURCE_CHECK_ENABLED:"0",PORT_SOURCE_DIAGNOSTIC_ENABLED:"1",PORT_SOURCE_CHECK_APPROVAL:"malformed-fixture"},r2Buckets:{ARCHIVE:"isolated-official-archive-r2"},d1Databases:{INDEX:"isolated-official-archive-d1"}}
 ]}));
 try{
  const call=async path=>{const r=await mf.dispatchFetch("http://localhost"+path);assert.equal(r.status,200);return r.json();};
  const db=await mf.getD1Database("INDEX","archive"),bucket=await mf.getR2Bucket("ARCHIVE","archive");
  assert.equal((await mf.dispatchFetch("http://localhost/anything")).status,404);
  assert.equal((await call("/canary")).status,"disabled");
  assert.deepEqual(await call("/pointer"),{scope:"first-private-port-pointer",publicPublication:false,providerRequests:0,d1Writes:0,pointerWrites:0,status:"disabled"});
  assert.deepEqual(await call("/source-check"),{scope:"first-private-port-source-check",publicPublication:false,productionWrites:0,versionWrites:0,pointerWrites:0,r2Writes:0,claimWrites:0,receiptWrites:0,providerRequests:0,status:"disabled"});
  const diagnosticStatus=await call("/status");assert.equal(diagnosticStatus.status,"verification-failed");assert.equal(diagnosticStatus.diagnostic.stage,"approval-parse");assert.equal(diagnosticStatus.diagnostic.providerRequests,0);assert.equal(diagnosticStatus.diagnostic.productionWrites,0);
  for(const sql of schema.replace(/^--.*$/gm,"").split(/;\s*(?=CREATE |$)/).map(s=>s.trim()).filter(Boolean))await db.prepare(sql).run();
  assert.equal((await call("/status")).status,"ordinary-receipt-missing");
  const migration=readFileSync(new URL("port-source-schema-migration.review.sql",import.meta.url),"utf8");
  for(const sql of migration.replace(/^--.*$/gm,"").split(/;\s*(?=CREATE |$)/).map(s=>s.trim()).filter(Boolean))await db.prepare(sql).run();
  assert.equal((await call("/status")).status,"ordinary-receipt-missing");
  assert.equal((await call("/source-check")).status,"disabled");
  for(const file of ["0005_fingrid_archive.sql","0006_archive_objects.sql"]){
   const ddl=readFileSync(new URL("../../docs/nordl-schema/"+file,import.meta.url),"utf8");
   for(const sql of ddl.replace(/^--.*$/gm,"").split(/;\s*(?=CREATE |$)/).map(s=>s.trim()).filter(Boolean))await db.prepare(sql).run();
   assert.equal((await call("/status")).status,"ordinary-receipt-missing",file);
   assert.equal((await call("/source-check")).status,"disabled");
  }
  const f=makeStorageFixture(await proposePortCanary(snapshot));const row=[...f.plan.run];row[4]="2026-12-08T19:22:02.258966+00:00";
  await db.prepare("INSERT INTO nordl_archive_verification_runs VALUES (?,?,?,?,?,?,?,?,?,?)").bind(...row).run();
  const status=await call("/status");assert.equal(status.status,"pre-expansion-receipt");assert.equal(status.canaryEnabled,false);
  assert.equal((await call("/canary")).storageWrites,0);
  assert.equal((await db.prepare("SELECT COUNT(*) AS n FROM nordl_port_archive_versions_v2").first()).n,0);
  assert.equal((await bucket.list()).objects.length,0);
  console.log("CF_OFFICIAL_ARCHIVE_PRIVATE "+JSON.stringify({bundled:true,httpDenied:true,disabledCanary:true,expandedSchemaVerified:true,preExpansionRejected:true,productionWrites:0}));
 }finally{await mf.dispose();}
});

test("native R2 immutable claim arbitrates concurrent calls and never retries interrupted execution",async()=>{
 const mf=new Miniflare(convertV4MiniflareOptions({modules:true,script:"export default {fetch(){return new Response('ok')}}",compatibilityDate:"2026-11-20",r2Buckets:{ARCHIVE:"isolated-claim-r2"}}));
 try{
  const bucket=await mf.getR2Bucket("ARCHIVE");
  const f=makeStorageFixture(await proposePortCanary(snapshot));
  const approval=f.approval,write={...f.writeApproval,oneShotClaimAuthorized:true},clock=()=>f.at;
  let executions=0;
  const run=()=>claimPortOnce(bucket,approval,write,clock,writeGate,async()=>{executions++;return {productionWrites:2,publicPublication:false,pointerWrites:0};});
  await assert.rejects(claimPortOnce(bucket,approval,f.writeApproval,clock,writeGate,async()=>{throw Error("unexpected")}),/one-shot-claim-not-approved/);
  assert.equal((await bucket.list()).objects.length,0);
  const results=await Promise.all([run(),run(),run(),run()]);
  assert.equal(executions,1);assert.equal(results.filter(r=>r.status==="canary-complete").length,1);
  assert.equal(results.filter(r=>r.status==="claim-already-exists-review-required").length,3);
  assert.equal(results.find(r=>r.status==="canary-complete").productionWrites,3);
  assert.equal((await bucket.list()).objects.length,1);
  const other="b".repeat(64),a2={...approval,contentSha256:other},w2={...write,contentSha256:other};
  await assert.rejects(claimPortOnce(bucket,a2,w2,clock,writeGate,async()=>{throw Error("interrupted")}),/interrupted/);
  const retry=await claimPortOnce(bucket,a2,w2,clock,writeGate,async()=>{throw Error("unexpected retry")});
  assert.equal(retry.status,"claim-already-exists-review-required");
  assert.equal((await bucket.list()).objects.length,2);
  console.log("CF_PORT_ONE_SHOT_NATIVE "+JSON.stringify({concurrentInvocations:4,executions,duplicateClaimsRejected:3,interruptedClaimPreserved:true,unapprovedRejected:true,productionWrites:0}));
 }finally{await mf.dispose();}
});

test("miner bridge uses atomic R2 creation and prohibits writes in recovery",async()=>{
 const {operation}=await import("../../scripts/mining_bindings.cjs");
 const mf=new Miniflare(convertV4MiniflareOptions({modules:true,script:"export default {}",r2Buckets:["ARCHIVE"]}));
 try{
  const env=await mf.getBindings();
  const sha=(await import("node:crypto")).createHash("sha256").update("abc").digest("hex");
  const key="archive/crypto-mining-revenue/v1/source/2026-12-05/"+sha+".csv";
  const input={op:"create",key,data:"YWJj",ctype:"text/csv"};
  await assert.rejects(operation(env,input,false));
  await assert.rejects(operation(env,{...input,data:"eHl6"},true));
  assert.equal(await operation(env,input,true),true);
  assert.equal(await operation(env,input,true),false);
  assert.equal(await operation(env,{op:"get",key},false),"YWJj");
  await env.ARCHIVE.put(key,"other");
  assert.equal(await operation(env,input,true),false);
  assert.equal(await (await env.ARCHIVE.get(key)).text(),"other");
 }finally{await mf.dispose();}
});
