// Offline receipt planning and validation. No production writer, binding, scheduler or publication.
// A verified check attests to unchanged canonical content; it is not a new historical version.
const SHA=/^[a-f0-9]{64}$/;
const timestamp=s=>typeof s==="string"&&Number.isFinite(Date.parse(s))&&new Date(s).toISOString()===s;
const keys="checkedAt,completedAt,contentSha,dataset,generation,observations,responseSha,schemaVersion,series,status";
const MAX=2048;
function currentContract(c){
 if(!c||!SHA.test(c.version?.sha||"")||c.pointer?.contentSha!==c.version.sha||!Number.isSafeInteger(c.pointer.generation)||c.pointer.generation<1||!timestamp(c.pointer.approvedAt)||!timestamp(c.version.index?.first_indexed_check)||c.pointer.approvedAt<c.version.index.first_indexed_check||!Number.isSafeInteger(c.version.index.observations)||c.version.index.observations<1||c.version.index.observations>330||!Number.isSafeInteger(c.version.index.series)||c.version.index.series<5||c.version.index.series>15)throw Error("verified-current-required");
}
export function validatePortSourceReceipt(r,c,{now=new Date().toISOString(),after=null}={}){
 currentContract(c);
 if(!r||Object.keys(r).sort().join(",")!==keys||r.schemaVersion!==1||r.dataset!=="worldbank-port-traffic"||r.status!=="unchanged-verified"||r.contentSha!==c.version.sha||r.generation!==c.pointer.generation||r.observations!==c.version.index.observations||r.series!==c.version.index.series||!SHA.test(r.responseSha||""))throw Error("receipt-lineage");
 if(!timestamp(now)||!timestamp(r.checkedAt)||!timestamp(r.completedAt)||r.checkedAt<c.pointer.approvedAt||r.checkedAt<=c.version.index.first_indexed_check||r.completedAt<r.checkedAt||Date.parse(r.completedAt)-Date.parse(r.checkedAt)>120000||r.completedAt>now||(after!==null&&(!timestamp(after)||r.checkedAt<=after)))throw Error("receipt-time");
 return r;
}
export function planPortSourceReceipt(review,c,{completedAt,now=completedAt,after=null}={}){
 currentContract(c);
 if(review?.scope!=="recurring-port-review-only"||review.status!=="unchanged"||review.currentSha!==c.version.sha||review.currentGeneration!==c.pointer.generation||review.candidateSha!==c.version.sha||review.observations!==c.version.index.observations||review.providerRequests!==1||review.productionWrites!==0||review.pointerWrites!==0||review.publicPublication!==false||review.newVersionRequired!==false||review.missing!==0||review.revisions!==0||review.additions!==0)throw Error("unchanged-source-review-required");
 const r={schemaVersion:1,dataset:"worldbank-port-traffic",status:"unchanged-verified",generation:c.pointer.generation,contentSha:c.version.sha,responseSha:review.responseSha,checkedAt:review.checkedAt,completedAt,observations:c.version.index.observations,series:c.version.index.series};
 return validatePortSourceReceipt(r,c,{now,after});
}
export function portReceiptKey(r){
 if(!SHA.test(r?.contentSha||"")||!Number.isSafeInteger(r.generation)||r.generation<1||!timestamp(r.checkedAt))throw Error("receipt-key");
 return "official-statistics/v2/worldbank-port-traffic/checks/"+r.generation+"/"+r.contentSha+"/"+r.checkedAt.replace(/[:.]/g,"-")+".json";
}
export function encodePortSourceReceipt(r,c,options){
 validatePortSourceReceipt(r,c,options);const bytes=new TextEncoder().encode(JSON.stringify(r));if(bytes.length>MAX)throw Error("receipt-size");return bytes;
}
export function decodePortSourceReceipt(bytes,c,options){
 if(!(bytes instanceof Uint8Array)||!bytes.length||bytes.length>MAX)throw Error("receipt-size");
 return validatePortSourceReceipt(JSON.parse(new TextDecoder("utf-8",{fatal:true}).decode(bytes)),c,options);
}
// Only trusted receipt readback may enter this function; this is not storage verification.
// Preserve immutable acquisition/observation timestamps; separate verification timestamp.
export function annotatePortSourceCheck(data,receipt,c,options){
 const r=validatePortSourceReceipt(receipt,c,options);
 if(data?.source?.status!=="ok"||data.source.lastSuccessAt!==c.version.index.first_indexed_check||data.source.observations!==r.observations||data.source.series!==r.series)throw Error("projection-lineage");
 return {...data,source:{...data.source,lastVerifiedAt:r.checkedAt},notice:data.notice+" Source rechecked unchanged "+r.checkedAt+"."};
}
