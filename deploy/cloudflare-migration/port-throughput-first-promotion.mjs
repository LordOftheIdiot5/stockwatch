// Candidate only: no Worker entrypoint, route, scheduler or deployment configuration.
// Only the first private pointer, after separate explicit approval. No provider request.
import {retrievePortVersion,POINTER_KEY} from "./port-throughput-current.mjs";
export const FIRST=Object.freeze({contentSha:"7871e73a8743f796247a7d51558cec2f29c2362d428d5b30960db632dbe3d1d3",claimSha:"3fe098a2c0d61da436ea3a16da538e13613c6a1cd255b21df28496e5bc2aac1f",receiptSha:"819ffecaa635046f693221d1b318e64eceb3b7f490479c73f3b5f9e5cf8d0507",responseSha:"c5199484d4e04a00fb155680575eecb15f8568d30caaeab161e1c4bf8472a1cf",indexedAt:"2026-12-09T02:17:12.163Z"});
const bucketName="stockwatch-private-market-history",databaseId="9a645cce-930c-4dfa-8db9-c674d9862e3b";
const stamp=s=>typeof s==="string"&&Number.isFinite(Date.parse(s))&&new Date(s).toISOString()===s;
function gate(a,now,lineage){
 if(!a||a.scope!=="first-private-port-pointer"||a.bucket!==bucketName||a.databaseId!==databaseId||a.contentSha!==lineage.contentSha||a.claimSha!==lineage.claimSha||a.expectedGeneration!==0||a.pointerWritesAuthorized!==1||a.publicPublication!==false||a.budgetWithinPlan!==true||a.singleWriterVerified!==true||a.privateBindingsVerified!==true||a.independentRecoveryVerified!==true)throw Error("pointer-approval-required");
 if(!stamp(a.approvedAt)||!stamp(a.expiresAt)||!stamp(now)||a.approvedAt<lineage.indexedAt||a.approvedAt>now||a.expiresAt<=now||Date.parse(a.expiresAt)-Date.parse(a.approvedAt)>3600000)throw Error("pointer-approval-window");
}
async function bounded(obj,key,max){
 if(!obj||obj.key!==key||!Number.isSafeInteger(obj.size)||obj.size<1||obj.size>max||!obj.body)throw Error("invalid-object");
 const reader=obj.body.getReader(),bytes=new Uint8Array(obj.size);let n=0;
 try{for(;;){const {done,value}=await reader.read();if(done)break;if(!(value instanceof Uint8Array)||n+value.length>bytes.length)throw Error("object-bound");bytes.set(value,n);n+=value.length;}}
 finally{try{await reader.cancel();}finally{reader.releaseLock();}}
 if(n!==bytes.length)throw Error("object-size");return bytes;
}
const hash=async bytes=>Array.from(new Uint8Array(await crypto.subtle.digest("SHA-256",bytes)),b=>b.toString(16).padStart(2,"0")).join("");
const decoder=new TextDecoder("utf-8",{fatal:true}),encoder=new TextEncoder();
async function verifyPromotion(lineage,{bucket,db,approval,clock=()=>new Date().toISOString()}={}){
 gate(approval,clock(),lineage);
 const key="official-statistics/v2/worldbank-port-traffic/claims/"+lineage.contentSha+".json";
 const bytes=await bounded(await bucket.get(key),key,4096);
 if(await hash(bytes)!==lineage.claimSha)throw Error("claim-integrity");
 const claim=JSON.parse(decoder.decode(bytes));
 if(claim.scope!=="single-port-version-attempt"||claim.contentSha256!==lineage.contentSha||claim.archiveReceiptSha!==lineage.receiptSha||claim.publicPublication!==false)throw Error("claim-lineage");
 const v=await retrievePortVersion(bucket,db,lineage.contentSha);
 const i=v.index;
 if(i.first_indexed_check!==lineage.indexedAt||i.response_sha!==lineage.responseSha||i.byte_count!==9615||i.observations!==225||i.series!==15||i.through_date!=="2024-12-31")throw Error("recovery-lineage");
 if(await bucket.get(POINTER_KEY)!==null)throw Error("pointer-already-exists-review-required");
 gate(approval,clock(),lineage);
 return {schemaVersion:1,dataset:"worldbank-port-traffic",generation:1,contentSha:lineage.contentSha,previousSha:null,approvedAt:approval.approvedAt};
}
async function promote(lineage,{enabled=false,bucket,db,approval,clock=()=>new Date().toISOString()}={}){
 const result={scope:"first-private-port-pointer",publicPublication:false,providerRequests:0,d1Writes:0};
 if(enabled!==true)return {...result,status:"disabled",pointerWrites:0};
 let pointer;
 try{pointer=await verifyPromotion(lineage,{bucket,db,approval,clock});gate(approval,clock(),lineage);}
 catch{return {...result,status:"preflight-blocked-review-required",pointerWrites:0};}
 try{
  const bytes=encoder.encode(JSON.stringify(pointer));
  const put=await bucket.put(POINTER_KEY,bytes,{onlyIf:new Headers({"If-None-Match":"*"}),httpMetadata:{contentType:"application/json"},customMetadata:{publicpublication:"false"}});
  if(put===null)return {...result,status:"conflict-review-required",pointerWrites:0};
  if(put?.key!==POINTER_KEY)throw Error("put-unverified");
  const actual=await bounded(await bucket.get(POINTER_KEY),POINTER_KEY,4096);
  if(actual.length!==bytes.length||actual.some((v,i)=>v!==bytes[i]))throw Error("readback-mismatch");
  return {...result,status:"private-pointer-verified",pointerWrites:1,generation:1,contentSha:lineage.contentSha};
 }catch{return {...result,status:"interrupted-review-required",pointerWrites:"unknown"};}
}

// Separate isolated factory for synthetic test lineage; the production wrapper never accepts a lineage override.
export function isolatedPromotionFixture(lineage){const frozen=Object.freeze({...lineage});return options=>promote(frozen,options);}
export const verifyFirstPortPromotion=options=>verifyPromotion(FIRST,options);
export const promoteFirstPrivatePort=options=>promote(FIRST,options);
