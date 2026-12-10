import test from 'node:test';
import assert from 'node:assert/strict';
import {readFileSync} from 'node:fs';
import {reviewFrozenPages} from './cf-m01-frozen-pages.mjs';
const raw=readFileSync(new URL('./cf-m01-historical-pages-receipt.json',import.meta.url));
const encode=x=>Buffer.from(JSON.stringify(x,null,2)+'\n');
const mutate=fn=>{const x=JSON.parse(raw);fn(x);return encode(x)};
test('exact reviewed receipt only',()=>{
 const x=reviewFrozenPages(raw);
 assert.equal(x.scope,'immutable_reviewed_historical_receipt');
 assert.equal(x.publicReadbackReported,190);assert.equal(x.protectedReadbackReported,6);
 assert.equal(x.ignoredEarlierSuccesses,2);assert.equal(x.authorizesExecution,false);
 assert.equal(x.artifactBytesIndependentlyVerified,false);
});
const changes=[
 ['duplicate nonrequired step number',x=>x.job.steps[0].number=7],
 ['missing job identity',x=>delete x.job.id],
 ['coherent substituted attempt',x=>x.run.run_attempt=x.job.run_attempt=2],
 ['unrelated workflow name and event',x=>{x.run.event='pull_request';x.run.name='Not Pages'}],
 ['substituted valid artifact digest',x=>x.artifact.digest='sha256:'+'a'.repeat(64)],
 ['forged path and matching log',x=>{const p=x.contract.publicPaths[0];x.contract.publicPaths[0]='forged.html';x.log=x.log.replaceAll(p,'forged.html')}],
 ['garbage in final dictionary',x=>{const i=x.log.lastIndexOf('}');x.log=x.log.slice(0,i)+' GARBAGE'+x.log.slice(i)}],
 ['success after cleanup',x=>{const l=x.log.split('\n');l.splice(l.length-1,0,'Post job cleanup.');x.log=l.join('\n')}],
 ['only predeployment success lines',x=>x.log=x.log.split('\n').slice(0,-1).join('\n')],
 ['changed scope',x=>x.scope='operational approval']
];
for(const [name,fn] of changes)test(name,()=>assert.throws(()=>reviewFrozenPages(mutate(fn)),/unreviewed historical receipt/));
test('wrong input type',()=>assert.throws(()=>reviewFrozenPages(JSON.parse(raw)),/unreviewed historical receipt/));
test('same length byte mutation',()=>{const x=Buffer.from(raw);x[0]^=1;assert.throws(()=>reviewFrozenPages(x),/unreviewed historical receipt/)});
test('returned result cannot mutate next result',()=>{const x=reviewFrozenPages(raw);x.authorizesExecution=true;assert.equal(reviewFrozenPages(raw).authorizesExecution,false)});
