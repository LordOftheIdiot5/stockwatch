// Offline aggregate filing history coverage on previously normalized SEC snapshots.
import {validateSnapshot} from "./shared-edgar.mjs";
function summarizeFilingHistory(snapshot,{asOf}={}){
 const day=x=>typeof x==="string"&&/^\d{4}-\d{2}-\d{2}$/.test(x)&&Number.isFinite(Date.parse(x+"T00:00:00Z"))&&new Date(x+"T00:00:00Z").toISOString().slice(0,10)===x;
 validateSnapshot(snapshot);
 if(!day(asOf)||asOf>snapshot.lastSuccess.slice(0,10))throw Error("invalid_snapshot_or_cutoff");
 const groups=new Map();let rows=0;
 for(const r of snapshot.observations){
  if(r.filed>asOf)continue;
  rows++;
  const key=JSON.stringify([r.tag,r.unit,r.start,r.end]);if(!groups.has(key))groups.set(key,new Map());
  const dates=groups.get(key);if(!dates.has(r.filed))dates.set(r.filed,new Set());dates.get(r.filed).add(r.value);
 }
 const counts={observations:rows,exactPeriods:groups.size,singleFilingDay:0,multipleFilingDays:0,consistentAcrossDays:0,differentAcrossDays:0,ambiguousSameDay:0};
 for(const dates of groups.values()){
  if(dates.size===1)counts.singleFilingDay++;else counts.multipleFilingDays++;
  if([...dates.values()].some(v=>v.size!==1)){counts.ambiguousSameDay++;continue}
  if(dates.size>1){const v=new Set([...dates.values()].map(s=>s.values().next().value));counts[v.size===1?"consistentAcrossDays":"differentAcrossDays"]++}
 }
 return {schemaVersion:1,asOf,counts,notice:"Aggregate coverage of exact retained concept/unit/period groups. Distinct reported values are not proof of formal restatement, error, scope continuity or misconduct. No issuer ranking, adverse score or case assessment. Historical filing cutoff is not proof of historical acquisition."};
}

export {summarizeFilingHistory};
