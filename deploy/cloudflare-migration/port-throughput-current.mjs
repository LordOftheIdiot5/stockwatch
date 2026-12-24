// Isolated review fixture: no deployed routes, production bindings or owner authorization.
import {normalizePortRows} from "./port-throughput-replay.mjs";
import {objectKeyForDigest} from "./port-throughput-archive-plan.mjs";
import {portYear,PORT_MAX_OBSERVATIONS} from "./port-throughput-year.mjs";
const DATASET="worldbank-port-traffic", SOURCE="https://data.worldbank.org/indicator/IS.SHP.GOOD.TU", LICENSE="CC BY 4.0 — World Bank WDI / UNCTAD-origin indicator; attribution required";
export const POINTER_KEY="official-statistics/v2/worldbank-port-traffic/current.json";
const SHA=/^[0-9a-f]{64}$/;
const stamp=s=>typeof s==="string"&&Number.isFinite(Date.parse(s))&&new Date(s).toISOString()===s;
const encoder=new TextEncoder(), decoder=new TextDecoder("utf-8",{fatal:true});
async function digest(bytes){return Array.from(new Uint8Array(await crypto.subtle.digest("SHA-256",bytes)),x=>x.toString(16).padStart(2,"0")).join("");}
async function bounded(obj,key,max){
  if(!obj||obj.key!==key||!Number.isInteger(obj.size)||obj.size<1||obj.size>max||!obj.body)throw Error("object-metadata");
  const bytes=new Uint8Array(obj.size), reader=obj.body.getReader();let n=0;
  try{for(;;){const {done,value}=await reader.read();if(done)break;if(!(value instanceof Uint8Array)||n+value.length>bytes.length)throw Error("object-size");bytes.set(value,n);n+=value.length;}}
  finally{try{await reader.cancel();}finally{reader.releaseLock();}}
  if(n!==bytes.length)throw Error("object-size");
  return bytes;
}
function validatedContent(text,row){
  const doc=JSON.parse(text);
  const maxYear=portYear(row.first_indexed_check);
  if(!Array.isArray(doc.series)||doc.series.length<5||doc.series.length>15)throw Error("archive-series");
  const rows=[];
  for(const s of doc.series){
    if(!Array.isArray(s.history)||s.history.length<1||s.history.length>maxYear-2005+1)throw Error("archive-series");
    for(const p of s.history){
      if(typeof p.date!=="string"||!/^\d{4}-12-31$/.test(p.date)||typeof p.value!=="number"||!Number.isFinite(p.value)||p.value<=0)throw Error("archive-point");
      rows.push({indicator:{id:"IS.SHP.GOOD.TU"},countryiso3code:s.code,date:p.date.slice(0,4),value:p.value});
    }
  }
  if(rows.length>PORT_MAX_OBSERVATIONS)throw Error("archive-capacity");
  const normalized=normalizePortRows([{pages:1},rows],maxYear).sort((a,b)=>a.code.localeCompare(b.code));
  const canonical={schemaVersion:2,dataset:DATASET,provider:"World Bank WDI (source: UNCTAD)",indicator:"IS.SHP.GOOD.TU",sourceUrl:SOURCE,license:LICENSE,licenseUrl:"https://www.worldbank.org/ext/en/legal/terms-conditions/datasets",unit:"TEU",frequency:"annual",isActualRate:false,isBalticBenchmark:false,series:normalized};
  if(JSON.stringify(canonical)!==text)throw Error("archive-contract");
  const through=rows.map(r=>r.date+"-12-31").sort().at(-1);
  if(row.observations!==rows.length||row.series!==normalized.length||row.through_date!==through)throw Error("archive-index-count");
  return canonical;
}
// Exact digest lookup; no bucket listing or full database scan.
export async function retrievePortVersion(bucket,db,sha){
  if(typeof sha!=="string"||!SHA.test(sha))throw Error("invalid-version");
  const key=objectKeyForDigest(sha);
  const row=await db.prepare("SELECT content_sha,object_key,dataset,byte_count,observations,series,through_date,first_indexed_check,response_sha,source_url,license FROM nordl_port_archive_versions_v2 WHERE content_sha=?").bind(sha).first();
  if(!row||row.content_sha!==sha||row.object_key!==key||row.dataset!==DATASET||row.source_url!==SOURCE||row.license!==LICENSE||!stamp(row.first_indexed_check)||!SHA.test(row.response_sha||""))throw Error("version-index-invalid");
  const bytes=await bounded(await bucket.get(key),key,1500000);
  if(bytes.length!==row.byte_count||await digest(bytes)!==sha)throw Error("version-object-digest");
  const doc=validatedContent(decoder.decode(bytes),row);
  return {sha,index:row,doc};
}
function validPointer(p){
  if(!p||Object.keys(p).sort().join(",")!=="approvedAt,contentSha,dataset,generation,previousSha,schemaVersion"||p.schemaVersion!==1||p.dataset!==DATASET||!Number.isSafeInteger(p.generation)||p.generation<1||!SHA.test(p.contentSha||"")||!stamp(p.approvedAt)||(p.generation===1?p.previousSha!==null:(!SHA.test(p.previousSha||"")||p.previousSha===p.contentSha)))throw Error("pointer-invalid");
}
async function readPointer(bucket){
  const obj=await bucket.get(POINTER_KEY);
  if(obj===null)return null;
  if(typeof obj.httpEtag!=="string"||!/^"[^"\r\n]+"$/.test(obj.httpEtag))throw Error("pointer-etag");
  const pointer=JSON.parse(decoder.decode(await bounded(obj,POINTER_KEY,4096)));validPointer(pointer);
  return {pointer,etag:obj.httpEtag};
}
export async function retrieveCurrentPort(bucket,db){
  const p=await readPointer(bucket);
  if(!p)return null;
  return {pointer:p.pointer,version:await retrievePortVersion(bucket,db,p.pointer.contentSha)};
}
function pointMap(doc){return new Map(doc.series.flatMap(s=>s.history.map(p=>[s.code+":"+p.date,p.value])));}
export function compareCoverage(prior,next){
  const a=pointMap(prior),b=pointMap(next);
  return {missing:[...a.keys()].filter(k=>!b.has(k)).length,revisions:[...a].filter(([k,v])=>b.has(k)&&b.get(k)!==v).length,additions:[...b.keys()].filter(k=>!a.has(k)).length};
}
// Fixture approvals are synthetic. Never wire this function to a public endpoint.
export async function promotePortFixture(bucket,db,{candidateSha,expectedCurrent,approvedAt}={}){
  if(!SHA.test(candidateSha||"")||!stamp(approvedAt)||!(expectedCurrent===null||(expectedCurrent&&Number.isSafeInteger(expectedCurrent.generation)&&expectedCurrent.generation>=1&&SHA.test(expectedCurrent.contentSha||""))))throw Error("invalid-fixture-approval");
  const prior=await readPointer(bucket);
  const result={scope:"isolated-current-pointer-fixture-only",productionWrites:0,publicPublication:false,pointerPutAttempts:0};
  if(prior?(expectedCurrent===null||prior.pointer.generation!==expectedCurrent.generation||prior.pointer.contentSha!==expectedCurrent.contentSha):expectedCurrent!==null)return {...result,status:"conflict"};
  const candidate=await retrievePortVersion(bucket,db,candidateSha);
  if(candidate.index.first_indexed_check>approvedAt)throw Error("approval-before-index");
  if(prior){
    const previous=await retrievePortVersion(bucket,db,prior.pointer.contentSha);
    if(prior.pointer.contentSha===candidateSha)return {...result,status:"already-current",pointer:prior.pointer};
    if(approvedAt<=prior.pointer.approvedAt||candidate.index.first_indexed_check<previous.index.first_indexed_check)throw Error("nonmonotonic-promotion");
    if(compareCoverage(previous.doc,candidate.doc).missing)throw Error("missing-current-observations");
  }
  const pointer={schemaVersion:1,dataset:DATASET,generation:prior?prior.pointer.generation+1:1,contentSha:candidateSha,previousSha:prior?prior.pointer.contentSha:null,approvedAt};
  validPointer(pointer);
  const put=await bucket.put(POINTER_KEY,encoder.encode(JSON.stringify(pointer)),{onlyIf:new Headers(prior?{"If-Match":prior.etag}:{"If-None-Match":"*"}),httpMetadata:{contentType:"application/json"},customMetadata:{publicpublication:"false"}});
  if(put===null)return {...result,status:"conflict",pointerPutAttempts:1};
  const verified=await readPointer(bucket);
  if(!verified||JSON.stringify(verified.pointer)!==JSON.stringify(pointer))throw Error("pointer-readback-changed");
  return {...result,status:"promoted",pointerPutAttempts:1,pointerReadbackVerified:true,pointer};
}
