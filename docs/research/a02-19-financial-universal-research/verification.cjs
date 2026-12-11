'use strict';
const assert=require('node:assert/strict');
const {createHash,generateKeyPairSync,sign,verify}=require('node:crypto');
const {performance}=require('node:perf_hooks');
const {plan,checkBytes,canonicalPath}=require('./research.cjs');
const digest=b=>createHash('sha256').update(b).digest('hex');
const bytes=x=>Buffer.from(JSON.stringify(x));
const reject=m=>{throw Error(m);};
function manifest(entries,excluded){plan(entries,excluded);return digest(bytes([entries.map(e=>[e.path,e.size,e.sha256]).sort((a,b)=>a[0]<b[0]?-1:a[0]>b[0]?1:0),[...excluded].sort()]));}
function verifyProof(proof,signature,key,expected){
  const fields=['repositoryId','workflowId','runId','runAttempt','jobId','artifactId','headSha','artifactSha256','manifestSha256','deploymentId','immutableOrigin'];
  if(!proof||Object.keys(proof).length!==fields.length||fields.some(k=>!Object.hasOwn(proof,k)||proof[k]!==expected[k]))reject('proof identity mismatch');
  if(fields.slice(0,6).some(k=>!Number.isSafeInteger(proof[k])||proof[k]<1)||! /^[a-f0-9]{40}$/.test(proof.headSha)||! /^[a-f0-9]{64}$/.test(proof.artifactSha256)||! /^[a-f0-9]{64}$/.test(proof.manifestSha256)||typeof proof.deploymentId!=='string'||!proof.deploymentId)reject('proof fields');
  const u=new URL(proof.immutableOrigin);if(u.protocol!=='https:'||u.username||u.password||u.search||u.hash||!u.pathname.endsWith('/'))reject('origin');
  if(!verify(null,bytes(fields.map(k=>proof[k])),key,signature))reject('invalid deployment signature');
  return digest(bytes(fields.map(k=>proof[k])));
}
// Offline state machine. Transport and durable trusted ledger are deliberately external.
function session({entries,excluded,proof,signature,key,expected,clock=()=>performance.now(),deadlineMs=900000}){
  const budget=plan(entries,excluded);const binding=verifyProof(proof,signature,key,expected);
  if(proof.manifestSha256!==manifest(entries,excluded))reject('wrong manifest');
  const immutableOrigin=proof.immutableOrigin;
  if(!Number.isSafeInteger(deadlineMs)||deadlineMs<1||deadlineMs>900000)reject('deadline');
  const start=clock();if(!Number.isFinite(start))reject('clock');
  const paths=new Map([...entries.map(e=>[e.path,{...e,excluded:false}]),...excluded.map(path=>[path,{path,size:0,excluded:true}])]);
  const records=new Map();let requests=0,reserved=0,pending=null,failed=false,last=start;
  function time(){const t=clock();if(!Number.isFinite(t)||t<last||t-start>=deadlineMs){failed=true;reject('deadline or clock');}last=t;}
  function begin(path){time();if(failed||pending)reject('held/pending');canonicalPath(path);const e=paths.get(path);if(!e)reject('unknown path');const r=records.get(path);if(r&&(r.status!=='transient'||r.attempts>=2))reject('no retry');const cap=e.excluded?0:e.size+1;if(++requests>budget.requests||(reserved+=cap)>budget.bytes){failed=true;reject('budget');}pending={path,attempt:(r?.attempts??0)+1,cap};return {...pending,url:immutableOrigin+path,binding};}
  function finish({path,attempt,generation,responseUrl,status,body,error}){time();if(failed||!pending||path!==pending.path||attempt!==pending.attempt)reject('unexpected response');const e=paths.get(path);const current=pending;pending=null;const record={attempts:current.attempt,status:'failed'};records.set(path,record);
    if(generation!==binding||responseUrl!==immutableOrigin+path){failed=true;reject('generation or redirect');}
    if(body!==undefined&&(!Buffer.isBuffer(body)||body.length>current.cap)){failed=true;reject('body bound');}
    if(error==='timeout'||error==='connection_reset'||[429,502,503,504].includes(status)){if(current.attempt>=2){failed=true;return 'failed';}record.status='transient';return 'transient';}
    if(error||!(e.excluded?([404,410].includes(status)&&body===undefined):(status===200&&checkBytes(e,body)))){failed=true;return 'failed';}
    record.status='verified';return 'verified';
  }
  function receipt(){return {binding,requests,reserved,pending:pending?{...pending}:null,records:[...records].map(([path,r])=>({path,...r})),complete:!failed&&!pending&&records.size===paths.size&&[...records.values()].every(r=>r.status==='verified'),recovery:'restart_requires_new_authenticated_budget; no unchecked journal resume',executionAuthorized:false,publicationAuthorized:false};}
  return {begin,finish,receipt};
}
module.exports={manifest,verifyProof,session};
if(require.main===module){
  const {publicKey,privateKey}=generateKeyPairSync('ed25519'),body=Buffer.from('abc'),entries=[{path:'data/a.json',size:3,sha256:digest(body)}],excluded=['private/a'];
  const proof={repositoryId:1,workflowId:2,runId:3,runAttempt:1,jobId:4,artifactId:5,headSha:'a'.repeat(40),artifactSha256:'b'.repeat(64),manifestSha256:manifest(entries,excluded),deploymentId:'fixture',immutableOrigin:'https://example.invalid/deployment/'};
  const sig=sign(null,bytes(Object.values(proof)),privateKey),options={entries,excluded,proof,signature:sig,key:publicKey,expected:{...proof}};
  let n=0;function test(name,f){f();n++;console.log('PASS '+name);}
  function response(s,path,over={}){const x=s.begin(path);return s.finish({path,attempt:x.attempt,generation:x.binding,responseUrl:x.url,status:200,body,...over});}
  test('signed exact generation and complete manifest',()=>{const s=session(options);assert.equal(response(s,entries[0].path),'verified');assert.equal(response(s,excluded[0],{status:404,body:undefined}),'verified');assert(s.receipt().complete);});
  test('tampered identity rejected',()=>assert.throws(()=>session({...options,proof:{...proof,runId:99}})));
  test('untrusted signature rejected',()=>assert.throws(()=>session({...options,signature:Buffer.alloc(64)})));
  test('changed manifest rejected',()=>assert.throws(()=>session({...options,entries:[{...entries[0],size:4}]})));
  test('mixed generation rejected',()=>{const s=session(options);assert.throws(()=>response(s,entries[0].path,{generation:'other'}));assert(!s.receipt().complete);});
  test('only transient retry; completed path never retried',()=>{const s=session(options);assert.equal(response(s,entries[0].path,{status:503,body:undefined}),'transient');assert.equal(response(s,entries[0].path),'verified');assert.throws(()=>s.begin(entries[0].path));});
  test('two transient attempts maximum',()=>{const s=session(options);response(s,entries[0].path,{error:'timeout',body:undefined});assert.equal(response(s,entries[0].path,{error:'timeout',body:undefined}),'failed');assert.throws(()=>s.begin(entries[0].path));});
  test('permanent hash mismatch holds',()=>{const s=session(options);assert.equal(response(s,entries[0].path,{body:Buffer.from('abd')}),'failed');assert.throws(()=>s.begin(excluded[0]));});
  test('oversize and excluded body rejected',()=>{assert.throws(()=>response(session(options),entries[0].path,{body:Buffer.from('abcde')}));assert.throws(()=>response(session(options),excluded[0],{status:404}));});
  test('deadline and pending recovery fail closed',()=>{let t=0;const s=session({...options,clock:()=>t,deadlineMs:20});s.begin(entries[0].path);assert(!s.receipt().complete);assert.throws(()=>s.begin(excluded[0]));t=20;assert.throws(()=>s.begin(excluded[0]));});
  test('post-verification origin mutation cannot redirect session',()=>{const mutable={...proof};const s=session({...options,proof:mutable});mutable.immutableOrigin='https://example.invalid/other/';const x=s.begin(entries[0].path);assert.equal(x.url,proof.immutableOrigin+entries[0].path);});
  console.log(`${n}/${n} native offline verifier fixture tests passed`);
}
