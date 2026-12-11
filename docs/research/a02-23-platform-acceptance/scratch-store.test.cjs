'use strict';
const fs=require('node:fs'),os=require('node:os'),path=require('node:path'),crypto=require('node:crypto'),assert=require('node:assert/strict'),{store,bytes,digest}=require('./scratch-store.cjs');
const root=fs.mkdtempSync(path.join(os.tmpdir(),'a0223-')),keys=crypto.generateKeyPairSync('ed25519');
const make=(generation,previousDigest,tag)=>{const body={scope:'scratch_only',generation,previousDigest,state:{generation,tag,admissionAuthorized:false,executionAuthorized:false,publicationAuthorized:false}};return {body,signature:crypto.sign(null,bytes(body),keys.privateKey).toString('base64')}};
let n=0;const test=(name,f)=>{f();n++;console.log('PASS '+name)};
try{fs.writeFileSync(path.join(root,'SCRATCH_ONLY'),'A02-23 scratch admission\n');const g0=make(0,null,'initial');fs.writeFileSync(path.join(root,'generation-00000000.json'),bytes(g0));const w0={generation:0,digest:digest(g0)},s=store(root,keys.publicKey),a=make(1,w0.digest,'A'),b=make(1,w0.digest,'B');
 test('recover witnessed genesis',()=>assert.equal(s.recover(w0).generation,0));
 test('crash before link leaves genesis',()=>{assert.throws(()=>s.append(a,w0,{beforeLink:()=>{throw Error('interrupt')}}));assert.equal(s.recover(w0).generation,0)});
 test('concurrent writer conflict cannot overwrite',()=>{assert.throws(()=>s.append(a,w0,{beforeLink:()=>s.append(b,w0)}),/concurrent/);assert.equal(s.recover(w0).head.body.state.tag,'B')});
 const w1={generation:1,digest:digest(b)},c=make(2,w1.digest,'C');
 test('stale signed envelope rejected',()=>assert.throws(()=>s.append(a,w0)));
 test('crash after commit recovers committed generation',()=>{assert.throws(()=>s.append(c,w1,{afterLink:()=>{throw Error('interrupt')}}));assert.equal(s.recover(w1).head.body.state.tag,'C')});
 test('wrong external witness rejected',()=>assert.throws(()=>s.recover({generation:1,digest:'0'.repeat(64)})));
 test('wrong signer rejected',()=>assert.throws(()=>store(root,crypto.generateKeyPairSync('ed25519').publicKey).recover(w0)));
 test('rollback missing witnessed head rejected',()=>{fs.unlinkSync(path.join(root,'generation-00000002.json'));assert.throws(()=>s.recover({generation:2,digest:digest(c)}))});
 test('generation gap rejected',()=>{fs.writeFileSync(path.join(root,'generation-00000003.json'),bytes(c));assert.throws(()=>s.recover(w1),/gap/)});
}finally{fs.rmSync(root,{recursive:true,force:true})}
console.log(JSON.stringify({node:process.version,checks:n,scope:'synthetic scratch files and ephemeral Ed25519'}));
