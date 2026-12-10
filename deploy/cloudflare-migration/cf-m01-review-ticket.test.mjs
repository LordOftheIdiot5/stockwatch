import test from 'node:test';
import assert from 'node:assert/strict';
import {generateKeyPairSync,sign,createHash} from 'node:crypto';
import {reviewTicket} from './cf-m01-review-ticket.mjs';
const controller=generateKeyPairSync('ed25519'),owner=generateKeyPairSync('ed25519');
const rogue=generateKeyPairSync('ed25519');
const now=1800000000000;
const trust={controllerKey:controller.publicKey,ownerKey:owner.publicKey,now,base:'a'.repeat(40),head:'b'.repeat(40),tree:'c'.repeat(40),contract:'d'.repeat(64)};
const seal=(x,key)=>{const bytes=Buffer.from(JSON.stringify(x));return {bytes,signature:sign(null,bytes,key.privateKey)};};
const hash=x=>createHash('sha256').update(x.bytes).digest('hex');
function fixture({r={},a={},f={},rk=controller,ak=owner,fk=controller}={}){
 const review=seal({kind:'review',repo:1345480681,consumer:'production-health',workflow:341638522,run:123,attempt:2,base:trust.base,head:trust.head,tree:trust.tree,contract:trust.contract,evidence:'e'.repeat(64),preflight:'exact_research_batch_candidate',completion:'executed_step_review_candidate',observed:now-10000,...r},rk);
 const approval=seal({kind:'approval',reviewDigest:hash(review),approved:now-5000,expires:now+10000,...a},ak);
 const final=seal({kind:'final',reviewDigest:hash(review),run:123,attempt:2,head:trust.head,claim:'new_review_claim',observed:now-1000,...f},fk);
 return {review,approval,final};
}
function check(x,t=trust,want='hold'){const result=reviewTicket(x,t);assert.equal(result.decision,want);assert.equal(result.authorizesExecution,false);}
test('valid signatures remain review only',()=>check(fixture(),trust,'signed_review_candidate'));
for(const [name,opts] of [
 ['wrong repo',{r:{repo:1}}],['wrong consumer',{r:{consumer:'esef-bulk'}}],['wrong workflow',{r:{workflow:1}}],['invalid attempt',{r:{attempt:0}}],['wrong base',{r:{base:'f'.repeat(40)}}],['wrong head',{r:{head:'f'.repeat(40)}}],['wrong tree',{r:{tree:'f'.repeat(40)}}],['wrong contract',{r:{contract:'f'.repeat(64)}}],['missing digest',{r:{evidence:null}}],['preflight hold',{r:{preflight:'hold'}}],['completion hold',{r:{completion:'hold'}}],['review expired',{r:{observed:now-300001}}],['future review',{r:{observed:now+1}}],['wrong controller signature',{rk:rogue}],['wrong owner signature',{ak:rogue}],['wrong final signature',{fk:rogue}],['owner digest mismatch',{a:{reviewDigest:'f'.repeat(64)}}],['approval before review',{a:{approved:now-10001}}],['expired approval',{a:{expires:now}}],['long approval',{a:{expires:now+300000}}],['future approval',{a:{approved:now+1}}],['final digest mismatch',{f:{reviewDigest:'f'.repeat(64)}}],['latest rerun',{f:{attempt:3}}],['latest wrong run',{f:{run:124}}],['main advanced',{f:{head:'f'.repeat(40)}}],['duplicate claim',{f:{claim:'duplicate_review_claim'}}],['conflicting claim',{f:{claim:'conflicting_claim_hold'}}],['final before approval',{f:{observed:now-5001}}],['future final',{f:{observed:now+1}}],['unexpected field',{r:{extra:true}}]
])test(name,()=>check(fixture(opts)));
test('stale final even with otherwise valid review and approval',()=>check(fixture({r:{observed:now-50000},a:{approved:now-40000},f:{observed:now-30001}})));
test('same role key rejected',()=>check(fixture(),{...trust,ownerKey:controller.publicKey}));
test('private key rejected',()=>check(fixture(),{...trust,ownerKey:owner.privateKey}));
test('changed protected baseline rejected',()=>check(fixture(),{...trust,base:'f'.repeat(40)}));
test('tampered signed bytes rejected',()=>{const x=fixture();x.review.bytes[10]^=1;check(x);});
test('missing envelope rejected',()=>check({...fixture(),final:null}));
test('wrong signature length rejected',()=>{const x=fixture();x.approval.signature=Buffer.alloc(63);check(x);});
test('signed noncanonical bytes rejected',()=>{const x=fixture();const bytes=Buffer.concat([x.review.bytes,Buffer.from(' ')]);x.review={bytes,signature:sign(null,bytes,controller.privateKey)};check(x);});
test('replayed signed ticket is still not authority',()=>{const x=fixture();check(x,trust,'signed_review_candidate');check(x,trust,'signed_review_candidate');});
