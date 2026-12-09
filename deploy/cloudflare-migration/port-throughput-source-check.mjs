// Guarded first fresh source check core; production wrapper reports actual write counts.
// One explicitly approved existing scheduler minute; durable D1 claim BEFORE any provider request.
// Interrupted attempts remain claimed. Do not automatically retry. No R2/version/pointer writes.
import {FIRST} from "./port-throughput-first-promotion.mjs";
import {verifyPortArchiveSchema} from "./port-throughput-storage-schema.mjs";
import {retrieveCurrentPort} from "./port-throughput-current.mjs";
import {reviewRecurringPort} from "./port-throughput-recurring-review.mjs";
import {planPortSourceReceipt} from "./port-throughput-source-receipt.mjs";
import {readLatestPortReceipt,storePortReceiptFixture} from "./port-throughput-source-receipt-store.mjs";
const stamp=s=>typeof s==="string"&&Number.isFinite(Date.parse(s))&&new Date(s).toISOString()===s;
const DB="9a645cce-930c-4dfa-8db9-c674d9862e3b";
function gate(a,now){
 if(!a||a.scope!=="first-private-port-source-check"||a.databaseId!==DB||a.contentSha!==FIRST.contentSha||a.expectedGeneration!==1||a.providerRequestsAuthorized!==1||a.claimWritesAuthorized!==1||a.receiptWritesAuthorized!==1||a.publicPublication!==false||a.budgetWithinPlan!==true||a.privateBindingsVerified!==true||a.singleWriterVerified!==true)throw Error("approval-required");
 if(![a.scheduledAt,a.approvedAt,a.expiresAt,now].every(stamp))throw Error("invalid-time");
 const t=Date.parse(a.scheduledAt),n=Date.parse(now);
 if(t%60000||![2,17,32,47].includes(new Date(t).getUTCMinutes())||a.approvedAt>a.scheduledAt||a.approvedAt<"2026-12-09T03:02:09.288Z"||Date.parse(a.expiresAt)-Date.parse(a.approvedAt)>3600000||Date.parse(a.expiresAt)-t<120000||n<t||n-t>120000||now>=a.expiresAt)throw Error("outside-approved-window");
}
function selected(c){
 if(!c||c.pointer.generation!==1||c.pointer.previousSha!==null||c.pointer.approvedAt!=="2026-12-09T03:02:09.288Z"||c.pointer.contentSha!==FIRST.contentSha||c.version.sha!==FIRST.contentSha)throw Error("selection-unverified");
 const i=c.version.index;
 if(i.first_indexed_check!==FIRST.indexedAt||i.response_sha!==FIRST.responseSha||i.byte_count!==9615||i.observations!==225||i.series!==15||i.through_date!=="2024-12-31")throw Error("lineage-unverified");
 return c;
}
// Read-only incident diagnosis. The historical clock is used ONLY to replay the
// expired approval gate; never passed to the live execution path. No write or fetch dependency.
export async function inspectBlockedSourcePreflight({bucket,db,approvalRaw,now=new Date().toISOString()}={}){
 const base={scope:"private-source-preflight-readonly",publicPublication:false,providerRequests:0,productionWrites:0,claimWrites:0,receiptWrites:0,r2Writes:0,versionWrites:0,pointerWrites:0};
 let stage="approval-parse";
 try{
  if(typeof approvalRaw!=="string"||approvalRaw.length>8192)throw Error("approval-required");
  const a=JSON.parse(approvalRaw);
  stage="approval-validation";
  if(!a||a.scheduledAt!=="2026-12-09T23:02:00.000Z"||!stamp(now)||!stamp(a.expiresAt)||now<a.expiresAt)throw Error("expired-incident-required");
  gate(a,"2026-12-09T23:02:10.000Z");
  stage="schema-verification";
  await verifyPortArchiveSchema(db,{sourceRequired:true});
  stage="current-retrieval";
  const c=await retrieveCurrentPort(bucket,db);
  stage="selected-lineage";
  selected(c);
  stage="receipt-read";
  const prior=await readLatestPortReceipt(db,c,{now});
  stage="claim-read";
  const claim=await db.prepare("SELECT scheduled_at FROM nordl_port_check_attempts_v1 WHERE scheduled_at=?").bind(a.scheduledAt).first();
  if(prior||claim)return {...base,status:"existing-evidence-review-required",stage:"existing-evidence"};
  return {...base,status:"verified-readonly",stage:"complete"};
 }catch{return {...base,status:"diagnostic-blocked",stage};}
}

async function executeSourceCheck({enabled=false,bucket,db,approval,fetcher,clock=()=>new Date().toISOString()}={}){
 const base={scope:"isolated-first-source-check",publicPublication:false,productionWrites:0,versionWrites:0,pointerWrites:0,r2Writes:0};
 const result=(status,claimWrites=0,receiptWrites=0,providerRequests=0)=>({...base,status,claimWrites,receiptWrites,providerRequests});
 if(enabled!==true)return result("disabled");
 let c,prior,claimedAt,preflightStage="approval-validation";
 try{
  gate(approval,clock());
  preflightStage="schema-verification";
  await verifyPortArchiveSchema(db,{sourceRequired:true});
  preflightStage="current-retrieval";
  c=await retrieveCurrentPort(bucket,db);
  preflightStage="selected-lineage";
  c=selected(c);
  preflightStage="receipt-read";
  prior=await readLatestPortReceipt(db,c,{now:clock()});
  if(prior&&prior.checkedAt>=approval.scheduledAt)return result("already-verified-or-newer");
  preflightStage="approval-revalidation";
  claimedAt=clock();gate(approval,claimedAt);
 }catch{return {...result("preflight-blocked"),preflightStage};}
 try{
  const x=await db.prepare("INSERT INTO nordl_port_check_attempts_v1 (scheduled_at,content_sha,generation,claimed_at) VALUES (?,?,?,?) ON CONFLICT(scheduled_at) DO NOTHING").bind(approval.scheduledAt,FIRST.contentSha,1,claimedAt).run();
  if(x?.success!==true||![0,1].includes(x?.meta?.changes))throw Error("claim-write-unverified");
  if(x.meta.changes===0)return result("already-claimed");
  const claim=await db.prepare("SELECT scheduled_at,content_sha,generation,claimed_at FROM nordl_port_check_attempts_v1 WHERE scheduled_at=?").bind(approval.scheduledAt).first();
  if(claim?.scheduled_at!==approval.scheduledAt||claim.content_sha!==FIRST.contentSha||claim.generation!==1||claim.claimed_at!==claimedAt)throw Error("claim-readback-unverified");
 }catch{return result("claim-interrupted-review-required","unknown",0,0);}
 let requests=0,receiptStarted=false;
 try{
  const checkedAt=clock();gate(approval,checkedAt);
  const review=await reviewRecurringPort({enabled:true,checkedAt,readCurrent:async()=>c,fetcher:(...args)=>{if(requests!==0)throw Error("provider-request-budget");requests++;return fetcher(...args);}});
  if(review.status!=="unchanged")return {...result(review.status,1,0,requests),newVersionRequired:review.newVersionRequired===true};
  if(requests!==1)throw Error("source-request-unverified");
  // Recheck current selection after the network request. Receipt cannot refresh another generation.
  const current=selected(await retrieveCurrentPort(bucket,db));
  const completedAt=clock();gate(approval,completedAt);
  const r=planPortSourceReceipt(review,current,{completedAt,after:prior?.checkedAt??null});
  receiptStarted=true;
  const stored=await storePortReceiptFixture(db,current,r,{now:clock()});
  if(stored.status!=="stored"||stored.receiptWrites!==1)throw Error("receipt-store-review-required");
  return {...result("unchanged-verified",1,1,requests),checkedAt:r.checkedAt,responseSha:r.responseSha,observations:r.observations,series:r.series};
 }catch{return result("interrupted-review-required",1,receiptStarted?"unknown":0,requests);}
}

// Explicit wrappers: isolated accounting must never be confused with production accounting.
export const executePortSourceCheckFixture=options=>executeSourceCheck(options);
export async function executeFirstPortSourceCheck(options){
 const r=await executeSourceCheck(options);
 const productionWrites=Number.isInteger(r.claimWrites)&&Number.isInteger(r.receiptWrites)?r.claimWrites+r.receiptWrites:"unknown";
 return {...r,scope:"first-private-port-source-check",productionWrites};
}
