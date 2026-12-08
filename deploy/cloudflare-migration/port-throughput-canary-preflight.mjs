// CF-M04 preflight, review only. Not a Worker entrypoint, storage writer, or auth boundary.
// The caller must be trusted; operator attestations are not independently verified cloud telemetry.
import {acquirePortBytes} from "./port-throughput-acquire.mjs";
import {inspectPortArchive} from "./port-throughput-r2.mjs";
import {portYear} from "./port-throughput-year.mjs";
export const TARGET=Object.freeze({bucket:"stockwatch-private-market-history",database:"nordl-private-research-index",databaseId:"9a645cce-930c-4dfa-8db9-c674d9862e3b"});
const sha=/^[a-f0-9]{64}$/;
function time(s){
  if(typeof s!=="string"||!Number.isFinite(Date.parse(s))||new Date(s).toISOString()!==s)throw Error("invalid-time");
  return Date.parse(s);
}
export function validateCanaryApproval(approval,checkedAt){
  const at=time(checkedAt);
  if(portYear(checkedAt)!==2026)throw Error("fresh-cross-collector-parity-required");
  if(!approval||approval.scope!=="single-port-version-preflight"||approval.bucket!==TARGET.bucket||approval.database!==TARGET.database||approval.databaseId!==TARGET.databaseId)throw Error("target-review-required");
  if(!sha.test(approval.contentSha256||""))throw Error("approved-digest-required");
  const reviewed=time(approval.budgetReviewedAt), expires=time(approval.expiresAt);
  if(reviewed>at||at-reviewed>3600000||expires<=at||expires-reviewed>3600000)throw Error("approval-window");
  if(approval.budgetWithinPlan!==true||approval.privateBucketVerified!==true||approval.retentionVerified!==true||approval.singleWriterVerified!==true)throw Error("operator-preflight-required");
  // Require explicit post-migration compatibility evidence, not the old pre-expansion run.
  const migrated=Date.parse("2026-12-08T19:42:00.000Z");
  const receiptTime=time(approval.archiveReceiptCheckedAt);
  if(receiptTime<=migrated||receiptTime>at||at-receiptTime>86400000||!sha.test(approval.archiveReceiptSha||""))throw Error("expanded-archive-receipt-required");
  return true;
}
// Offline baseline preparation: reconstructed data is never called a source response.
export async function proposePortCanary(snapshot){
  const rows=snapshot.series.flatMap(s=>s.history.map(p=>({indicator:{id:"IS.SHP.GOOD.TU"},countryiso3code:s.countryCode,date:p.date.slice(0,4),value:p.value})));
  const bytes=new TextEncoder().encode(JSON.stringify([{pages:1},rows]));
  const candidate=await inspectPortArchive(snapshot,bytes,"2026-12-08T00:00:00.000Z");
  if(candidate.plan.sourceChange!=="unchanged"||!candidate.bytes)throw Error("invalid-baseline");
  return {scope:"reconstructed-baseline-not-source-evidence",contentSha256:candidate.contentSha256,objectKey:candidate.objectKey,bytes:candidate.bytes.byteLength,observations:candidate.plan.index.observations,series:candidate.plan.index.series,throughDate:candidate.plan.index.throughDate,storageWrites:0,publicationAllowed:false};
}
// Single bounded GET. Never store the raw response or accept a changed/partial candidate.
// Even a matching candidate is NOT authorization to perform a write.
export async function preparePortCanary(snapshot,fetcher,approval,{checkedAt=new Date().toISOString(),clock=()=>new Date().toISOString()}={}){
  validateCanaryApproval(approval,checkedAt);
  if(Math.abs(time(clock())-time(checkedAt))>5000)throw Error("stale-check-time");
  const baseline=await proposePortCanary(snapshot);
  if(baseline.contentSha256!==approval.contentSha256)throw Error("baseline-digest-mismatch");
  const bytes=await acquirePortBytes(fetcher,{checkedAt});
  const candidate=await inspectPortArchive(snapshot,bytes,checkedAt);
  const finished=clock();
  validateCanaryApproval(approval,finished);
  if(time(finished)<time(checkedAt)||time(finished)-time(checkedAt)>40000)throw Error("source-check-window");
  if(candidate.plan.sourceChange!=="unchanged"||!candidate.bytes||candidate.contentSha256!==approval.contentSha256)throw Error("source-change-review-required");
  return {candidate,receipt:{scope:"single-port-version-preflight-only",status:"matching-candidate-review",checkedAt,finishedAt:finished,contentSha256:candidate.contentSha256,responseSha256:candidate.responseSha256,objectKey:candidate.objectKey,bytes:candidate.bytes.byteLength,observations:candidate.plan.index.observations,series:candidate.plan.index.series,throughDate:candidate.plan.index.throughDate,approvalEvidence:"operator-attested-not-independently-verified",productionStorageAuthorized:false,storageWrites:0,publicationAllowed:false}};
}
export async function reviewPortCanary(...args){return (await preparePortCanary(...args)).receipt;}
