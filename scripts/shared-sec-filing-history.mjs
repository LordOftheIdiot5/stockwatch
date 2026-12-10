// Offline aggregate filing history coverage on previously normalized SEC snapshots.
function summarizeFilingHistory(snapshot,{asOf}={}){
 const day=x=>typeof x==="string"&&/^\d{4}-\d{2}-\d{2}$/.test(x)&&Number.isFinite(Date.parse(x+"T00:00:00Z"))&&new Date(x+"T00:00:00Z").toISOString().slice(0,10)===x;
 if(snapshot?.schemaVersion!==1||snapshot.taxonomy!=="us-gaap"||!Array.isArray(snapshot.observations)||snapshot.observations.length>100000||!/^\d{10}$/.test(snapshot.cik||"")||!day(asOf)||!day(snapshot.lastSuccess?.slice(0,10))||asOf>snapshot.lastSuccess.slice(0,10))throw Error("invalid_snapshot_or_cutoff");
 const groups=new Map(),ids=new Set();let rows=0;
 for(const r of snapshot.observations){
  if(!r||!day(r.filed))throw Error("invalid_filing_date");
  if(r.filed>asOf)continue;
  if(r.cik!==snapshot.cik||r.taxonomy!==snapshot.taxonomy||typeof r.tag!=="string"||!r.tag||typeof r.unit!=="string"||!r.unit||!day(r.end)||r.end>r.filed||!(r.start===null||day(r.start)&&r.start<=r.end)||typeof r.id!=="string"||ids.has(r.id)||typeof r.value!=="number"||!Number.isFinite(r.value)||Number.isInteger(r.value)&&!Number.isSafeInteger(r.value))throw Error("invalid_observation");
  ids.add(r.id);rows++;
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
