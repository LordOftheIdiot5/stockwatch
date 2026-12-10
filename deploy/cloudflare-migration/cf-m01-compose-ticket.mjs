// Research-only composition. Protected caller and local filesystem are assumed.
import {spawnSync} from 'node:child_process';
import {fileURLToPath} from 'node:url';
import {reviewTicket} from './cf-m01-review-ticket.mjs';
const helper=fileURLToPath(new URL('./cf_m01_ticket_store.py',import.meta.url));
const decisions=new Set(['consumed_review_ticket','duplicate_ticket_hold','conflicting_ticket_hold','missing_or_conflicting_claim_hold','invalid_request_hold','ticket_store_unavailable_hold']);
const hold=reason=>({decision:'hold',reason,authorizesExecution:false});
export function consumeSignedReview(input,trust,path){
 try{
  // Copy the actual signed bytes once. No unverified caller-supplied identity reaches the store.
  const snapshot=Object.fromEntries(['review','approval','final'].map(k=>{
   const e=input[k];
   if(!Buffer.isBuffer(e?.bytes)||e.bytes.length>8192||!Buffer.isBuffer(e.signature)||e.signature.length!==64)throw Error('envelope');
   return [k,{bytes:Buffer.from(e.bytes),signature:Buffer.from(e.signature)}];
  }));
  const verified=reviewTicket(snapshot,trust);
  if(verified.decision!=='signed_review_candidate'||verified.authorizesExecution!==false)return hold('ticket_not_verified');
  if(typeof path!=='string'||!path.startsWith('/')||path.includes('\0'))return hold('invalid_store_path');
  const r=JSON.parse(snapshot.review.bytes.toString('utf8'));
  const request={repo:r.repo,consumer:r.consumer,run:r.run,workflow:r.workflow,attempt:r.attempt,head:r.head,digest:verified.reviewDigest};
  const child=spawnSync('/usr/bin/python3',['-I','-B',helper,path],{input:JSON.stringify(request),encoding:'utf8',env:{PATH:'/usr/bin:/bin',HOME:'/nonexistent',LANG:'C.UTF-8'},timeout:5000,maxBuffer:8192});
  if(child.error||child.status!==0||child.signal)return hold('store_result_unknown');
  const result=JSON.parse(child.stdout);
  if(!decisions.has(result?.decision)||result.authorizesExecution!==false)return hold('store_result_unknown');
  return {decision:result.decision,reviewDigest:verified.reviewDigest,authorizesExecution:false};
 }catch{return hold('invalid_composed_input_or_store_result');}
}
