'use strict';
// Mount the existing handler with the exact prior scratch approval fixture, loopback only.
const fs=require('node:fs'),path=require('node:path'),Module=require('node:module');
const {blob}=require('../a02-22-real-economy/retained-runner.cjs');
const filename=path.join(__dirname,'../a02-24-admission-lifecycle/lifecycle.test.cjs'),raw=fs.readFileSync(filename);
if(blob(raw)!=='32f3bcee986711a9b99e0935574cc5d844c562c3')throw Error('prior test pin');
const anchor="test('exact 521 registry and no outbox at genesis'";
const source=raw.toString('utf8').split(anchor);if(source.length!==2)throw Error('fixture anchor');
const body=String.raw`
(async()=>{
const http=require('node:http'),{Readable}=require('node:stream'),{endpoint}=require('../a02-26-operational-admission/operator-endpoint.cjs');
const op=crypto.generateKeyPairSync('ed25519'),now=Date.parse(day+'T12:00:00Z')/1000;
const token=crypto.randomBytes(32).toString('hex'),csrf=crypto.randomBytes(32).toString('hex');
const {state:ignore,trustedApprovalKey,trustedEvidenceKey,...clientArgs}=first;
let witness=w0,failOnce=true,origin,handler;
const listener=http.createServer(async(req,res)=>{
 try{
  if(req.headers.host!==new URL(origin).host){res.writeHead(403);return res.end();}
  if(req.method==='GET'&&req.url==='/scratch'){res.writeHead(200,{'content-type':'text/html','cache-control':'no-store','content-security-policy':"default-src 'none'; connect-src 'self'"});return res.end('<title>Isolated admission fixture</title><h1>Scratch admission</h1>');}
  const request=new Request(origin+req.url,{method:req.method,headers:req.headers,...(['GET','HEAD'].includes(req.method)?{}:{body:Readable.toWeb(req),duplex:'half'})});
  const result=await handler.fetch(request);res.writeHead(result.status,Object.fromEntries(result.headers));res.end(Buffer.from(await result.arrayBuffer()));
 }catch{res.writeHead(400);res.end();}
});
await new Promise((resolve,reject)=>{listener.once('error',reject);listener.listen(0,'127.0.0.1',resolve)});
origin='http://127.0.0.1:'+listener.address().port;
handler=endpoint(l,{mode:'scratch_only',origin,authenticate:t=>t==='Bearer '+token?{actor:'fictional-operator',role:'company_admission_operator',csrf,expiresAt:now+120}:null,resolveApproval:(id,actor)=>id===first.approval.approvalId&&actor==='fictional-operator'?clientArgs:null,getWitness:()=>witness,saveWitness:v=>{witness=v},clock:()=>now,operatorKey:op.publicKey,operatorSigner:op.privateKey,approvalKey:publicKey,evidenceKey:publicKey,outcomeSigner:server.privateKey,scratchFault:{afterLink:()=>{if(failOnce){failOnce=false;throw Error('response loss')}}}});
const input={approvalId:first.approval.approvalId,generation:w0.generation,witnessDigest:w0.digest};
if(process.env.A0227_SERVE==='1'){
 console.log(JSON.stringify({origin,token,csrf,input,publicKey:server.publicKey.export({type:'spki',format:'der'}).toString('base64'),scope:'local synthetic credentials only'}));
 await new Promise(resolve=>{process.once('SIGTERM',resolve);process.once('SIGINT',resolve)});
}else{
 const headers={origin,authorization:'Bearer '+token,'x-csrf-token':csrf,'content-type':'application/json'};
 const post=(over={},payload=input)=>fetch(origin+'/private/company-admission',{method:'POST',headers:{...headers,...over},body:JSON.stringify(payload)});
 assert.equal((await fetch(origin+'/private/company-admission')).status,404);console.log('PASS loopback HTTP route method denial');
 assert.equal((await post({authorization:'Bearer bad'})).status,403);assert.equal((await post({'x-csrf-token':'bad'})).status,403);assert.equal((await post({origin:'https://other.invalid'})).status,403);console.log('PASS HTTP session, CSRF and origin denial');
 assert.equal((await post({}, {...input,extra:'x'.repeat(9000)})).status,413);assert.equal((await post({}, {...input,operatorKey:'forged'})).status,400);console.log('PASS HTTP body and trust injection bounds');
 assert.equal((await post()).status,409);assert.equal(l.read(w0).h.generation,1);assert.equal(witness.generation,0);console.log('PASS interrupted response after actual journal commit');
 const responses=await Promise.all([post(),post(),post()]);assert.ok(responses.every(r=>r.status===200));const outcomes=await Promise.all(responses.map(r=>r.json()));for(const o of outcomes){assert.ok(life.verify(o,server.publicKey));assert.ok(life.verify(o.body.projection,server.publicKey));assert.equal(o.body.receipt.actor,'fictional-operator');assert.equal(o.body.receipt.generation,1);assert.equal(o.body.replayed,true);assert.equal(o.body.witness.digest,witness.digest);}
 assert.equal(l.read(witness).s.registry.listings.length,522);assert.equal(l.read(witness).s.operatorReceipts.length,1);console.log('PASS three concurrent HTTP replays return signed single-admission outcome');
 assert.equal((await post({}, {...input,generation:1})).status,409);console.log('PASS HTTP conflicting witness rejected');
 console.log(JSON.stringify({node:process.version,checks:6,benchmark:521,listed:522,admissions:1,providerRequests:0,scope:'native loopback HTTP scratch; not production auth'}));
}
await new Promise(resolve=>listener.close(resolve));fs.rmSync(dir,{recursive:true,force:true});
})().catch(e=>{console.error(e);process.exit(1)});
`;
// The prior fixture prefix opens a synchronous try block; move setup inside an async wrapper
// without changing its signed approval generation or journal implementation.
const prefix=source[0].replace('try{fs.writeFileSync','fs.writeFileSync');
const mod=new Module(filename,module);mod.filename=filename;mod.paths=module.paths;mod._compile(prefix+body,filename);
