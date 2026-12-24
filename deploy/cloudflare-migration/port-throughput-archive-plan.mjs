// Review-only archive planner: no R2/D1 binding, fetch, deployment or write.
// Stable content excludes retrieval telemetry; source provenance remains explicit.
import {assessPortCandidate,normalizePortRows} from "./port-throughput-replay.mjs";
import {portYear,PORT_MAX_OBSERVATIONS} from "./port-throughput-year.mjs";
const DATASET="worldbank-port-traffic";
const PREFIX="official-statistics/v2/worldbank-port-traffic/objects/";
const SOURCE="https://data.worldbank.org/indicator/IS.SHP.GOOD.TU";
const LICENSE="CC BY 4.0 — World Bank WDI / UNCTAD-origin indicator; attribution required";
function canonical(series){
  const normalized=series.map(s=>({code:s.code,history:s.history.map(p=>({date:p.date,value:p.value})).sort((a,b)=>a.date.localeCompare(b.date))})).sort((a,b)=>a.code.localeCompare(b.code));
  return JSON.stringify({schemaVersion:2,dataset:DATASET,provider:"World Bank WDI (source: UNCTAD)",indicator:"IS.SHP.GOOD.TU",sourceUrl:SOURCE,license:LICENSE,licenseUrl:"https://www.worldbank.org/ext/en/legal/terms-conditions/datasets",unit:"TEU",frequency:"annual",isActualRate:false,isBalticBenchmark:false,series:normalized});
}
export function archivePlan(snapshot,payload,{checkedAt,responseSha256,previousContent=null}={}){
  if(typeof checkedAt!=="string"||!/^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}\.\d{3}Z$/.test(checkedAt)||!Number.isFinite(Date.parse(checkedAt))||new Date(checkedAt).toISOString()!==checkedAt)throw Error("invalid-check-time");
  if(typeof responseSha256!=="string"||! /^[0-9a-f]{64}$/.test(responseSha256))throw Error("invalid-response-digest");
  if(previousContent!==null&&(typeof previousContent!=="string"||previousContent.length>1500000))throw Error("invalid-prior-content");
  const maxYear=portYear(checkedAt);
  const gate=assessPortCandidate(snapshot,payload,maxYear);
  const receipt={schemaVersion:1,scope:"archive-plan-review-only",dataset:DATASET,checkedAt,responseSha256,responseDigestVerified:false,previousArchiveReadbackVerified:false,publicationAllowed:false,storageWrites:0,d1Writes:0,sourceChange:gate.status,missing:gate.missing.length,revisions:gate.revisions.length,additions:gate.additions.length};
  if(gate.status==="retain-last-good")return {...receipt,decision:"retain-last-good",content:null,index:null};
  const baseline=canonical(snapshot.series.map(s=>({code:s.countryCode,history:s.history})));
  const next=normalizePortRows(payload,maxYear);
  if(next.reduce((n,s)=>n+s.history.length,0)>PORT_MAX_OBSERVATIONS)return {...receipt,decision:"capacity-review-required",content:null,index:null};
  const content=canonical(next);
  const index={dataset:DATASET,series:next.length,observations:next.reduce((n,s)=>n+s.history.length,0),throughDate:next.flatMap(s=>s.history.map(p=>p.date)).sort().at(-1),objectPrefix:PREFIX,sourceUrl:SOURCE,license:LICENSE};
  if(previousContent!==null&&previousContent!==baseline)return {...receipt,decision:"reconcile-prior-archive",content:null,index:null};
  if(gate.status==="unchanged"&&content===baseline&&previousContent===baseline)return {...receipt,decision:"matching-content-no-new-object-candidate",content:null,index};
  return {...receipt,decision:gate.status==="unchanged"?"initial-archive-review":"changed-version-review",content,index};
}
export function objectKeyForDigest(digest){
  if(typeof digest!=="string"||! /^[0-9a-f]{64}$/.test(digest))throw Error("invalid-object-digest");
  return PREFIX+digest+".json";
}
