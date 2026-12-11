'use strict';
// Existing N04 index + existing R2 interface; isolated bindings only, no deployed allowlist changes.
const {bytes,digest}=require('../a02-23-platform-acceptance/scratch-store.cjs');
const {sha}=require('../a02-22-real-economy/retained-runner.cjs');
const {R,T,L,S,columns}=require('./n04-migration.cjs');
const hex=x=>typeof x==='string'&&/^[a-f0-9]{64}$/.test(x);
function adapter({db,bucket,scopes,mode,fault=()=>{}}){
 if(mode!=='scratch_only'||!db||!bucket||!Array.isArray(scopes)||scopes.some(x=>!/^scratch-n04\/[a-z0-9_-]+$/.test(x.prefix)||!['private','restricted','public_review'].includes(x.boundary))||new Set(scopes.map(x=>x.prefix)).size!==scopes.length)throw Error('isolated store configuration');
 const allowed=new Map(scopes.map(x=>[JSON.stringify([x.site,x.dataset,x.boundary]),Object.freeze({...x})]));if(allowed.size!==scopes.length)throw Error('duplicate scope');
 const key=o=>{const c=allowed.get(JSON.stringify([o.site,o.dataset,o.boundary]));if(!c||!['raw','revision','receipt'].includes(o.kind)||!hex(o.id))throw Error('archive scope denied');return c.prefix+'/'+o.kind+'/'+o.id};
 async function read(o,max){const item=await bucket.get(key(o));if(!item||!Number.isSafeInteger(item.size)||item.size<1||item.size>max)throw Error('archive read bound');const b=Buffer.from(await item.arrayBuffer());if(b.length!==item.size||sha(b)!==o.id)throw Error('archive content hash');return b;}
 async function putIfAbsent(o,body){if(!Buffer.isBuffer(body)||sha(body)!==o.id||body.length>64*1024*1024)throw Error('archive object digest');await bucket.put(key(o),body,{onlyIf:{etagDoesNotMatch:'*'}});}
 const stmt=(table,row)=>db.prepare('INSERT INTO '+table+' ('+columns[table]+') VALUES ('+columns[table].split(',').map(()=>'?').join(',')+')').bind(...row);
 async function commitIndex(x){
  if(!Number.isSafeInteger(x.expectedPriorGeneration)||x.expectedPriorGeneration<0||(x.expectedPriorGeneration===0)!==(x.expectedPriorRevision===null))throw Error('selection witness required');
  const o=(kind,id)=>({site:x.site,dataset:x.dataset,boundary:x.boundary,kind,id});
  const rev=JSON.parse(await read(o('revision',x.revisionId),65536)),receipt=JSON.parse(await read(o('receipt',x.receiptId),65536));
  const {observationId,value,...logical}=rev;const c=allowed.get(JSON.stringify([x.site,x.dataset,x.boundary]));
  if(digest(rev)!==x.revisionId||digest(receipt)!==x.receiptId||digest(logical)!==x.observationId||observationId!==x.observationId||rev.site!==x.site||rev.dataset!==x.dataset||rev.sourceId!==c?.sourceId||receipt.site!==x.site||receipt.dataset!==x.dataset||receipt.boundary!==x.boundary||receipt.observationId!==observationId||receipt.revisionId!==x.revisionId||receipt.policyDigest!==x.policyDigest||!hex(receipt.rawHash)||!Number.isSafeInteger(receipt.rawBytes)||receipt.rawBytes<1||receipt.rawBytes>64*1024*1024||!(value===null||typeof value==='number'&&Number.isFinite(value)))throw Error('archive evidence binding');
  const raw=await read(o('raw',receipt.rawHash),receipt.rawBytes);if(raw.length!==receipt.rawBytes)throw Error('raw receipt bytes');
  const existing=await db.prepare('SELECT * FROM '+S+' WHERE receipt_id=?').bind(x.receiptId).first();
  const selection=[x.receiptId,observationId,x.expectedPriorGeneration+1,x.revisionId,x.expectedPriorRevision];
  if(existing){if(columns[S].split(',').some((k,i)=>existing[k]!==selection[i]))throw Error('receipt replay binding');return {...x,status:'already_present'};}
  const records=[stmt(R,[x.revisionId,observationId,rev.sourceId,rev.dataset,rev.subjectId,rev.metric,rev.unit,rev.periodEnd,value,null,x.revisionId,key(o('revision',x.revisionId)),value===null?'missing':'present',rev.site,rev.dataset,x.boundary,rev.subjectType,rev.periodStart,bytes(rev.dimensions).toString('utf8')]),stmt(T,[x.receiptId,x.revisionId,receipt.retrievedAt,x.policyDigest,key(o('receipt',x.receiptId))]),stmt(L,[x.receiptId,x.receiptId,receipt.rawHash,key(o('raw',receipt.rawHash))]),stmt(S,selection)];
  await fault('before_index');const result=await db.batch(records);await fault('after_index');
  const stored=await db.prepare('SELECT * FROM '+S+' WHERE receipt_id=?').bind(x.receiptId).first();if(!stored||columns[S].split(',').some((k,i)=>stored[k]!==selection[i]))throw Error('index readback');
  return {...x,status:result.at(-1)?.meta?.changes===0?'already_present':'committed'};
 }
 return {mode:'scratch_existing_store_adapter',putIfAbsent,read,commitIndex};
}
module.exports={adapter};
