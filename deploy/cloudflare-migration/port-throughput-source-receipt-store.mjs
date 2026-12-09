// Isolated candidate: separate append-only verification receipts in existing D1.
// Only verified current lineage and internally validated review receipt may be passed.
// No production entrypoint, schema mutation, source fetch, pointer or version write.
import {validatePortSourceReceipt,encodePortSourceReceipt,decodePortSourceReceipt} from "./port-throughput-source-receipt.mjs";
const TABLE="nordl_port_source_checks_v1";
const cols="content_sha,generation,checked_at,receipt_json";
const exact="SELECT "+cols+" FROM "+TABLE+" WHERE content_sha=? AND generation=? AND checked_at=?";
const latest="SELECT "+cols+" FROM "+TABLE+" WHERE content_sha=? AND generation=? ORDER BY checked_at DESC LIMIT 1";
function identity(c){
 const sha=c?.version?.sha,g=c?.pointer?.generation;
 if(typeof sha!=="string"||! /^[a-f0-9]{64}$/.test(sha)||c.pointer.contentSha!==sha||!Number.isSafeInteger(g)||g<1)throw Error("verified-current-required");
 return [sha,g];
}
function decode(row,c,options){
 if(!row)return null;
 const [sha,g]=identity(c);
 if(row.content_sha!==sha||row.generation!==g||typeof row.receipt_json!=="string"||row.receipt_json.length>2048)throw Error("receipt-row-lineage");
 const r=decodePortSourceReceipt(new TextEncoder().encode(row.receipt_json),c,options);
 if(r.checkedAt!==row.checked_at)throw Error("receipt-row-time");
 return r;
}
export async function readLatestPortReceipt(db,c,options={}){
 return decode(await db.prepare(latest).bind(...identity(c)).first(),c,options);
}
export async function storePortReceiptFixture(db,c,r,options={}){
 validatePortSourceReceipt(r,c,options);
 const [sha,g]=identity(c),raw=new TextDecoder().decode(encodePortSourceReceipt(r,c,options));
 const base={scope:"isolated-source-receipt-store",productionWrites:0,versionWrites:0,pointerWrites:0};
 const prior=await readLatestPortReceipt(db,c,options);
 if(prior&&prior.checkedAt>r.checkedAt)return {...base,status:"stale",receiptWrites:0};
 // Atomic monotonic insert: never overwrite or accept a timestamp older than a concurrently committed check.
 const q="INSERT INTO "+TABLE+" ("+cols+") SELECT ?,?,?,? WHERE NOT EXISTS (SELECT 1 FROM "+TABLE+" WHERE content_sha=? AND generation=? AND checked_at>=?) ON CONFLICT(content_sha,generation,checked_at) DO NOTHING";
 const result=await db.prepare(q).bind(sha,g,r.checkedAt,raw,sha,g,r.checkedAt).run();
 const n=result?.meta?.changes;
 if(result?.success!==true||![0,1].includes(n))throw Error("receipt-write-unverified");
 const row=await db.prepare(exact).bind(sha,g,r.checkedAt).first();
 if(!row){
  if(n!==0)throw Error("receipt-readback-missing");
  const newer=await readLatestPortReceipt(db,c,options);
  if(!newer||newer.checkedAt<=r.checkedAt)throw Error("receipt-race-unverified");
  return {...base,status:"stale",receiptWrites:0};
 }
 const stored=decode(row,c,options);
 if(Object.keys(r).some(k=>stored[k]!==r[k]))throw Error("receipt-conflict");
 return {...base,status:n===1?"stored":"already-stored",receiptWrites:n,receipt:stored};
}
