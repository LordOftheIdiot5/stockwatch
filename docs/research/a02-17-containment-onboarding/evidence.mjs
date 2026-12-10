import {createHash,verify} from 'node:crypto';
import {canonical,digest} from './admission.mjs';
const need=(ok,m)=>{if(!ok)throw Error(m)};
const sha=b=>createHash('sha256').update(b).digest('hex');
const utc=x=>typeof x==='string'&&/^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}Z$/.test(x)&&Number.isFinite(Date.parse(x))&&new Date(x).toISOString()===x.replace('Z','.000Z');
// Offline validation only. The independent key and last witnessed checkpoint must be obtained outside the archive restore domain.
export function inspect({task,raw,receipt,policy,policyPin,checkpoint,signature,publicKey,witness,now}){
 need(digest(policy)===policyPin,'policy pin');need(utc(now)&&utc(policy.validFrom)&&utc(policy.reviewUntil)&&policy.validFrom<=now&&now<policy.reviewUntil,'policy expired');
 need(policy.collect===true&&policy.retainPrivate===true&&policy.deriveResearch===true&&policy.redistributeCommercial===false,'review rights scope');
 need(Buffer.isBuffer(raw)&&raw.length>0&&raw.length<=policy.maxBytes&&receipt.byteLength===raw.length&&sha(raw)===receipt.sha256,'object bytes');
 need(receipt.taskId===task.taskId&&receipt.taskDigest===digest(task)&&receipt.policyDigest===policyPin&&receipt.source===policy.source&&policy.urls.includes(receipt.url)&&utc(receipt.retrieved)&&policy.validFrom<=receipt.retrieved&&receipt.retrieved<=now,'receipt binding');
 need(checkpoint.namespace===witness.namespace&&checkpoint.epoch===witness.epoch&&Number.isSafeInteger(checkpoint.sequence)&&checkpoint.sequence===witness.sequence+1&&checkpoint.previous===witness.digest&&checkpoint.receiptDigest===digest(receipt),'checkpoint continuity');
 need(typeof signature==='string'&&verify(null,Buffer.from(canonical(checkpoint)),publicKey,Buffer.from(signature,'base64')),'checkpoint signature');
 return {receiptDigest:digest(receipt),checkpointDigest:digest(checkpoint),integrity:'offline_fixture_verified',executionAuthorized:false,publicationAuthorized:false,productionAuthorized:false};
}
