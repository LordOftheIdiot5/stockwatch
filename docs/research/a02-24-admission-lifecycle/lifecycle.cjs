'use strict';
// Offline candidate. No provider calls, live rights, or production writes.
const crypto=require('node:crypto');
const ad=require('../a02-22-real-economy/admission.cjs');
const trust=require('../a02-23-platform-acceptance/admission-trust.cjs');
const {store,bytes,digest}=require('../a02-23-platform-acceptance/scratch-store.cjs');
const queue=require('../../../scripts/listing_enrichment_queue.cjs');
const retained=require('./retained-cycle.cjs');
const scoped=require('../a02-25-operational-lifecycle/scoped-work.cjs');
const {blob}=require('../a02-22-real-economy/retained-runner.cjs');
const {FLAGS}=require('../a02-22-real-economy/canonical-routes.cjs');
const fail=m=>{throw Error(m)};
const day=x=>typeof x==='string'&&/^\d{4}-\d{2}-\d{2}$/.test(x)&&Number.isFinite(Date.parse(x))&&new Date(x).toISOString().slice(0,10)===x;
const signed=(body,key)=>({body,signature:crypto.sign(null,bytes(body),key).toString('base64')});
const verify=(e,key)=>e?.body&&typeof e.signature==='string'&&crypto.verify(null,bytes(e.body),key,Buffer.from(e.signature,'base64'));
const key=(id,cap)=>digest([id,cap]);
const retainedSummary=x=>{const {rows,...summary}=x;return {...summary,rowsDigest:digest(rows)}};
function retainedInput(p,raw){
 if(!p.retained||!raw||!Buffer.isBuffer(raw.inventory)||!Buffer.isBuffer(raw.grid)||raw.inventory.length>1000000||raw.grid.length>1000000||! /^[a-f0-9]{40}$/.test(p.retained.inventoryCommit)||! /^[a-f0-9]{40}$/.test(p.retained.inventoryBlob)||p.retained.gridBlob!==trust.fixed.grid||blob(raw.inventory)!==p.retained.inventoryBlob||blob(raw.grid)!==p.retained.gridBlob)fail('signed retained input bytes');
 const allowed=Object.freeze({'502546d31b41d8328e43271d6721ca61c3d8cb76':'a5da83c0865c087ce484bcf92798161a1422b106','92d3ebf133aa1b78e643cb8d3ca602a94200b99a':'09079f37136c6933f711eea3ac809480fff0dc8b'});
 if(!Object.hasOwn(allowed,p.retained.inventoryCommit)||allowed[p.retained.inventoryCommit]!==p.retained.inventoryBlob)fail('retained source pin not reviewed');
 return {inventory:JSON.parse(raw.inventory.toString('utf8')),grid:JSON.parse(raw.grid.toString('utf8'))};
}
function attestation(registry,signer){return signed({scope:'scratch_admission_state',generation:registry.generation,stateDigest:digest(registry)},signer)}
function genesis(registry,signer){if(registry.generation!==0||registry.benchmarkIds.length!==521)fail('genesis');return signed({scope:'scratch_only',generation:0,previousDigest:null,state:{generation:0,registry,attestation:attestation(registry,signer),tasks:{},cycles:[],...FLAGS}},signer)}
function lifecycle(root,signer,trustedKey){
 const journal=store(root,trustedKey);
 const read=w=>{const h=journal.recover(w),s=h.head.body.state;if(!verify(s.attestation,trustedKey)||s.attestation.body.stateDigest!==digest(s.registry))fail('registry attestation');return {h,s}};
 const commit=(h,s,w,opts)=>journal.append(signed({scope:'scratch_only',generation:h.generation+1,previousDigest:h.digest,state:{...s,generation:h.generation+1}},signer),w,opts);
 function admit(w,args,opts){const {h,s}=read(w);if(h.generation!==w.generation||h.digest!==w.digest)fail('stale transaction witness');
 const registry=trust.restore(s.registry,s.attestation.body,Buffer.from(s.attestation.signature,'base64'),trustedKey,s.attestation.body.stateDigest);
 const p=trust.plan({...args,state:registry});const id=args.request.candidate.kind==='listed'?p.next.listings.at(-1).id:p.next.unlisted.at(-1).id;
 const tasks={...s.tasks};for(const [cap,c] of Object.entries(p.capabilities)){const k=key(id,cap);if(Object.hasOwn(tasks,k))fail('duplicate outbox');tasks[k]={id:k,subjectId:id,capability:cap,reviewState:c.state,status:c.state==='not_applicable'?'not_applicable':'await_review',phase:c.state==='not_applicable'?'not_applicable':cap==='historical_prices'?'backfill_review':'refresh_review',attempts:0,lastSuccess:null,lastAttempt:null,nextEligible:null,watermark:null,reason:c.state==='not_applicable'?'not applicable':'source rights or executable adapter not approved',...FLAGS};}
 const operatorReceipts=s.operatorReceipts??[];if(opts?.operatorReceipt){const receipt=opts.operatorReceipt;if(receipt.transactionId!==args.approval.approvalId||receipt.generation!==h.generation+1||receipt.approvalDigest!==digest(args.approval)||operatorReceipts.some(r=>r.transactionId===receipt.transactionId))fail('operator receipt binding');operatorReceipts.push(receipt);}
 return commit(h,{...s,registry:p.next,attestation:attestation(p.next,signer),tasks,work:scoped.groups(p.next,tasks),operatorReceipts},w,opts);
 }
 function cycle(w,packet,policyKey,opts){const {h,s}=read(w);if(h.generation!==w.generation||h.digest!==w.digest)fail('stale transaction witness');if(!verify(packet,policyKey))fail('cycle signature');const p=packet.body;
 if(p.scope!=='scratch_existing_queue_review'||!day(p.asOf)||p.registryDigest!==digest(s.registry)||!Array.isArray(p.revoked)||!Array.isArray(p.outage)||p.revoked.concat(p.outage).some(k=>!Object.hasOwn(s.tasks,k))||new Set(p.revoked).size!==p.revoked.length||new Set(p.outage).size!==p.outage.length)fail('cycle policy');
 if(s.retainedCycle&&!p.retained)fail('retained cycle downgrade');
 const input=p.retained?retainedInput(p,opts?.retainedBytes):null;
 const cycleId=digest(p);if(s.cycles.some(c=>c.id===cycleId))return {generation:h.generation,digest:h.digest,replayed:true};if(s.cycles.length&&p.asOf<=s.cycles.at(-1).asOf)fail('nonmonotonic cycle');
 const retainedCycle=input?retained.reconcile(s.registry,input.inventory,input.grid,s.retainedCycle??null,p.asOf,queue.build):null;
 const revisions=retainedCycle?require('../a02-26-operational-admission/retained-revisions.cjs').revisions(s.retainedCycle,retainedCycle,s.cycles.at(-1)?.retainedPins,p.retained):[];
 const revisionHistory=[...(s.revisionHistory??[]),...revisions];if(new Set(revisionHistory.map(r=>r.revisionId)).size!==revisionHistory.length)fail('duplicate retained revision');
 const q=queue.build({generated:p.asOf,summary:{listings:s.registry.listings.length},records:s.registry.listings});const by=new Map(q.records.map(r=>[r.id,r]));const tasks=structuredClone(s.tasks);
 for(const t of Object.values(tasks)){if(t.status==='not_applicable')continue;if(p.revoked.includes(t.id)||t.status==='rights_revoked'){t.status='rights_revoked';t.reason='scratch review permission revoked; no further processing';continue;}if(t.nextEligible&&t.nextEligible>p.asOf)continue;t.lastAttempt=p.asOf;t.attempts++;
 if(p.outage.includes(t.id)){t.status='retry_wait';t.reason='simulated local adapter failure';t.nextEligible=new Date(Date.parse(p.asOf)+86400000).toISOString().slice(0,10);continue;}
 const local=by.get(t.subjectId)?.tasks[t.capability];t.nextEligible=null;t.watermark=digest([s.registry.benchmarkDigest,t.subjectId,t.capability,local??t.reviewState]);t.reviewState=local??t.reviewState;
 if(['identity','sector'].includes(t.capability)&&['evidence_present','classification_present'].includes(local)){t.status='retained_review_ready';t.lastSuccess=p.asOf;t.reason='offline existing queue classification only';}else{t.status='await_review';t.reason='no authorized live collector or verified source execution';}}
 return commit(h,{...s,tasks,work:scoped.groups(s.registry,tasks),revisionHistory,...(retainedCycle?{retainedCycle}:{}),cycles:[...s.cycles,{...(retainedCycle?{retained:retainedSummary(retainedCycle),retainedPins:p.retained,revisionCount:revisions.length,revisionDigest:digest(revisions)}:{}),id:cycleId,asOf:p.asOf,queueDigest:digest(JSON.parse(JSON.stringify(q))),queueCount:q.listings,registryDigest:digest(s.registry),taskDigest:digest(tasks),...FLAGS}]},w,opts);
 }
 function projection(w){const {h,s}=read(w);const body={scope:'scratch_a03_projection',generation:h.generation,registryGeneration:s.registry.generation,registryDigest:digest(s.registry),benchmarkDigest:s.registry.benchmarkDigest,benchmarkCount:521,basePins:trust.fixed,projectionDigest:digest(ad.project(s.registry)),delta:{listings:s.registry.listings.filter(r=>!s.registry.benchmarkIds.includes(r.id)),unlisted:s.registry.unlisted},tasks:Object.values(s.tasks),cycles:s.cycles,...(s.work?{work:s.work}:{}),revisionCount:(s.revisionHistory??[]).length,revisionDigest:digest(s.revisionHistory??[]),...(s.retainedCycle?{retainedCycle:retainedSummary(s.retainedCycle)}:{}),...FLAGS};return signed(body,signer)}
 function history(w,input,cfg){
  const {h,s}=read(w);if(h.generation!==w.generation||h.digest!==w.digest)fail('stale transaction witness');
  const adapter=require('../a02-26-operational-admission/history-adapter.cjs'),plan=adapter.prepare(s,input,cfg),runs=s.historyRuns??[];
  const prior=runs.find(r=>r.id===plan.id);if(prior){if(prior.evidenceDigest!==plan.evidenceDigest)fail('history correction review required');if(prior.status!=='scratch_import_completed')fail('history claim recovery review required');return {witness:w,replayed:true,receipt:signed(prior,signer)};}
  if(runs.some(r=>r.groupId===plan.groupId&&r.status==='claimed'))fail('history group recovery review required');
  const claim={...plan,status:'claimed',executionAuthorized:false,publicationAuthorized:false};const claimed=commit(h,{...s,historyRuns:[...runs,claim]},w);
  cfg.scratchAfterClaim?.();const output=adapter.execute(root,plan,input);const next=read(claimed);const receipt={...claim,...output};const done=commit(next.h,{...next.s,historyRuns:next.s.historyRuns.map(r=>r.id===claim.id?receipt:r)},claimed);
  return {witness:done,replayed:false,receipt:signed(receipt,signer)};
 }
 return {admit,cycle,projection,read,history};
}
module.exports={genesis,lifecycle,verify,signed,key};
