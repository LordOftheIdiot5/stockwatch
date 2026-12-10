import {createHash} from 'node:crypto';
const hash=b=>createHash('sha256').update(b).digest('hex');
const fail=m=>{throw Error(m)};
const check=(b,m)=>{if(!b)fail(m)};
const date=s=>typeof s==='string'&&/^\d{4}-\d{2}-\d{2}$/.test(s)&&Number.isFinite(Date.parse(s))&&new Date(s).toISOString().slice(0,10)===s;
const token=s=>typeof s==='string'&&/^[A-Za-z0-9][A-Za-z0-9:._/-]{0,199}$/.test(s);
const digest=s=>typeof s==='string'&&/^[a-f0-9]{64}$/.test(s);
const canon=x=>JSON.stringify(x);
const id=x=>hash(canon(x));
const sort=(a,b)=>a<b?-1:a>b?1:0;
const kinds=new Set(['financial_statement','electricity_infrastructure','company_order','manufacturing_capacity','industrial_milestone']);
const days=(a,b)=>(Date.parse(b)-Date.parse(a))/864e5;
const flags={productionAuthorized:false,publicationAuthorized:false,valuationAuthorized:false};
function pinned(bytes,pin){check(Buffer.isBuffer(bytes)&&digest(pin)&&hash(bytes)===pin,'byte pin mismatch');return JSON.parse(bytes.toString('utf8'));}
// Pins and entity registry must come from an independently authenticated review process.
// This prototype cannot authenticate the caller, upstream document or extraction itself.
export function discover({bytes,pin,asOf,entities,maxAgeDays}){
 check(date(asOf)&&Number.isSafeInteger(maxAgeDays)&&maxAgeDays>=0&&maxAgeDays<=366,'review clock');
 check(Array.isArray(entities)&&entities.every(token)&&new Set(entities).size===entities.length,'entity registry');
 const registry=new Set(entities),packet=pinned(bytes,pin);
 check(packet.kind==='nordl_discovery_observations_v1'&&packet.asOf===asOf&&Object.keys(flags).every(k=>packet[k]===false)&&Array.isArray(packet.rows),'packet scope');
 const claims=new Map(),documents=new Map();
 for(const r of packet.rows){
  check(r&&kinds.has(r.kind)&&registry.has(r.entity)&&token(r.metric)&&token(r.unit)&&token(r.scope)&&token(r.basis),'observation identity');
  check(date(r.start)&&date(r.end)&&date(r.observed)&&r.start<=r.end&&r.end<=r.observed&&r.observed<=asOf,'period/clock');
  check(r.value===null||Number.isSafeInteger(r.value),'numeric value');
  check(r.value!==null||r.missing===true,'missing marker');
  check(r.value===null||r.missing===false,'observed marker');
  check(token(r.document)&&digest(r.sourceSha256)&&token(r.locator)&&typeof r.url==='string','lineage');
  const u=new URL(r.url);check(u.protocol==='https:'&&!u.username&&!u.password&&!u.hash,'source URL');
  check(['retained_unverified','document_reviewed'].includes(r.verification),'verification');
  const doc=documents.get(r.document);check(!doc||doc===r.sourceSha256,'document digest conflict');documents.set(r.document,r.sourceSha256);
  const series=[r.entity,r.kind,r.metric,r.unit,r.scope,r.basis],key=id([...series,r.start,r.end]);
  if(!claims.has(key))claims.set(key,{key,series,start:r.start,end:r.end,evidence:new Map()});
  const group=claims.get(key),eid=id([r.sourceSha256,r.locator]);
  const ev={id:eid,document:r.document,sourceSha256:r.sourceSha256,locator:r.locator,url:r.url,observed:r.observed,value:r.value,verification:r.verification};
  const old=group.evidence.get(eid);check(!old||canon(old)===canon(ev),'conflicting duplicate evidence');group.evidence.set(eid,ev);
 }
 const records=[...claims.values()].sort((a,b)=>sort(a.key,b.key)).map(g=>{
  const evidence=[...g.evidence.values()].sort((a,b)=>sort(a.id,b.id));
  const values=[...new Set(evidence.filter(e=>e.value!==null).map(e=>e.value))];
  const fresh=evidence.filter(e=>days(e.observed,asOf)<=maxAgeDays&&e.value!==null);
  const conflict=values.length>1,missing=values.length===0;
  const state=conflict?'conflict':missing?'missing':fresh.length===0?'stale':'review_candidate';
  const confidence=state!=='review_candidate'?'held':fresh.some(e=>e.verification==='document_reviewed')?'document_reviewed':'unverified';
  return {id:g.key,series:g.series,start:g.start,end:g.end,state,confidence,value:state==='review_candidate'?values[0]:null,evidence,novelty:'not_reviewed'};
 });
 const comparisons=[];
 for(const current of records){
  if(current.state!=='review_candidate'||current.confidence!=='document_reviewed')continue;
  const prior=records.filter(p=>p.state==='review_candidate'&&p.confidence==='document_reviewed'&&canon(p.series)===canon(current.series)&&p.end<current.start&&days(p.end,current.start)===1&&days(p.start,p.end)===days(current.start,current.end));
  if(prior.length!==1)continue;
  const delta=current.value-prior[0].value;if(!Number.isSafeInteger(delta))continue;
  comparisons.push({id:id(['adjacent_equal_duration_v1',prior[0].id,current.id]),prior:prior[0].id,current:current.id,delta,interpretation:'arithmetic_only',novelty:'not_reviewed'});
 }
 return {kind:'nordl_discovery_review_v1',asOf,inputSha256:pin,records,comparisons,relationshipClassification:'not_established',causalClassification:'not_established',...flags};
}
export function composeN48({briefingBytes,briefingPin,discoveryArgs}){
 const briefing=pinned(briefingBytes,briefingPin);
 check(briefing.publication==='review_candidate_only'&&date(briefing.asOf)&&briefing.daily&&briefing.weekly&&date(briefing.weekly.start)&&date(briefing.weekly.end)&&briefing.weekly.start<=briefing.weekly.end&&briefing.weekly.end<briefing.asOf,'N48 scope');
 check(!Object.hasOwn(briefing,'discoveryReview')&&!Object.hasOwn(briefing,'discoveryReceipt'),'reserved field');
 try{
  check(discoveryArgs.asOf===briefing.asOf,'edition mismatch');
  const review=discover(discoveryArgs);
  return {...briefing,discoveryReview:review,discoveryReceipt:{state:'review_only',editionId:id(['n48_discovery_v1',briefingPin,review.inputSha256,id(review)])}};
 }catch{return {...briefing,discoveryReview:null,discoveryReceipt:{state:'hold',reason:'discovery_input_unavailable_or_invalid'}};}
}
