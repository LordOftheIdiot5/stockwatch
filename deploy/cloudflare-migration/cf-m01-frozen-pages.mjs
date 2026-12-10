// Exact independently reviewed historical receipt only; never an operational gate.
import {createHash} from 'node:crypto';
import {verifyHistoricalPages} from './cf-m01-historical-pages.mjs';
const PIN='067c6c3d51615f01a14b87fe6db45210bbf442e04cfaa5215466738e37b6eb37';
export function reviewFrozenPages(raw){
 if(!Buffer.isBuffer(raw)||raw.length!==73281)throw Error('unreviewed historical receipt');
 // Copy before both hashing and parsing so callers cannot mutate a shared buffer.
 const snapshot=Buffer.from(raw);
 if(createHash('sha256').update(snapshot).digest('hex')!==PIN)throw Error('unreviewed historical receipt');
 const result=verifyHistoricalPages(JSON.parse(snapshot.toString('utf8')));
 return {...result,scope:'immutable_reviewed_historical_receipt',receiptSha256:PIN,authorizesExecution:false};
}
