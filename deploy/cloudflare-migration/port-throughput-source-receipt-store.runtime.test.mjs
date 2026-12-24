import test from "node:test";
import assert from "node:assert/strict";
import {readFileSync} from "node:fs";
import {Miniflare,convertV4MiniflareOptions} from "miniflare";
import {storePortReceiptFixture,readLatestPortReceipt} from "./port-throughput-source-receipt-store.mjs";
const schema=readFileSync(new URL("port-throughput-source-receipt-fixture.sql",import.meta.url),"utf8");
const sha="a".repeat(64),stamp="2026-12-09T02:17:12.163Z",now="2026-12-09T16:00:00.000Z";
const c={pointer:{generation:1,contentSha:sha,approvedAt:"2026-12-09T03:02:09.288Z"},version:{sha,index:{first_indexed_check:stamp,observations:225,series:15}}};
const receipt=(minute,responseSha="b".repeat(64))=>({schemaVersion:1,dataset:"worldbank-port-traffic",status:"unchanged-verified",generation:1,contentSha:sha,responseSha,checkedAt:"2026-12-09T15:"+minute+":00.000Z",completedAt:"2026-12-09T15:"+minute+":10.000Z",observations:225,series:15});
test("native D1 append-only checks: concurrent deduplication, latest exact lookup, stale rejection and unchanged version",async()=>{
 const mf=new Miniflare(convertV4MiniflareOptions({modules:true,script:"export default {fetch(){return new Response('ok')}}",compatibilityDate:"2026-11-20",d1Databases:{INDEX:"isolated-source-receipts"}}));
 try{
 const db=await mf.getD1Database("INDEX");await db.prepare(schema.replace(/^--.*$/gm,"").trim()).run();
 const opts={now},store=r=>storePortReceiptFixture(db,c,r,opts);
 assert.equal(await readLatestPortReceipt(db,c,opts),null);
 const a=receipt("00"),race=await Promise.all([store(a),store(a),store(a)]);
 assert.equal(race.reduce((n,r)=>n+r.receiptWrites,0),1);
 assert.deepEqual(await readLatestPortReceipt(db,c,opts),a);
 await assert.rejects(store(receipt("00","c".repeat(64))),/receipt-conflict/);
 const b=receipt("01");assert.equal((await store(b)).receiptWrites,1);
 assert.equal((await store(a)).receiptWrites,0);
 assert.equal((await store(a)).status,"stale");
 assert.deepEqual(await readLatestPortReceipt(db,c,opts),b);
 assert.equal((await db.prepare("SELECT COUNT(*) AS n FROM nordl_port_source_checks_v1").first()).n,2);
 const other={...c,pointer:{...c.pointer,generation:2}};assert.equal(await readLatestPortReceipt(db,other,opts),null);
 await assert.rejects(store({...b,generation:2}),/receipt-lineage/);
 const plan=await db.prepare("EXPLAIN QUERY PLAN SELECT content_sha,generation,checked_at,receipt_json FROM nordl_port_source_checks_v1 WHERE content_sha=? AND generation=? ORDER BY checked_at DESC LIMIT 1").bind(sha,1).all();
 assert.ok(plan.results.some(r=>/SEARCH.*INDEX/i.test(r.detail)));
 console.log("CF_PORT_RECEIPT_NATIVE "+JSON.stringify({isolated:true,receiptRows:2,duplicateWrites:0,staleWrites:0,indexedLookup:true,versionWrites:0,pointerWrites:0,productionWrites:0}));
 }finally{await mf.dispose();}
});
