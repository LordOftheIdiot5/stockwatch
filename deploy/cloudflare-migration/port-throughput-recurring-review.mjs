// Read-only recurring source-change review candidate. No scheduler, writes, or deployed entrypoint.
import {retrieveCurrentPort} from "./port-throughput-current.mjs";
import {projectPortVersion} from "./port-throughput-dashboard-projection.mjs";
import {acquirePortBytes} from "./port-throughput-acquire.mjs";
import {inspectPortArchive} from "./port-throughput-r2.mjs";
const SHA=/^[a-f0-9]{64}$/;
export async function reviewRecurringPort({enabled=false,readCurrent,fetcher,checkedAt=new Date().toISOString()}={}){
 const base={scope:"recurring-port-review-only",productionWrites:0,pointerWrites:0,publicPublication:false};
 if(enabled!==true)return {...base,status:"disabled",providerRequests:0};
 let current,baseline;
 try{
  current=await readCurrent();
  if(!current||!SHA.test(current.version?.sha||"")||current.pointer?.contentSha!==current.version.sha||!Number.isSafeInteger(current.pointer.generation)||current.pointer.generation<1||!Number.isFinite(Date.parse(checkedAt))||new Date(checkedAt).toISOString()!==checkedAt||Date.parse(current.pointer.approvedAt)>Date.parse(checkedAt)||!Number.isFinite(Date.parse(current.pointer.approvedAt)))throw Error("current-required");
  baseline=projectPortVersion(current.version);
  if(baseline.source.lastSuccessAt>checkedAt||current.pointer.approvedAt<baseline.source.lastSuccessAt)throw Error("invalid-baseline-time");
 }catch{return {...base,status:"current-unverified",providerRequests:0};}
 const context={...base,currentSha:current.version.sha,currentGeneration:current.pointer.generation,checkedAt,providerRequests:1};
 try{
  const bytes=await acquirePortBytes(fetcher,{checkedAt});
  const c=await inspectPortArchive(baseline,bytes,checkedAt);
  const r={...context,responseSha:c.responseSha256,missing:c.plan.missing,revisions:c.plan.revisions,additions:c.plan.additions};
  if(!c.bytes)return {...r,status:c.plan.decision==="capacity-review-required"?"capacity-review-required":"retain-last-good",candidateSha:null,newVersionRequired:false};
  if(c.contentSha256===current.version.sha&&c.plan.sourceChange==="unchanged")return {...r,status:"unchanged",candidateSha:c.contentSha256,newVersionRequired:false,observations:c.plan.index.observations};
  if(!SHA.test(c.contentSha256||"")||c.contentSha256===current.version.sha||!["revision-review","addition-review"].includes(c.plan.sourceChange))return {...r,status:"retain-last-good",candidateSha:null,newVersionRequired:false};
  return {...r,status:c.plan.sourceChange,candidateSha:c.contentSha256,newVersionRequired:true,observations:c.plan.index.observations};
 }catch{return {...context,status:"retain-last-good",candidateSha:null,newVersionRequired:false};}
}
export const readRecurringPortReview=({bucket,db,...options}={})=>reviewRecurringPort({...options,readCurrent:()=>retrieveCurrentPort(bucket,db)});
