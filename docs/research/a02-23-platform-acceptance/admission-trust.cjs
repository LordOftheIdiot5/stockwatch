'use strict';
// Admission trust adapter. Only exact frozen corpus or an explicitly reviewed live rollover.
// Caller must supply bytes obtained from authenticated repository, not parsed objects.
const crypto=require('node:crypto');
const ad=require('../a02-22-real-economy/admission.cjs');
const {blob,sha,bytes,digest}=require('../a02-22-real-economy/retained-runner.cjs');
const fail=m=>{throw Error(m)};
const fixed=Object.freeze({baseline:'a5da83c0865c087ce484bcf92798161a1422b106',grid:'ac6eb3431c4f3bdd53e288329204232ee34bb6ad'});
const str=x=>typeof x==='string'&&x.trim()===x&&x.length>0;
const day=x=>typeof x==='string'&&/^\d{4}-\d{2}-\d{2}$/.test(x)&&Number.isFinite(Date.parse(x))&&new Date(x).toISOString().slice(0,10)===x;
const held=x=>x&&x.admissionAuthorized===false&&x.executionAuthorized===false&&x.publicationAuthorized===false;
const states=new WeakMap();
function frozen(baselineBytes,gridBytes){
 if(!Buffer.isBuffer(baselineBytes)||!Buffer.isBuffer(gridBytes)||baselineBytes.length>1000000||gridBytes.length>1000000||blob(baselineBytes)!==fixed.baseline||blob(gridBytes)!==fixed.grid)fail('exact baseline bytes');
 const state=ad.baseline(JSON.parse(baselineBytes.toString('utf8')),JSON.parse(gridBytes.toString('utf8')),fixed);
 states.set(state,digest(state));return state;
}
function restore(state,attestation,signature,key,expectedDigest){
 if(!held(state)||attestation.scope!=='scratch_admission_state'||attestation.generation!==state.generation||attestation.stateDigest!==digest(state)||attestation.stateDigest!==expectedDigest||!crypto.verify(null,bytes(attestation),key,signature)||state.benchmarkIds.length!==521||new Set(state.benchmarkIds).size!==521)fail('authenticated state restore');
 states.set(state,digest(state));return state;
}
// A reviewed manifest binds exact standardized evidence records, not URLs/hex claims.
// The record itself carries typed claims and an independently reviewed source reference.
function resolve(review,req,manifest,signature,key,raw,asOf){
 if(!day(asOf)||!held(manifest)||manifest.scope!=='scratch_identity_evidence'||manifest.asOf!==asOf||manifest.reviewDigest!==ad.hash(review)||manifest.requestDigest!==ad.hash(req)||!crypto.verify(null,bytes(manifest),key,signature)||!Array.isArray(manifest.entries))fail('evidence manifest');
 const records=new Map(),seen=new Set();let total=0;
 for(const e of manifest.entries){const k=JSON.stringify([e.commit,e.path,e.blob]);if(seen.has(k)||!Object.hasOwn(raw,k)||!Array.isArray(e.recordIds)||new Set(e.recordIds).size!==e.recordIds.length)fail('evidence duplicate');seen.add(k);const b=raw[k];if(!Buffer.isBuffer(b)||b.length!==e.size||b.length>1000000||blob(b)!==e.blob||sha(b)!==e.sha256)fail('evidence bytes');total+=b.length;if(total>4000000)fail('evidence budget');const d=JSON.parse(b.toString('utf8'));if(!held(d)||!Array.isArray(d.records))fail('evidence packet');const by=new Map();for(const r of d.records){if(!str(r.id)||by.has(r.id))fail('source record identity');by.set(r.id,r)}for(const id of e.recordIds){const r=by.get(id);if(!held(r)||!day(r.observedOn)||r.observedOn>asOf||!str(r.url)||!/^https:\/\/[^/\s@?#]+(?:\/|$)/.test(r.url)||!str(r.locator)||!r.claims)fail('unresolved source record');records.set(JSON.stringify([e.commit,e.path,e.blob,id]),r)}}
 if(Object.keys(raw).length!==seen.size)fail('extra evidence');
 const types=new Set(),used=new Set(),candidate=req.candidate;
 for(const r of review.evidence){const k=JSON.stringify([r.commit,r.path,r.blob,r.recordId]),actual=records.get(k);if(!actual||used.has(k)||actual.url!==r.url)fail('unresolved review reference');used.add(k);const c=actual.claims;
 if(actual.kind==='legal_entity'){if(c.entityId!==review.entityId||c.legalName!==review.legalName||c.jurisdiction!==review.jurisdiction||c.registrationNumber!==review.registrationNumber)fail('entity claims');}
 else if(actual.kind==='listing_security'){if(candidate.kind!=='listed'||c.entityId!==review.entityId||c.isin!==candidate.isin||c.mic!==candidate.mic||c.symbol!==candidate.symbol||c.shareClass!==review.shareClass)fail('security claims');}
 else if(actual.kind==='sector_classification'){if(c.entityId!==review.entityId||c.sector!==review.sector)fail('sector claims');}
 else fail('unknown evidence kind');types.add(actual.kind);}
 if(used.size!==records.size||!types.has('legal_entity')||!types.has('sector_classification')||candidate.kind==='listed'&&!types.has('listing_security'))fail('missing typed evidence');
 return true;
}
function plan({state,request,review,approval,signature,trustedApprovalKey,evidenceManifest,evidenceSignature,trustedEvidenceKey,evidenceBytes,asOf}){
 if(states.get(state)!==digest(state))fail('unauthenticated state');
 require('../a02-26-operational-admission/identity-guard.cjs').guard(request,review);
 resolve(review,request,evidenceManifest,evidenceSignature,trustedEvidenceKey,evidenceBytes,asOf);
 const result=ad.plan(state,request,review,approval,signature,trustedApprovalKey,asOf);
 states.set(result.next,digest(result.next));return result;
}
module.exports={frozen,restore,resolve,plan,fixed};
