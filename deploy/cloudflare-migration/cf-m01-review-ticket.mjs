// Research-only signed review ticket. No live keys, I/O, effects or execution authority.
import {createHash, verify, KeyObject} from 'node:crypto';
const RID=1345480681, WID=341638522, PURPOSE='production-health';
const hex=(x,n)=>typeof x==='string'&&x.length===n&&/^[a-f0-9]+$/.test(x)&&!/^0+$/.test(x);
const positive=x=>Number.isSafeInteger(x)&&x>0;
const digest=b=>createHash('sha256').update(b).digest('hex');
const hold=reason=>({decision:'hold',reason,authorizesExecution:false});
const fields={review:['kind','repo','consumer','workflow','run','attempt','base','head','tree','contract','evidence','preflight','completion','observed'],approval:['kind','reviewDigest','approved','expires'],final:['kind','reviewDigest','run','attempt','head','claim','observed']};
function decode(envelope,key,kind){
 if(!Buffer.isBuffer(envelope?.bytes)||envelope.bytes.length>8192||!Buffer.isBuffer(envelope.signature)||envelope.signature.length!==64)throw Error('envelope');
 const bytes=Buffer.from(envelope.bytes),signature=Buffer.from(envelope.signature);
 if(!verify(null,bytes,key,signature))throw Error('signature');
 const x=JSON.parse(bytes.toString('utf8'));
 if(!x||x.kind!==kind||!bytes.equals(Buffer.from(JSON.stringify(Object.fromEntries(fields[kind].map(k=>[k,x[k]])))))||Object.keys(x).length!==fields[kind].length)throw Error('noncanonical');
 return {x,hash:digest(bytes)};
}
// The caller MUST provide protected pins, distinct role keys and trusted clock.
// This function is not a trusted bootstrap, ledger reader or actual Git/API verifier.
export function reviewTicket({review,approval,final},trust){
 try{
  const {controllerKey,ownerKey,now,base,head,tree,contract}=trust;
  if(![controllerKey,ownerKey].every(k=>k instanceof KeyObject&&k.type==='public'&&k.asymmetricKeyType==='ed25519')||controllerKey.export({type:'spki',format:'der'}).equals(ownerKey.export({type:'spki',format:'der'}))||!positive(now)||![base,head,tree].every(x=>hex(x,40))||base===head||!hex(contract,64))return hold('invalid_trust');
  const {x:r,hash}=decode(review,controllerKey,'review');
  if(r.repo!==RID||r.consumer!==PURPOSE||r.workflow!==WID||!positive(r.run)||!positive(r.attempt)||r.base!==base||r.head!==head||r.tree!==tree||r.contract!==contract||!hex(r.evidence,64)||r.preflight!=='exact_research_batch_candidate'||r.completion!=='executed_step_review_candidate'||!positive(r.observed)||r.observed>now||now-r.observed>300000)return hold('invalid_review');
  const {x:a}=decode(approval,ownerKey,'approval');
  if(a.reviewDigest!==hash||!positive(a.approved)||!positive(a.expires)||a.approved<r.observed||a.approved>now||a.expires<=a.approved||a.expires>r.observed+300000||now>=a.expires)return hold('invalid_approval');
  const {x:f}=decode(final,controllerKey,'final');
  if(f.reviewDigest!==hash||f.run!==r.run||f.attempt!==r.attempt||f.head!==r.head||f.claim!=='new_review_claim'||!positive(f.observed)||f.observed<a.approved||f.observed>now||now-f.observed>30000)return hold('invalid_final_observation');
  return {decision:'signed_review_candidate',reviewDigest:hash,authorizesExecution:false};
 }catch{return hold('invalid_signed_evidence');}
}
