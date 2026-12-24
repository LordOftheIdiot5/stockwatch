// Scope the initial read-only delivery to the independently recovered, privately selected version.
// No arbitrary keys, caller-supplied timestamps, raw index, fallback freshness claim, or provider requests.
import {FIRST} from "./port-throughput-first-promotion.mjs";
import {retrieveCurrentPort} from "./port-throughput-current.mjs";
import {projectPortVersion} from "./port-throughput-dashboard-projection.mjs";
export async function readSelectedPortProjection({enabled=false,bucket,db,now=Date.now()}={}){
 const base={scope:"approved-port-projection-v1",storageWrites:0,providerRequests:0};
 if(enabled!==true)return {...base,status:"disabled"};
 try{
  const c=await retrieveCurrentPort(bucket,db);
  if(!c||c.pointer.generation!==1||c.pointer.previousSha!==null||c.pointer.contentSha!==FIRST.contentSha||c.version.sha!==FIRST.contentSha||c.pointer.approvedAt!=="2026-12-09T03:02:09.288Z"||!Number.isFinite(now)||Date.parse(c.pointer.approvedAt)>now)throw Error("selection-unverified");
  const i=c.version.index;
  if(i.first_indexed_check!==FIRST.indexedAt||i.response_sha!==FIRST.responseSha||i.byte_count!==9615||i.observations!==225||i.series!==15||i.through_date!=="2024-12-31")throw Error("lineage-unverified");
  const data=projectPortVersion(c.version);
  data.notice+=" Archived observations; last verified acquisition "+data.source.lastSuccessAt+".";
  return {...base,status:"verified",data};
 }catch{return {...base,status:"unavailable"};}
}
