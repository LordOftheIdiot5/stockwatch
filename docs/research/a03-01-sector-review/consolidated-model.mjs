// A03-02: local-only consolidated index and compatible financial series.
export const INDEX_BLOB="8b05044ec02be758b90c0173898253c7097bf05c";
export const REQUIRED=Object.freeze({prior:"053024f77bc25e1fde3cea16d06dc919d18a7289",rr03:"5017d41f38b66d7d4e9c1ef93a715075257a376c",rr04:"eabffccc880a64b8549152592c9f5606677bcc1a",rr05:"d1d510c7ad1ea20d3efe35c2e4855f80276ebecb",med:"2ed50740de4e55295ce20d4370a2aff7d59b4547",transport:"2c4b36df9ab023653b1a4a7a400c7f5afd5b29fc"});
const held=r=>r&&typeof r==="object"&&r.publicationAuthorized===false;
const arr=r=>Array.isArray(r)?r:[];
const str=r=>typeof r==="string"&&r.trim().length>0;
const day=s=>typeof s==="string"&&/^\d{4}-\d{2}-\d{2}$/.test(s)&&Number.isFinite(Date.parse(s))&&new Date(s).toISOString().slice(0,10)===s;
export function referenceRows(index,docs){
 if(!held(index)||index.kind!=="lead_cross_workstream_review_reference_index"||index.schemaVersion!==1)throw Error("Index schema");
 for(const [key,blob] of Object.entries(REQUIRED)){
  if(arr(index.pins).filter(p=>p.key===key&&p.blob===blob).length!==1||!docs[key])throw Error("Missing exact input "+key);
 }
 function resolve(ref,allowed){
  if(!ref||!allowed[ref.key]?.includes(ref.collection))throw Error("Unsupported reference");
  const matches=arr(docs[ref.key]?.[ref.collection]).filter(r=>r.id===ref.id);
  if(matches.length!==1||!held(matches[0]))throw Error("Missing, duplicate or unheld reference");
  return {key:ref.key,collection:ref.collection,record:matches[0]};
 }
 function groups(items,allowed,sector=false){
  const seen=new Set();
  return arr(items).map(e=>{
   if(!held(e)||!str(e.id)||seen.has(e.id)||!arr(e.references).length||sector&&!["road_rail","medicine"].includes(e.sector))throw Error("Invalid index identity");
   seen.add(e.id);
   return {id:e.id,sector:e.sector??null,versions:e.references.map(r=>{if(r.id!==e.id)throw Error("Reference identity mismatch");return resolve(r,allowed);})};
  });
 }
 const projects=groups(index.projectIndex,{prior:["projects"],rr03:["projects"],rr04:["projects"],med:["projects"]},true);
 const procurement=groups(index.procurementIndex,{rr03:["procurement"],rr04:["procurement"],rr05:["contractEvidence"],med:["procurements"]});
 const priceKeys=new Set();
 const prices=arr(index.priceReferences).map(r=>{
  const v=resolve(r,{prior:["priceRows"],med:["prices"]});
  const k=JSON.stringify([r.key,r.id]);if(priceKeys.has(k)||v.record.currentPriceEligible!==false)throw Error("Price identity or eligibility");
  priceKeys.add(k);return v;
 });
 const annual=arr(docs.med.annualCostReferences);
 const transport=arr(docs.transport.observations);
 const financial=arr(docs.rr05.observations);
 if(![annual,transport,financial].every(a=>a.every(held)))throw Error("Unheld observation");
 const s=index.summary;
 if(projects.length!==s.projectScopeIds||projects.filter(x=>x.sector==="road_rail").length!==s.roadRailScopes||projects.filter(x=>x.sector==="medicine").length!==s.medicineScopes||projects.reduce((n,x)=>n+x.versions.length,0)!==s.projectInputReferences||procurement.length!==s.procurementAndIssuerEvidenceIds||procurement.reduce((n,x)=>n+x.versions.length,0)!==s.procurementAndIssuerEvidenceReferences||prices.length!==s.packagePriceReferences||annual.length!==s.annualCostReferences||transport.length!==s.transportObservations||financial.length!==s.financialObservationVersions)throw Error("Index coverage mismatch");
 return {projects,procurement,prices,annual,transport,financial};
}
export function financialGroups(d){
 const companies=new Map(arr(d?.companies).filter(held).map(x=>[x.id,x]));
 const sources=new Map(arr(d?.sources).filter(held).map(x=>[x.id,x]));
 const groups=new Map();
 for(const r of arr(d?.observations)){
  if(!held(r)||r.actual!==true||!companies.has(r.company)||!sources.has(r.source)||![r.id,r.metric,r.unit,r.currency,r.periodKind,r.basis,r.definitionVersion].every(str)||!day(r.periodEnd)||!Number.isFinite(r.value))continue;
  if(r.periodKind!=="point_in_time"&&(!day(r.periodStart)||r.periodStart>r.periodEnd))continue;
  const endMonth=r.periodEnd.slice(5,7);
  const key=JSON.stringify([r.company,r.metric,r.currency,r.unit,r.periodKind,r.basis,r.definitionVersion,endMonth]);
  if(!groups.has(key))groups.set(key,[]);
  groups.get(key).push({...r,companyName:companies.get(r.company).name,sourceRecord:sources.get(r.source)});
 }
 return groups;
}
export function financialView(rows,years="all"){
 const ordered=[...rows].sort((a,b)=>a.periodEnd.localeCompare(b.periodEnd)||a.id.localeCompare(b.id));
 const latest=ordered.at(-1);if(!latest)return {rows:[],points:[],reason:"No observations"};
 const selected=years==="all"?ordered:ordered.filter(r=>+r.periodEnd.slice(0,4)>=+latest.periodEnd.slice(0,4)-Number(years)+1);
 const periods=new Map();
 for(const r of selected){if(!periods.has(r.periodEnd))periods.set(r.periodEnd,[]);periods.get(r.periodEnd).push(r);}
 const points=[];
 for(const [date,revs] of periods){
  if(new Set(revs.map(r=>JSON.stringify([r.value,r.periodStart]))).size!==1)return {rows:selected,points:[],reason:"Conflicting source versions — chart withheld; inspect retained rows"};
  points.push({date,value:revs[0].value});
 }
 if(points.length<2||points.some((p,i)=>i&&+p.date.slice(0,4)!==+points[i-1].date.slice(0,4)+1))return {rows:selected,points:[],reason:"Fewer than two contiguous comparable annual observations"};
 return {rows:selected,points,reason:null};
}
