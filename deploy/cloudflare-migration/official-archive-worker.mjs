// Private RPC only. Production configuration deliberately disables canary writes.
import {WorkerEntrypoint} from "cloudflare:workers";
import snapshot from "../../data/shipping-ports.json";
import {executePortStorageCanary,inspectPortStorageReadiness,writeGate} from "./port-throughput-storage-executor.mjs";
import {claimPortOnce} from "./port-throughput-one-shot.mjs";
import {validateCanaryApproval,TARGET} from "./port-throughput-canary-preflight.mjs";
import {promoteFirstPrivatePort} from "./port-throughput-first-promotion.mjs";
import {readSelectedPortProjection} from "./port-throughput-selected-read.mjs";
import {executeFirstPortSourceCheck,inspectBlockedSourcePreflight} from "./port-throughput-source-check.mjs";
const DIGEST="7871e73a8743f796247a7d51558cec2f29c2362d428d5b30960db632dbe3d1d3";
export default class OfficialArchive extends WorkerEntrypoint {
 async fetch(){return new Response("Not found",{status:404,headers:{"cache-control":"no-store"}});}
 async storageStatus(){
  // Existing private, read-only RPC. Diagnostics are explicitly opted in, only when
  // all four ordinary archive capabilities are disabled. Never call live execution.
  let diagnostic;
  if(this.env.PORT_SOURCE_DIAGNOSTIC_ENABLED==="1"&&["PORT_CANARY_ENABLED","PORT_FIRST_POINTER_ENABLED","PORT_RESEARCH_READ_ENABLED","PORT_SOURCE_CHECK_ENABLED"].every(k=>this.env[k]==="0")){
   diagnostic=await inspectBlockedSourcePreflight({bucket:this.env.ARCHIVE,db:this.env.INDEX,approvalRaw:this.env.PORT_SOURCE_CHECK_APPROVAL});
   console.log("CF_M05_SOURCE_READONLY_DIAGNOSTIC",JSON.stringify(diagnostic));
  }
  try{
   const result=await inspectPortStorageReadiness(this.env.ARCHIVE,this.env.INDEX);
   return {...result,scope:"private-official-archive-readiness",canaryEnabled:this.env.PORT_CANARY_ENABLED==="1",publicPublication:false,...(diagnostic?{diagnostic}:{})};
  }catch{return {scope:"private-official-archive-readiness",status:"verification-failed",storageWrites:0,publicPublication:false,...(diagnostic?{diagnostic}:{})};}
 }
 async promoteFirstPortPointer(){
  const base={scope:"first-private-port-pointer",publicPublication:false,providerRequests:0,d1Writes:0,pointerWrites:0};
  if(this.env.PORT_FIRST_POINTER_ENABLED!=="1"||this.env.PORT_CANARY_ENABLED!=="0")return {...base,status:"disabled"};
  let approval;
  try{const raw=this.env.PORT_FIRST_POINTER_APPROVAL;if(typeof raw!=="string"||raw.length>8192)throw Error("approval-required");approval=JSON.parse(raw);}
  catch{return {...base,status:"preflight-blocked-review-required"};}
  return promoteFirstPrivatePort({enabled:true,bucket:this.env.ARCHIVE,db:this.env.INDEX,approval});
 }
 async runFirstPortSourceCheck(){
  const base={scope:"first-private-port-source-check",publicPublication:false,productionWrites:0,versionWrites:0,pointerWrites:0,r2Writes:0,claimWrites:0,receiptWrites:0,providerRequests:0};
  if(this.env.PORT_SOURCE_DIAGNOSTIC_ENABLED==="1"||this.env.PORT_SOURCE_CHECK_ENABLED!=="1"||this.env.PORT_CANARY_ENABLED!=="0"||this.env.PORT_FIRST_POINTER_ENABLED!=="0"||this.env.PORT_RESEARCH_READ_ENABLED!=="0")return {...base,status:"disabled"};
  let approval;
  try{const raw=this.env.PORT_SOURCE_CHECK_APPROVAL;if(typeof raw!=="string"||raw.length>8192)throw Error("approval-required");approval=JSON.parse(raw);}
  catch{console.log("CF_M05_SOURCE_PREFLIGHT",JSON.stringify({stage:"approval-parse",status:"preflight-blocked",providerRequests:0,productionWrites:0}));return {...base,status:"preflight-blocked",preflightStage:"approval-parse"};}
  const result=await executeFirstPortSourceCheck({enabled:true,bucket:this.env.ARCHIVE,db:this.env.INDEX,approval,fetcher:(url,init)=>fetch(url,init)});
  if(result.status==="preflight-blocked")console.log("CF_M05_SOURCE_PREFLIGHT",JSON.stringify({stage:result.preflightStage,status:result.status,providerRequests:0,productionWrites:0}));
  return result;
 }
 async runPortCanary(){return {status:"legacy-method-disabled",storageWrites:0,publicPublication:false};}
 async runPortCanaryOnce(){
  // No input parameters are trusted. Only deployment-owned settings and approval.
  if(this.env.PORT_CANARY_ENABLED!=="1")return {status:"disabled",storageWrites:0,publicPublication:false};
  try{
   const raw=this.env.PORT_CANARY_APPROVAL;
   if(typeof raw!=="string"||raw.length>8192)throw Error("approval-required");
   const {approval,writeApproval}=JSON.parse(raw);
   const now=new Date().toISOString();
   validateCanaryApproval(approval,now);
   writeGate(approval,writeApproval,now);
   if(writeApproval.oneShotClaimAuthorized!==true)throw Error("claim-approval-required");
   if(approval.contentSha256!==DIGEST||writeApproval?.contentSha256!==DIGEST||writeApproval?.databaseId!==TARGET.databaseId)throw Error("digest-approval-required");
   const ready=await inspectPortStorageReadiness(this.env.ARCHIVE,this.env.INDEX,now);
   if(ready.status!=="readiness-verified"||ready.receiptSha!==approval.archiveReceiptSha||ready.receiptCheckedAt!==approval.archiveReceiptCheckedAt)throw Error("latest-verified-receipt-required");
   const existing=await this.env.INDEX.prepare("SELECT content_sha FROM nordl_port_archive_versions_v2 WHERE content_sha=? LIMIT 1").bind(DIGEST).first();
   if(existing)return {status:"already-indexed-review-required",storageWrites:0,publicPublication:false};
   return await claimPortOnce(this.env.ARCHIVE,approval,writeApproval,()=>new Date().toISOString(),writeGate,()=>executePortStorageCanary({bucket:this.env.ARCHIVE,db:this.env.INDEX,snapshot,fetcher:(url,init)=>fetch(url,init),approval,writeApproval}));
  }catch{
   // An exception after R2 put or D1 insert can leave a valid partial commit.
   // Never claim zero writes here, automatically retry or expose raw errors.
   return {status:"blocked-or-interrupted-review-required",storageWrites:"unknown",publicPublication:false};
  }
 }
}

// Named service binding only. The public-facing caller must bind this export, never default.
export class PortResearchReader extends WorkerEntrypoint {
 async fetch(){return new Response("Not found",{status:404,headers:{"cache-control":"no-store"}});}
 async readPortProjection(){
  return readSelectedPortProjection({enabled:this.env.PORT_RESEARCH_READ_ENABLED==="1"&&this.env.PORT_CANARY_ENABLED==="0"&&this.env.PORT_FIRST_POINTER_ENABLED==="0",bucket:this.env.ARCHIVE,db:this.env.INDEX});
 }
}
