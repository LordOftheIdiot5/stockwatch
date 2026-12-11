'use strict';
const {digest,bytes}=require('../a02-23-platform-acceptance/scratch-store.cjs');
const crypto=require('node:crypto');
const SCOPES=Object.freeze({identity:'listing',price:'listing',historical_prices:'listing',news:'issuer',financials:'issuer',sector:'issuer',description:'issuer',operating:'issuer',issuer_identity:'issuer',corporate_actions:'security',earnings_dividends:'listing',contracts_capacity:'issuer',briefing:'issuer'});
const fail=m=>{throw Error(m)};
const valid=x=>typeof x==='string'&&x.length>0&&x.length<=500;
const hex=x=>typeof x==='string'&&/^[a-f0-9]{64}$/.test(x);
const day=x=>typeof x==='string'&&/^\d{4}-\d{2}-\d{2}$/.test(x)&&Number.isFinite(Date.parse(x))&&new Date(x).toISOString().slice(0,10)===x;
const verify=(e,key)=>e?.body&&typeof e.signature==='string'&&crypto.verify(null,bytes(e.body),key,Buffer.from(e.signature,'base64'));
function groups(registry,tasks){
 const index=(rs)=>{const m=new Map();for(const r of rs){if(!valid(r.id)||m.has(r.id))fail('duplicate canonical ID');m.set(r.id,r)}return m};
 const listings=index(registry.listings),entities=index(registry.entities),securities=index(registry.securities),unlisted=index(registry.unlisted),out=new Map(),held=[];
 for(const [taskId,t] of Object.entries(tasks)){
  if(taskId!==t.id||taskId!==digest([t.subjectId,t.capability])||!Object.hasOwn(SCOPES,t.capability))fail('task binding');
  if(t.status==='not_applicable')continue;
  const l=listings.get(t.subjectId),u=unlisted.get(t.subjectId);if(!l&&!u||l&&u)fail('task subject');
  const scope=u&&t.capability==='identity'?'issuer':SCOPES[t.capability],entityId=l?.entityId??u?.id??null,securityId=l?.securityId??null;
  if(entityId&&!entities.has(entityId))fail('unresolved entity link');
  if(securityId&&(!securities.has(securityId)||securities.get(securityId).entityId!==entityId))fail('security issuer mismatch');
  const subject=scope==='issuer'?entityId:scope==='security'?securityId:l?.id??(t.capability==='identity'?u?.id:null);
  if(!subject){held.push({taskId,reason:'canonical_scope_unresolved'});continue;}
  const id=digest([scope,subject,t.capability]);let g=out.get(id);
  if(!g){g={id,scope,subject,capability:t.capability,memberTaskIds:[],status:'await_entitlement',executionAuthorized:false};out.set(id,g)}
  g.memberTaskIds.push(taskId);if(t.status==='rights_revoked')g.status='rights_revoked';
 }
 return {groups:[...out.values()].map(g=>({...g,memberTaskIds:g.memberTaskIds.sort()})).sort((a,b)=>a.id.localeCompare(b.id)),held:held.sort((a,b)=>a.taskId.localeCompare(b.taskId)),executionAuthorized:false};
}
// Existing collector registry is trusted deployment configuration, never client input.
// Plan only: caller must hold the existing durable claim, recheck rights at execution and verify receipt.
function planWork({work,grant,grantKey,adapters,asOf,phase,from,through,previousReceipts=[],receiptKey}){
 if(!day(asOf)||!day(from)||!day(through)||from>through||through>asOf||!['backfill','refresh'].includes(phase)||!verify(grant,grantKey))fail('work authorization');
 const g=grant.body,a=Object.hasOwn(adapters,g.adapterId)?adapters[g.adapterId]:null;
 if(work.status==='rights_revoked'||g.scope!=='scratch_collector_plan'||g.groupId!==work.id||g.capability!==work.capability||g.subject!==work.subject||g.phase!==phase||g.from!==from||g.through!==through||!day(g.validUntil)||g.validUntil<asOf||g.collectionAllowed!==true||g.retentionAllowed!==true||!hex(g.evidenceDigest)||!a||a.capability!==work.capability||a.sourceId!==g.sourceId||!a.phases.includes(phase)||a.authorized!==true||a.scope!==work.scope||a.site!=='stockwatch')fail('entitlement or adapter');
 const id=digest(['stockwatch',work.id,g.sourceId,g.adapterId,phase,from,through]);
 if(!Array.isArray(previousReceipts)||previousReceipts.some(r=>!receiptKey||!verify(r,receiptKey)||r.body.scope!=='scratch_collector_receipt'||!hex(r.body.workId)||!hex(r.body.resultDigest)||r.body.readbackVerified!==true||r.body.status!=='completed'))fail('collector receipt');
 if(previousReceipts.some(r=>r.body.workId===id))return {id,status:'already_completed',executionAuthorized:false};
 return {id,groupId:work.id,adapterId:g.adapterId,sourceId:g.sourceId,phase,from,through,grantDigest:digest(g),status:'ready_for_existing_claim',executionAuthorized:false};
}
// The server constructs this wrapper; browser never selects signing keys, source policies or filesystem paths.
function operator(lifecycle,{operatorKey,approvalKey,evidenceKey,clock}){
 if(!operatorKey||!approvalKey||!evidenceKey||typeof clock!=='function')fail('operator configuration');
 return (w,intent,args,opts)=>{
  const now=clock(),p=intent?.body;
  if(!Number.isSafeInteger(now)||!verify(intent,operatorKey)||p.scope!=='scratch_operator_admit'||p.role!=='company_admission_operator'||!valid(p.actor)||!Number.isSafeInteger(p.issuedAt)||!Number.isSafeInteger(p.expiresAt)||p.issuedAt>now||p.expiresAt<now||p.expiresAt<p.issuedAt||p.expiresAt-p.issuedAt>300||!day(p.asOf)||p.asOf!==args.asOf||p.asOf!==new Date(now*1000).toISOString().slice(0,10)||p.generation!==w.generation||p.witnessDigest!==w.digest||p.transactionId!==args.approval.approvalId||p.requestDigest!==digest(args.request)||p.reviewDigest!==digest(args.review)||p.approvalDigest!==digest(args.approval)||p.evidenceDigest!==digest(args.evidenceManifest))fail('operator intent');
  if(args.trustedApprovalKey||args.trustedEvidenceKey||args.state)fail('client trust selection');
  const operatorReceipt={transactionId:p.transactionId,actor:p.actor,binding:digest([p.actor,p.transactionId,w.generation,w.digest]),approvalDigest:p.approvalDigest,requestDigest:p.requestDigest,reviewDigest:p.reviewDigest,evidenceDigest:p.evidenceDigest,generation:w.generation+1};
  return lifecycle.admit(w,{...args,trustedApprovalKey:approvalKey,trustedEvidenceKey:evidenceKey},{...opts,operatorReceipt});
 };
}
module.exports={SCOPES,groups,planWork,operator};
