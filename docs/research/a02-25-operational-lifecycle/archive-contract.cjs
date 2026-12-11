'use strict';
// Adapter boundary for existing approved stores. No bucket names, credentials, key expansion or live IO.
const crypto=require('node:crypto');
const {bytes,digest}=require('../a02-23-platform-acceptance/scratch-store.cjs');
const SITES=new Set(['stockwatch','energy','sentinel','nordl-intelligence']);
const fail=m=>{throw Error(m)};
const str=x=>typeof x==='string'&&x.length>0&&x.length<=500&&x===x.trim();
const day=x=>typeof x==='string'&&/^\d{4}-\d{2}-\d{2}$/.test(x)&&Number.isFinite(Date.parse(x))&&new Date(x).toISOString().slice(0,10)===x;
const hex=x=>typeof x==='string'&&/^[a-f0-9]{64}$/.test(x);
const hash=b=>crypto.createHash('sha256').update(b).digest('hex');
const verify=(e,key)=>e?.body&&typeof e.signature==='string'&&crypto.verify(null,bytes(e.body),key,Buffer.from(e.signature,'base64'));
function prepare({policy,policyKey,registry,record,raw,retrievedAt,asOf,expectedPriorRevision=null,expectedPriorGeneration}){
 if(!verify(policy,policyKey)||!day(asOf)||typeof retrievedAt!=='string'||!day(retrievedAt.slice(0,10))||!Number.isFinite(Date.parse(retrievedAt))||new Date(retrievedAt).toISOString()!==retrievedAt||retrievedAt.slice(0,10)>asOf||expectedPriorRevision!==null&&!hex(expectedPriorRevision))fail('ingestion authentication');
 if(expectedPriorGeneration!==undefined&&(!Number.isSafeInteger(expectedPriorGeneration)||expectedPriorGeneration<0||(expectedPriorGeneration===0)!==(expectedPriorRevision===null)))fail('selection witness');
 const p=policy.body,key=JSON.stringify([p.site,p.dataset,p.sourceId]),cfg=Object.hasOwn(registry,key)?registry[key]:null;
 if(p.scope!=='scratch_archive_policy'||!SITES.has(p.site)||!str(p.dataset)||!str(p.sourceId)||!cfg||!Number.isSafeInteger(cfg.maxBytes)||cfg.maxBytes<1||cfg.boundary!==p.boundary||cfg.sourceId!==p.sourceId||cfg.policyVersion!==p.policyVersion||!['restricted','private','public_review'].includes(p.boundary)||!day(p.validUntil)||p.validUntil<asOf||p.collectionAllowed!==true||p.retentionAllowed!==true||cfg.collectionAllowed!==true||cfg.retentionAllowed!==true||!Array.isArray(p.consumers)||new Set(p.consumers).size!==p.consumers.length||p.consumers.some(c=>!SITES.has(c)||!cfg.consumers.includes(c))||p.boundary==='restricted'&&p.consumers.some(c=>c!==p.site))fail('policy scope');
 if(!Buffer.isBuffer(raw)||raw.length<1||raw.length>Math.min(cfg.maxBytes,64*1024*1024)||!record||record.site!==p.site||record.dataset!==p.dataset||record.sourceId!==p.sourceId||!['entity','security','listing','geography','dataset'].includes(record.subjectType)||!str(record.subjectId)||!str(record.metric)||!str(record.unit)||!day(record.periodStart)||!day(record.periodEnd)||record.periodStart>record.periodEnd||record.periodEnd>asOf||!record.dimensions||typeof record.dimensions!=='object'||Array.isArray(record.dimensions)||Object.keys(record.dimensions).length>32||Object.entries(record.dimensions).some(([k,v])=>!str(k)||!str(v))||!(record.value===null||typeof record.value==='number'&&Number.isFinite(record.value))||!str(record.locator))fail('observation shape');
 const logical={site:p.site,dataset:p.dataset,sourceId:p.sourceId,subjectType:record.subjectType,subjectId:record.subjectId,metric:record.metric,unit:record.unit,periodStart:record.periodStart,periodEnd:record.periodEnd,dimensions:record.dimensions};
 const observationId=digest(logical),revision={observationId,...logical,value:record.value},revisionId=digest(revision),rawHash=hash(raw);
 const receipt={site:p.site,dataset:p.dataset,observationId,revisionId,rawHash,rawBytes:raw.length,retrievedAt,locator:record.locator,policyDigest:digest(p),boundary:p.boundary};const receiptId=digest(receipt);
 return {observationId,revisionId,receiptId,expectedPriorRevision,...(expectedPriorGeneration!==undefined?{expectedPriorGeneration}:{}),policyDigest:digest(p),site:p.site,dataset:p.dataset,boundary:p.boundary,rawHash,revision,receipt,objects:[{kind:'raw',id:rawHash,body:Buffer.from(raw)},{kind:'revision',id:revisionId,body:bytes(revision)},{kind:'receipt',id:receiptId,body:bytes(receipt)}],executionAuthorized:false,publicationAuthorized:false};
}
// Adapter is supplied by the trusted existing storage service. commitIndex must be one atomic CAS,
// including receipt dedup and current pointer, after all three immutable objects pass readback.
async function ingest(args,adapter,receiptSigner){
 const plan=prepare(args);if(!receiptSigner||adapter.mode!=='scratch_existing_store_adapter')fail('no live adapter authorized');
 const scope={site:plan.site,dataset:plan.dataset,boundary:plan.boundary};
 for(const o of plan.objects){const obj={...scope,kind:o.kind,id:o.id};await adapter.putIfAbsent(obj,o.body);const b=await adapter.read(obj,o.body.length);if(!Buffer.isBuffer(b)||b.length!==o.body.length||hash(b)!==hash(o.body))fail('archive readback');}
 const index={...scope,observationId:plan.observationId,revisionId:plan.revisionId,receiptId:plan.receiptId,expectedPriorRevision:plan.expectedPriorRevision,...(plan.expectedPriorGeneration!==undefined?{expectedPriorGeneration:plan.expectedPriorGeneration}:{}),policyDigest:plan.policyDigest};
 const result=await adapter.commitIndex(index);if(!['committed','already_present'].includes(result?.status)||result.observationId!==plan.observationId||result.revisionId!==plan.revisionId||result.receiptId!==plan.receiptId)fail('index CAS receipt');
 const body={scope:'scratch_archive_receipt',...index,status:result.status,readbackVerified:true,executionAuthorized:false,publicationAuthorized:false};return {body,signature:crypto.sign(null,bytes(body),receiptSigner).toString('base64')};
}
// Read access must be decided from the current policy, not historic input flags or a UI-provided role.
function consumer({policy,policyKey,registry,reader,readerKey,asOf,receiptEnvelope,receiptKey}){
 if(!verify(policy,policyKey)||!verify(reader,readerKey)||!verify(receiptEnvelope,receiptKey)||!day(asOf))fail('consumer authentication');const p=policy.body,r=reader.body,receipt=receiptEnvelope.body,key=JSON.stringify([p.site,p.dataset,p.sourceId]),cfg=Object.hasOwn(registry,key)?registry[key]:null;
 if(!cfg||p.scope!=='scratch_archive_policy'||p.policyVersion!==cfg.policyVersion||p.boundary!==cfg.boundary||!day(p.validUntil)||p.validUntil<asOf||receipt.scope!=='scratch_archive_receipt'||r.observationId!==receipt.observationId||r.revisionId!==receipt.revisionId||r.scope!=='scratch_archive_reader'||r.validUntil<asOf||!day(r.validUntil)||!str(r.actor)||r.site!==receipt.site||r.dataset!==receipt.dataset||r.boundary!==receipt.boundary||p.site!==receipt.site||p.dataset!==receipt.dataset||p.boundary!==receipt.boundary||!p.consumers.includes(r.consumer)||!cfg.consumers.includes(r.consumer)||p.boundary==='restricted'&&r.consumer!==p.site||!hex(receipt.observationId)||!hex(receipt.revisionId)||!hex(receipt.receiptId)||receipt.readbackVerified!==true||receipt.policyDigest!==digest(p))fail('consumer scope');
 if(r.view==='public_projection'){if(p.boundary!=='public_review'||p.displayAllowed!==true||cfg.displayAllowed!==true)fail('publication hold');return {view:'public_projection_review',allowedFields:['subjectType','subjectId','metric','unit','periodStart','periodEnd','dimensions','value'],publicationAuthorized:false};}
 if(r.view!=='private_research')fail('reader view');return {view:'private_research',site:p.site,dataset:p.dataset,boundary:p.boundary,executionAuthorized:false};
}
module.exports={prepare,ingest,consumer};
