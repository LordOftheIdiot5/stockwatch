'use strict';
const crypto = require('node:crypto');
const EXTRA = Object.freeze({issuer_identity:['issuer','legal_identity'],corporate_actions:['security','lifecycle'],earnings_dividends:['listing','calendar'],contracts_capacity:['issuer','contract_capacity'],briefing:['entity','edition_input']});
const FLAGS = Object.freeze({admissionAuthorized:false,executionAuthorized:false,collectionAuthorized:false,retentionAuthorized:false,derivedResearchAuthorized:false,publicationAuthorized:false,commercialRedistributionAuthorized:false});
const fail = m => {throw new Error(m);};
const hex = (v,n) => typeof v==='string' && new RegExp('^[a-f0-9]{'+n+'}$').test(v);
const id = v => typeof v==='string' && v.length>0 && v.trim()===v;
function route(subject, capability, evidence=[]) {
  if (!id(subject.id)||!['listed','unlisted','unknown'].includes(subject.kind)||!Object.hasOwn(EXTRA,capability)) fail('subject/capability');
  if (!Array.isArray(evidence)) fail('evidence');
  const [scope,queue]=EXTRA[capability];
  const marketOnly=['corporate_actions','earnings_dividends'].includes(capability);
  const applicable=marketOnly?(subject.kind==='listed'?true:subject.kind==='unlisted'?false:null):true;
  const refs=[], keys=new Set();
  for(const e of evidence){
    if(e.subjectId!==subject.id||e.capability!==capability||!hex(e.blob,40)||!hex(e.commit,40)||!id(e.path)||!id(e.recordId)||e.publicationAuthorized!==false||e.executionAuthorized!==false)fail('unbound evidence');
    const key=JSON.stringify([e.commit,e.path,e.blob,e.recordId]);
    if(keys.has(key))fail('duplicate evidence');keys.add(key);refs.push({commit:e.commit,path:e.path,blob:e.blob,recordId:e.recordId});
  }
  if(applicable!==true&&refs.length)fail('inapplicable evidence');
  refs.sort((a,b)=>JSON.stringify(a).localeCompare(JSON.stringify(b),'en'));
  return {subjectId:subject.id,capability,scope,queue,applicable,state:applicable===false?'not_applicable':applicable===null?'listing_status_unresolved':refs.length?'evidence_review':'await_evidence',refs,...FLAGS};
}
function extend(benchmark,evidenceById={}){
  if(benchmark.originalCount!==500||benchmark.gridCount!==21||benchmark.rows.length!==521)fail('cohort count');
  const seen=new Set(),counts={original500:0,grid21:0};
  const rows=benchmark.rows.map(r=>{
    if(!id(r.id)||seen.has(r.id)||!Object.hasOwn(counts,r.cohort)||r.benchmarkMember!==true||r.executionAuthorized!==false||r.publicationAuthorized!==false)fail('benchmark identity');
    seen.add(r.id);counts[r.cohort]++;
    if(!r.slots||Object.keys(r.slots).length!==13||Object.keys(EXTRA).some(k=>!Object.hasOwn(r.slots,k)))fail('slot shape');
    return {id:r.id,cohort:r.cohort,routes:Object.keys(EXTRA).map(k=>route({id:r.id,kind:'listed'},k,(Object.hasOwn(evidenceById,r.id)?evidenceById[r.id]:[]).filter(e=>e.capability===k)))};
  });
  if(counts.original500!==500||counts.grid21!==21||Object.keys(evidenceById).some(k=>!seen.has(k)))fail('cohort/evidence scope');
  return {counts,rows,...FLAGS};
}
function canonicalPath(p){
  if(typeof p!=='string'||p.length>512||!p.split('/').every(s=>/^[A-Za-z0-9_][A-Za-z0-9._-]*$/.test(s)&&!s.endsWith('.')))fail('noncanonical path');
  return p;
}
function plan(entries,excluded,{maxRequests=850,maxBytes=120000000}={}){
  const seen=new Set();let bytes=0;
  if(!Number.isSafeInteger(maxRequests)||!Number.isSafeInteger(maxBytes)||maxRequests<1||maxBytes<1)fail('budget');
  if(!Array.isArray(entries)||!entries.length||!Array.isArray(excluded))fail('manifest');
  for(const e of entries){const p=canonicalPath(e.path).toLowerCase();if(seen.has(p)||!Number.isSafeInteger(e.size)||e.size<0||!hex(e.sha256,64))fail('entry');seen.add(p);bytes+=2*(e.size+1);if(!Number.isSafeInteger(bytes)||bytes>maxBytes)fail('byte budget');}
  for(const x of excluded){const p=canonicalPath(x).toLowerCase();if(seen.has(p))fail('excluded overlap');seen.add(p);}
  const requests=2*(entries.length+excluded.length);if(requests>maxRequests)fail('request budget');
  return {requests,bytes,...FLAGS};
}
function checkBytes(entry,body){return Buffer.isBuffer(body)&&body.length===entry.size&&crypto.createHash('sha256').update(body).digest('hex')===entry.sha256;}
module.exports={EXTRA,FLAGS,route,extend,canonicalPath,plan,checkBytes};
