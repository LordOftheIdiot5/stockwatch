// Offline-only reader; no route or production binding configured. Verified read uses exact pointer and immutable index/object retrieval.
import {retrieveCurrentPort} from "./port-throughput-current.mjs";
import {projectPortVersion} from "./port-throughput-dashboard-projection.mjs";
export async function resolvePortDashboard({enabled=false,readCurrent,fallback,now=Date.now()}={}){
 if(!Number.isFinite(now)||fallback?.source?.status!=="ok"||!Array.isArray(fallback.series)||!fallback.series.length||!Number.isFinite(Date.parse(fallback.source.lastSuccessAt))||Date.parse(fallback.source.lastSuccessAt)>now)throw Error("trusted-fallback-required");
 const prior=new Set();
 for(const s of fallback.series){
  if(!s||typeof s.countryCode!=="string"||!Array.isArray(s.history)||!s.history.length)throw Error("trusted-fallback-required");
  for(const p of s.history){
   const key=s.countryCode+":"+p.date;
   if(typeof p.date!=="string"||typeof p.value!=="number"||!Number.isFinite(p.value)||p.value<=0||prior.has(key))throw Error("trusted-fallback-required");
   prior.add(key);
  }
 }
 if(prior.size!==fallback.source.observations||fallback.series.length!==fallback.source.series)throw Error("trusted-fallback-required");
 const old=reason=>{
  const data=JSON.parse(JSON.stringify(fallback));
  data.source.status="fallback";
  data.source.note="Retained static observations; no fresh source check established by this read.";
  data.notice+=" Last-known-good snapshot, last successful acquisition "+data.source.lastSuccessAt+".";
  return {mode:"static-fallback",reason,data,storageWrites:0};
 };
 if(enabled!==true)return old("archive-read-disabled");
 try{
  const current=await readCurrent();
  if(!current)return old("current-pointer-missing");
  const {pointer,version}=current;
  if(pointer?.contentSha!==version?.sha||!Number.isSafeInteger(pointer.generation)||pointer.generation<1||!Number.isFinite(Date.parse(pointer.approvedAt))||Date.parse(pointer.approvedAt)>now||Date.parse(pointer.approvedAt)<Date.parse(version.index.first_indexed_check))return old("pointer-time-or-version-invalid");
  const data=projectPortVersion(version);
  if(Date.parse(data.source.lastSuccessAt)>now||Date.parse(data.source.lastSuccessAt)<Date.parse(fallback.source.lastSuccessAt))return old("archive-older-than-fallback");
  const next=new Set(data.series.flatMap(s=>s.history.map(p=>s.countryCode+":"+p.date)));
  if([...prior].some(k=>!next.has(k)))return old("archive-coverage-regression");
  data.notice+=" Archived observations; last verified acquisition "+data.source.lastSuccessAt+".";
  return {mode:"verified-archive",reason:null,data,storageWrites:0};
 }catch{return old("archive-read-unverified");}
}
export async function readPortDashboard({bucket,db,...options}={}){return resolvePortDashboard({...options,readCurrent:()=>retrieveCurrentPort(bucket,db)});}
