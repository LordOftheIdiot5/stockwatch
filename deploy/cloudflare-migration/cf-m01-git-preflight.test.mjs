import test from 'node:test';
import assert from 'node:assert/strict';
import {createHash} from 'node:crypto';
import {execFileSync} from 'node:child_process';
import {mkdtempSync,writeFileSync,rmSync} from 'node:fs';
import {tmpdir} from 'node:os';
import {join} from 'node:path';
import {reviewPinnedPush,reviewFrozenFinancePush} from './cf-m01-git-preflight.mjs';
const cwd=mkdtempSync(join(tmpdir(),'cf-m01-preflight-'));
const git=(...args)=>execFileSync('/usr/bin/git',args,{cwd,stdio:['ignore','pipe','pipe']}).toString().trim();
const blob=b=>createHash('sha1').update('blob '+b.length+'\0').update(b).digest('hex');
try{
 git('init','-q','--object-format=sha1');git('config','user.email','test@example.invalid');git('config','user.name','Offline Test');
 writeFileSync(join(cwd,'original.json'),'original');git('add','.');git('commit','-qm','base');const before=git('rev-parse','HEAD'),baseTree=git('rev-parse','HEAD^{tree}');
 const entries=[];for(let i=0;i<84;i++){const path='review-'+i+'.json',b=Buffer.from('fixture '+i);writeFileSync(join(cwd,path),b);entries.push({path,sha:blob(b),mode:'100644'});}
 git('add','.');git('commit','-qm','stage');const stagingCommit=git('rev-parse','HEAD'),stagingTree=git('rev-parse','HEAD^{tree}');
 const after=git('commit-tree',stagingTree,'-p',before,'-m','different commit with same tree');
 const unrelated=git('commit-tree',stagingTree,'-m','unrelated same tree');
 writeFileSync(join(cwd,'original.json'),'changed');git('add','.');git('commit','-qm','mixed');const mixed=git('rev-parse','HEAD');
 git('reset','--hard',stagingCommit);git('update-index','--chmod=+x',entries[0].path);git('commit','-qm','mode');const wrongMode=git('rev-parse','HEAD');
 git('reset','--hard',stagingCommit);git('rm',entries[0].path);git('commit','-qm','partial');const partial=git('rev-parse','HEAD');
 git('reset','--hard',stagingCommit);writeFileSync(join(cwd,entries[0].path),'different');git('add','.');git('commit','-qm','blob');const wrongBlob=git('rev-parse','HEAD');
 const contractBytes=Buffer.from(JSON.stringify({schemaVersion:1,baseCommit:before,stagingCommit,entries}));
 const trust={contractBlob:blob(contractBytes),baseCommit:before,baseTree,stagingCommit,stagingTree};
 const input=()=>({cwd,eventName:'push',event:{repository:{id:1345480681,full_name:'LordOftheIdiot5/stockwatch'},ref:'refs/heads/main',before,after,created:false,deleted:false,forced:false},checkoutSha:after,contractBytes:Buffer.from(contractBytes),trust:{...trust}});
 const decision=(mut=()=>{})=>{const x=input();mut(x);return reviewPinnedPush(x)};
 const assertHold=mut=>{const r=decision(mut);assert.equal(r.decision,'hold');assert.equal(r.authorizesExecution,false)};
 const setAfter=(x,sha)=>{x.event.after=x.checkoutSha=sha};
 test('actual Git tree and 84 additions, distinct merge commit accepted only for review',()=>{assert.notEqual(after,stagingCommit);const r=decision();assert.equal(r.decision,'exact_research_batch_candidate');assert.equal(r.afterTree,stagingTree);assert.equal(r.verifiedChanges,84);assert.equal(r.authorizesExecution,false)});
 test('caller supplied diff ignored',()=>assert.equal(decision(x=>{x.event.changes=[{path:'forged'}];x.event.complete=false}).verifiedChanges,84));
 for(const [name,mut] of [
 ['stale base',x=>x.event.before=stagingCommit],['wrong repository ID',x=>x.event.repository.id++],['wrong repository name',x=>x.event.repository.full_name='wrong/repo'],['forced push',x=>x.event.forced=true],['created ref',x=>x.event.created=true],['deleted ref',x=>x.event.deleted=true],['tag push',x=>x.event.ref='refs/tags/v1'],['wrong event',x=>x.eventName='pull_request'],['checkout mismatch',x=>x.checkoutSha=stagingCommit],['missing object',x=>setAfter(x,'a'.repeat(40))],['unrelated same tree',x=>setAfter(x,unrelated)],['mixed change',x=>setAfter(x,mixed)],['wrong mode',x=>setAfter(x,wrongMode)],['partial batch',x=>setAfter(x,partial)],['wrong blob',x=>setAfter(x,wrongBlob)],['mutated contract bytes',x=>x.contractBytes[0]^=1],['wrong base tree pin',x=>x.trust.baseTree='b'.repeat(40)],['wrong projected tree pin',x=>x.trust.stagingTree='b'.repeat(40)],['wrong staging identity pin',x=>x.trust.stagingCommit='b'.repeat(40)]
 ])test(name,()=>assertHold(mut));
 test('fixed production-review wrapper does not accept synthetic caller pins',()=>{const x=input();assert.equal(reviewFrozenFinancePush(x).reason,'base_requires_reacceptance')});
 test('fixed original contract holds current main before reading any local objects',()=>{const x=input();x.event.before='37b103c29772ed95d913f8cdb9f9cb1ccfed2268';assert.equal(reviewFrozenFinancePush(x).reason,'base_requires_reacceptance')});
 test('review does not change object store head',()=>{const head=git('rev-parse','HEAD');decision();assert.equal(git('rev-parse','HEAD'),head)});
}finally{
 // Tests above run synchronously only after registration; clean after all tests.
 test.after(()=>rmSync(cwd,{recursive:true,force:true}));
}
