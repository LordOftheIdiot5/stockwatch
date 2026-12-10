import test from 'node:test';
import assert from 'node:assert/strict';
import {generateKeyPairSync,sign,createHash} from 'node:crypto';
import {spawnSync,spawn} from 'node:child_process';
import {mkdtempSync,rmSync,unlinkSync,writeFileSync} from 'node:fs';
import {tmpdir} from 'node:os';
import {join} from 'node:path';
import {fileURLToPath} from 'node:url';
import {consumeSignedReview} from './cf-m01-compose-ticket.mjs';
const root=fileURLToPath(new URL('.',import.meta.url));
const controller=generateKeyPairSync('ed25519'),owner=generateKeyPairSync('ed25519');
const now=1800000000000;
const trust={controllerKey:controller.publicKey,ownerKey:owner.publicKey,now,base:'a'.repeat(40),head:'b'.repeat(40),tree:'c'.repeat(40),contract:'d'.repeat(64)};
const seal=(x,key)=>{const bytes=Buffer.from(JSON.stringify(x));return {bytes,signature:sign(null,bytes,key.privateKey)};};
function fixture(run=123,attempt=2,evidence='e'.repeat(64)){
 const review=seal({kind:'review',repo:1345480681,consumer:'production-health',workflow:341638522,run,attempt,base:trust.base,head:trust.head,tree:trust.tree,contract:trust.contract,evidence,preflight:'exact_research_batch_candidate',completion:'executed_step_review_candidate',observed:now-10000},controller);
 const digest=createHash('sha256').update(review.bytes).digest('hex');
 const approval=seal({kind:'approval',reviewDigest:digest,approved:now-5000,expires:now+10000},owner);
 const final=seal({kind:'final',reviewDigest:digest,run,attempt,head:trust.head,claim:'new_review_claim',observed:now-1000},controller);
 return {ticket:{review,approval,final},request:{repo:1345480681,consumer:'production-health',run,workflow:341638522,attempt,head:trust.head,digest}};
}
function py(code,...args){const r=spawnSync('/usr/bin/python3',['-B','-c',code,...args],{cwd:root,encoding:'utf8'});assert.equal(r.status,0,r.stderr);return r.stdout.trim();}
function setup(t,migrate=true){const dir=mkdtempSync(join(tmpdir(),'review-store-'));t.after(()=>rmSync(dir,{recursive:true,force:true}));const path=join(dir,'claims.db');py('from cf_m01_claim_ledger import initialize_review_ledger; import sys; initialize_review_ledger(sys.argv[1])',path);if(migrate)py('from cf_m01_ticket_store import initialize_ticket_store; import sys; initialize_ticket_store(sys.argv[1])',path);return path;}
function claim(path,r){return JSON.parse(py('from cf_m01_claim_ledger import review_claim; import sys,json; r=json.loads(sys.argv[2]); print(json.dumps(review_claim(sys.argv[1],repository_id=r["repo"],workflow_id=r["workflow"],run_id=r["run"],attempt=r["attempt"],consumer=r["consumer"],head_sha=r["head"],evidence_sha256=r["digest"])))',path,JSON.stringify(r))).decision;}
function check(ticket,path,expected,t=trust){const result=consumeSignedReview(ticket,t,path);assert.equal(result.decision,expected);assert.equal(result.authorizesExecution,false);}
test('actual ledger claim and signed ticket composed; replay held',t=>{const path=setup(t),f=fixture();assert.equal(claim(path,f.request),'new_review_claim');check(f.ticket,path,'consumed_review_ticket');check(f.ticket,path,'duplicate_ticket_hold');});
test('signed new claim statement alone is insufficient',t=>{const path=setup(t),f=fixture();check(f.ticket,path,'missing_or_conflicting_claim_hold');assert.equal(claim(path,f.request),'new_review_claim');check(f.ticket,path,'consumed_review_ticket');});
test('wrong digest in real claim rejected',t=>{const path=setup(t),f=fixture();claim(path,{...f.request,digest:'f'.repeat(64)});check(f.ticket,path,'missing_or_conflicting_claim_hold');});
test('wrong attempt in real claim rejected',t=>{const path=setup(t),f=fixture();claim(path,{...f.request,attempt:1});check(f.ticket,path,'missing_or_conflicting_claim_hold');});
test('changed signed evidence cannot reuse run',t=>{const path=setup(t),f=fixture();claim(path,f.request);check(f.ticket,path,'consumed_review_ticket');check(fixture(123,2,'f'.repeat(64)).ticket,path,'missing_or_conflicting_claim_hold');});
test('separate verified run can be reviewed independently',t=>{const path=setup(t);for(const run of [123,124]){const f=fixture(run);claim(path,f.request);check(f.ticket,path,'consumed_review_ticket');}});
test('invalid signature does not consume legitimate claim',t=>{const path=setup(t),f=fixture();claim(path,f.request);const bad={...f.ticket,approval:{...f.ticket.approval,signature:Buffer.alloc(64)}};check(bad,path,'hold');check(f.ticket,path,'consumed_review_ticket');});
test('expired approval does not consume claim',t=>{const path=setup(t),f=fixture();claim(path,f.request);check(f.ticket,path,'hold',{...trust,now:now+10000});check(f.ticket,path,'consumed_review_ticket');});
test('null input held',()=>check(null,'/unused','hold'));
test('missing ledger held without recreation',t=>{const path=setup(t),f=fixture();unlinkSync(path);check(f.ticket,path,'ticket_store_unavailable_hold');assert.throws(()=>py('import pathlib,sys; assert pathlib.Path(sys.argv[1]).exists()',path));});
test('corrupt ledger held',t=>{const path=setup(t),f=fixture();writeFileSync(path,'invalid sqlite');check(f.ticket,path,'ticket_store_unavailable_hold');});
test('unmigrated ledger held; explicit migration works',t=>{const path=setup(t,false),f=fixture();claim(path,f.request);check(f.ticket,path,'ticket_store_unavailable_hold');py('from cf_m01_ticket_store import initialize_ticket_store; import sys; initialize_ticket_store(sys.argv[1])',path);check(f.ticket,path,'consumed_review_ticket');});
test('schema reinitialization cannot reset consumption',t=>{const path=setup(t),f=fixture();claim(path,f.request);check(f.ticket,path,'consumed_review_ticket');assert.throws(()=>py('from cf_m01_ticket_store import initialize_ticket_store; import sys; initialize_ticket_store(sys.argv[1])',path));check(f.ticket,path,'duplicate_ticket_hold');});
test('relative path held',()=>check(fixture().ticket,'claims.db','hold'));
test('concurrent store transactions: one consumption, remaining duplicates',async t=>{const path=setup(t),f=fixture();claim(path,f.request);const results=await Promise.all(Array.from({length:8},()=>new Promise((resolve,reject)=>{const p=spawn('/usr/bin/python3',['-I','-B',join(root,'cf_m01_ticket_store.py'),path]);let out='';p.stdout.on('data',b=>out+=b);p.on('error',reject);p.on('close',code=>{if(code!==0)return reject(Error('child failed'));try{resolve(JSON.parse(out));}catch(e){reject(e);}});p.stdin.end(JSON.stringify(f.request));})));assert.equal(results.filter(r=>r.decision==='consumed_review_ticket').length,1);assert.equal(results.filter(r=>r.decision==='duplicate_ticket_hold').length,7);assert.ok(results.every(r=>r.authorizesExecution===false));});
