import test from "node:test";
import assert from "node:assert/strict";
import {readFileSync} from "node:fs";
import {fileURLToPath} from "node:url";
import {Miniflare,convertV4MiniflareOptions} from "miniflare";
import {proposePortCanary} from "./port-throughput-canary-preflight.mjs";
import {makeStorageFixture} from "./port-throughput-storage-test-input.mjs";
const snapshot=JSON.parse(readFileSync(new URL("../../data/shipping-ports.json",import.meta.url),"utf8"));
const proposal=await proposePortCanary(snapshot);
const f=makeStorageFixture(proposal);
const files=["port-throughput-storage-runtime-fixture.mjs","port-throughput-storage-executor.mjs","port-throughput-storage-schema.mjs","port-throughput-canary-preflight.mjs","port-throughput-current.mjs","port-throughput-acquire.mjs","port-throughput-r2.mjs","port-throughput-archive-plan.mjs","port-throughput-replay.mjs","port-throughput-year.mjs","../../scripts/nordl-archive-index-cf01.mjs"].map(n=>fileURLToPath(new URL(n,import.meta.url)));
const schema=["../../docs/nordl-schema/0004_archive_verification.sql","port-throughput-d1-fixture.sql"].map(n=>readFileSync(new URL(n,import.meta.url),"utf8")).join("\n");
test("native private storage executor: exact receipt, immutable write, replay and failure isolation",async()=>{
 const mf=new Miniflare(convertV4MiniflareOptions({modules:files.map(path=>({type:"ESModule",path,contents:readFileSync(path,"utf8")})),compatibilityDate:"2026-11-20",compatibilityFlags:["nodejs_compat"],r2Buckets:{FIXTURE:"isolated-port-executor-r2"},d1Databases:{INDEX:"isolated-port-executor-d1"}}));
 try{
  const db=await mf.getD1Database("INDEX"),bucket=await mf.getR2Bucket("FIXTURE");
  for(const sql of schema.replace(/^--.*$/gm,"").split(/;\s*(?=CREATE |$)/).map(s=>s.trim()).filter(Boolean))await db.prepare(sql).run();
  await db.prepare("INSERT INTO nordl_archive_verification_runs VALUES (?,?,?,?,?,?,?,?,?,?)").bind(...f.plan.run).run();
  for(const row of f.plan.rows)await db.prepare("INSERT INTO nordl_archive_verification_datasets VALUES (?,?,?,?,?,?,?,?,?,?)").bind(...row).run();
  const call=async(overrides={},status=200)=>{const r=await mf.dispatchFetch("http://localhost/test",{method:"POST",headers:{"content-type":"application/json"},body:JSON.stringify({snapshot,approval:f.approval,writeApproval:f.writeApproval,at:f.at,...overrides})});const raw=await r.text();assert.equal(r.status,status,raw);return JSON.parse(raw);};
  const count=async()=>({versions:(await db.prepare("SELECT COUNT(*) AS n FROM nordl_port_archive_versions_v2").first()).n,objects:(await bucket.list({prefix:"official-statistics/v2/worldbank-port-traffic/"})).objects.length});
  assert.deepEqual(await count(),{versions:0,objects:0});
  await call({},422); // Missing actual R2 receipt.
  assert.deepEqual(await count(),{versions:0,objects:0});
  await bucket.put(f.key,f.bytes);
  assert.equal((await call({writeApproval:null},422)).error,"storage-write-not-approved");
  assert.deepEqual(await count(),{versions:0,objects:0});
  const a=await call();assert.equal(a.fetches,1);assert.equal(a.receipt.ordinaryArchiveReceiptRows,26);assert.equal(a.receipt.first.objectsCreated,1);assert.equal(a.receipt.first.versionsCreated,1);assert.equal(a.receipt.repeat.putAttempts+a.receipt.repeat.insertAttempts,0);assert.equal(a.receipt.pointerWrites,0);assert.equal(a.receipt.publicPublication,false);
  assert.deepEqual(await count(),{versions:1,objects:1});
  const b=await call();assert.equal(b.receipt.first.putAttempts+b.receipt.first.insertAttempts,0);
  assert.deepEqual(await count(),{versions:1,objects:1});
  const before=await db.prepare("SELECT COUNT(*) AS n FROM nordl_archive_verification_datasets").first();assert.equal(before.n,26);
  await db.prepare("UPDATE nordl_archive_verification_runs SET verified_bytes=26").run();
  assert.equal((await call({},422)).error,"archive-receipt-index-mismatch");
  assert.deepEqual(await count(),{versions:1,objects:1});
  console.log("CF_PORT_STORAGE_NATIVE "+JSON.stringify({receiptRows:26,objectsCreated:1,versionsCreated:1,replayPutAttempts:0,replayInsertAttempts:0,missingReceiptRejected:true,mismatchedReceiptRejected:true,unapprovedRejected:true,publicPublication:false,productionWrites:0}));
 }finally{await mf.dispose();}
});
