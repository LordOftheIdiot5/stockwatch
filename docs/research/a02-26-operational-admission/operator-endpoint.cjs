'use strict';
// Isolated server-side handler, never mounted on a public deployment.
const {operator}=require('../a02-25-operational-lifecycle/scoped-work.cjs');
const {digest}=require('../a02-23-platform-acceptance/scratch-store.cjs');
const {signed}=require('../a02-24-admission-lifecycle/lifecycle.cjs');
const {timingSafeEqual}=require('node:crypto');
const same=(a,b)=>typeof a==='string'&&typeof b==='string'&&Buffer.byteLength(a)===Buffer.byteLength(b)&&timingSafeEqual(Buffer.from(a),Buffer.from(b));
const response=(status,body)=>({status,body,headers:{'cache-control':'no-store','content-type':'application/json'}});
function endpoint(lifecycle,cfg){
 if(cfg.mode!=='scratch_only'||typeof cfg.authenticate!=='function'||typeof cfg.resolveApproval!=='function'||typeof cfg.getWitness!=='function'||typeof cfg.saveWitness!=='function'||typeof cfg.clock!=='function'||!cfg.origin||!cfg.operatorSigner||!cfg.outcomeSigner)throw Error('isolated endpoint config');
 const operate=operator(lifecycle,cfg);
 function dispatch(req){
  if(req.method!=='POST'||req.path!=='/private/company-admission')return response(404,{status:'not_found'});
  if(req.origin!==cfg.origin)return response(403,{status:'forbidden'});
  const session=cfg.authenticate(req.authorization),now=cfg.clock();
  if(!session||session.role!=='company_admission_operator'||typeof session.actor!=='string'||!session.actor||!Number.isSafeInteger(session.expiresAt)||session.expiresAt<now||!same(req.csrf,session.csrf))return response(403,{status:'forbidden'});
  let input;
  try{if(typeof req.body!=='string'||Buffer.byteLength(req.body)>8192)throw Error();input=JSON.parse(req.body);if(!input||Object.keys(input).sort().join(',')!=='approvalId,generation,witnessDigest'||typeof input.approvalId!=='string'||!/^[A-Za-z0-9._:-]{1,128}$/.test(input.approvalId)||!Number.isSafeInteger(input.generation)||input.generation<0||!/^[a-f0-9]{64}$/.test(input.witnessDigest))throw Error();}catch{return response(400,{status:'invalid_request'});}
  try{
   const w=cfg.getWitness(),{h,s}=lifecycle.read(w),prior=(s.operatorReceipts??[]).find(r=>r.transactionId===input.approvalId);
   const binding=digest([session.actor,input.approvalId,input.generation,input.witnessDigest]);
   function outcome(receipt,replayed){const current=lifecycle.read(cfg.getWitness());const witness={generation:current.h.generation,digest:current.h.digest};cfg.saveWitness(witness);return response(200,signed({scope:'scratch_operator_outcome',status:'committed',receipt,replayed,witness,projection:lifecycle.projection(witness),executionAuthorized:false,publicationAuthorized:false},cfg.outcomeSigner));}
   if(prior)return prior.binding===binding?outcome(prior,true):response(409,{status:'transaction_conflict'});
   if(h.generation!==input.generation||h.digest!==input.witnessDigest)return response(409,{status:'stale_witness'});
   const args=cfg.resolveApproval(input.approvalId,session.actor);
   if(!args||args.approval?.approvalId!==input.approvalId)return response(403,{status:'approval_required'});
   const witness={generation:h.generation,digest:h.digest};
   const body={scope:'scratch_operator_admit',role:session.role,actor:session.actor,issuedAt:now,expiresAt:Math.min(now+60,session.expiresAt),asOf:args.asOf,generation:witness.generation,witnessDigest:witness.digest,transactionId:input.approvalId,requestDigest:digest(args.request),reviewDigest:digest(args.review),approvalDigest:digest(args.approval),evidenceDigest:digest(args.evidenceManifest)};
   operate(witness,signed(body,cfg.operatorSigner),args,cfg.scratchFault);
   const committed=lifecycle.read(witness).s.operatorReceipts?.find(r=>r.transactionId===input.approvalId);
   if(!committed||committed.binding!==binding)throw Error('missing committed receipt');
   return outcome(committed,false);
  }catch{return response(409,{status:'blocked_or_interrupted_review_required'});}
 }
 // Fetch handler suitable for the existing private server's router; no listener or scheduler is created.
 async function fetch(request){
  const url=new URL(request.url);if(request.method!=='POST'||url.pathname!=='/private/company-admission')return new Response(JSON.stringify({status:'not_found'}),{status:404,headers:{'cache-control':'no-store'}});
  const reader=request.body?.getReader();let chunks=[],n=0;
  try{if(reader)for(;;){const {done,value}=await reader.read();if(done)break;n+=value.byteLength;if(n>8192){await reader.cancel();return new Response(JSON.stringify({status:'invalid_request'}),{status:413,headers:{'cache-control':'no-store'}});}chunks.push(Buffer.from(value));}}
  catch{return new Response(JSON.stringify({status:'invalid_request'}),{status:400,headers:{'cache-control':'no-store'}});}
  const r=dispatch({method:request.method,path:url.pathname,origin:request.headers.get('origin'),authorization:request.headers.get('authorization'),csrf:request.headers.get('x-csrf-token'),body:Buffer.concat(chunks).toString('utf8')});
  return new Response(JSON.stringify(r.body),{status:r.status,headers:r.headers});
 }
 return {dispatch,fetch};
}
module.exports={endpoint};
