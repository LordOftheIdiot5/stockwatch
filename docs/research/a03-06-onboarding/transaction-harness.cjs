'use strict';
// A03 browser harness mounts A02's exact handler on loopback only.
// Source fixture builder and scratch lifecycle are taken from the pinned native test.
const fs=require('node:fs'),path=require('node:path'),Module=require('node:module'),crypto=require('node:crypto');
const root=path.resolve(__dirname,'../../..'),pins=require('./a0309-endpoint-pins.json');
const blob=b=>crypto.createHash('sha1').update('blob '+b.length+'\0').update(b).digest('hex');
for(const [rel,sha] of Object.entries(pins.modules))if(blob(fs.readFileSync(path.join(root,rel)))!==sha)throw Error('A02 module pin '+rel);
const filename=path.join(root,'docs/research/a02-24-admission-lifecycle/lifecycle.test.cjs');
const raw=fs.readFileSync(filename,'utf8'),anchor="test('exact 521 registry and no outbox at genesis'";
if(raw.split(anchor).length!==2)throw Error('native fixture anchor');
process.argv[2]=path.join(__dirname,'a0309-retained','frozen');process.argv[3]='';process.argv[4]=path.join(__dirname,'a0309-retained','refreshed.json');
const original=raw.slice(0,raw.indexOf(anchor));
const added=String.raw`
const repoRoot=path.resolve(__dirname,'../../..'),uiDir=path.join(repoRoot,'docs/research/a03-06-onboarding'),http=require('node:http'),{execFile}=require('node:child_process'),{promisify}=require('node:util');
const {endpoint}=require('../a02-26-operational-admission/operator-endpoint.cjs'),{existingCaller}=require('../a02-26-operational-admission/existing-caller.cjs');
const op=crypto.generateKeyPairSync('ed25519'),historyKey=crypto.generateKeyPairSync('ed25519'),session=crypto.randomBytes(24).toString('hex'),csrf=crypto.randomBytes(24).toString('hex'),clock=()=>Date.parse(day+'T12:00:00Z')/1000;
w=w0;let candidate=null,failOnce=true,lastHistory=null,endpointInstance,origin;
const approved=()=>{const current=l.read(w).s.registry;switch(current.generation){case 0:return first;case 1:return args(current,{kind:'unlisted',name:'A0224 fictional unlisted',registrationNumber:'SCRATCH-U',approvalId:'unlisted'});case 2:return args(current,{mic:'ZZZX',symbol:'SCRATCH2',matches:['listing:ZZZZ:SCRATCH'],approvalId:'cross-new'});default:return null;}};
const review=()=>{const a=approved();if(!a)return null;const {state:ignored,trustedApprovalKey,trustedEvidenceKey,...rest}=a;return rest;};
const retry=life.key('listing:ZZZZ:SCRATCH','identity'),revoke=life.key('listing:ZZZZ:SCRATCH','news');
const packet=(idx)=>{const current=l.read(w).s.registry,inventory=idx===1?b:refreshed;return {envelope:life.signed({scope:'scratch_existing_queue_review',asOf:idx===1?'2026-12-11':'2026-12-12',registryDigest:journalDigest(current),outage:idx===1?[retry]:[],revoked:idx===1?[revoke]:[],retained:{inventoryCommit:idx===1?'502546d31b41d8328e43271d6721ca61c3d8cb76':'92d3ebf133aa1b78e643cb8d3ca602a94200b99a',inventoryBlob:blob(inventory),gridBlob:blob(g)}},privateKey),retainedBytes:{inventory,grid:g}}};
const caller=existingCaller(l,{mode:'scratch_only',policyKey:publicKey,getWitness:()=>w,saveWitness:x=>{w=x}});
const signedState=()=>{const {h,s}=l.read(w);const p=l.projection(w);assert(life.verify(p,server.publicKey));return life.signed({scope:'a03_loopback_test_state',witness:{generation:h.generation,digest:h.digest},projection:p,operatorReceiptCount:(s.operatorReceipts??[]).length,history:lastHistory,executionAuthorized:false,publicationAuthorized:false},server.privateKey);};
const manifest=JSON.parse(fs.readFileSync(path.join(repoRoot,'scripts/public-pages-manifest-v122.json'))),allow=new Set(manifest.files);
function send(res,status,obj){res.writeHead(status,{'Content-Type':'application/json','Cache-Control':'no-store','X-Content-Type-Options':'nosniff'});res.end(JSON.stringify(obj));}
async function body(req){let chunks=[],n=0;for await(const c of req){n+=c.length;if(n>8192)throw Error('bound');chunks.push(c);}return Buffer.concat(chunks).toString('utf8');}
function stateStep(step){
 const {s}=l.read(w);
 if(s.registry.generation!==3)throw Error('admission sequence');
 if(step==='cycle1'||step==='cycle2'||step==='replay2'){const i=step==='cycle1'?1:2;if(step==='cycle1'&&s.cycles.length!==0||step==='cycle2'&&s.cycles.length!==1||step==='replay2'&&s.cycles.length!==2)throw Error('cycle sequence');const p=packet(i);const before=w,r=caller(p.envelope,p.retainedBytes);if(step==='replay2'){assert(r.replayed);assert.deepEqual(w,before);}return;}
 if(!['backfill','refresh','replayHistory'].includes(step)||s.cycles.length!==2)throw Error('step');
 const group=s.work.groups.find(x=>x.capability==='historical_prices'&&x.subject==='listing:ZZZZ:SCRATCH');const sourceId='scratch_history',adapterId='licensed_history_existing';
 const m=Buffer.from(JSON.stringify({assetType:'equity',ticker:'SCRATCH',provider:'Synthetic fixture only',licenseReference:'https://example.invalid/license',sourceUrl:'https://example.invalid/history',redistributionPermitted:true,derivedResearchPermitted:false,currency:'USD',adjusted:false}));
 const phase=step==='refresh'?'refresh':'backfill',from=phase==='refresh'?'2026-12-02':'2026-12-01',through=phase==='refresh'?'2026-12-04':'2026-12-03';
 const csv=Buffer.from(phase==='refresh'?'date,close,volume\n2026-12-02,11,101\n2026-12-03,12,102\n2026-12-04,13,103\n':'date,close,volume\n2026-12-01,10,100\n2026-12-02,11,101\n2026-12-03,12,102\n');
 const input={groupId:group.id,phase,from,through,asOf:day,csv,manifest:m,grant:life.signed({scope:'scratch_collector_plan',groupId:group.id,capability:group.capability,subject:group.subject,adapterId,sourceId,phase,from,through,validUntil:day,collectionAllowed:true,retentionAllowed:true,displayAllowed:true,evidenceDigest:digest([sha(csv),sha(m)])},historyKey.privateKey)};
 const cfg={mode:'scratch_only',grantKey:historyKey.publicKey,adapters:{[adapterId]:{capability:group.capability,scope:group.scope,sourceId,phases:['backfill','refresh'],site:'stockwatch',authorized:true}}};
 const before=w,r=l.history(w,input,cfg);w=r.witness;assert(life.verify(r.receipt,server.publicKey));if(step==='replayHistory'){assert(r.replayed);assert.deepEqual(w,before);}lastHistory={receipt:r.receipt,replayed:r.replayed};
}
const srv=http.createServer(async(req,res)=>{
 try{
  if(req.headers.host!==new URL(origin).host){send(res,403,{});return;}
  const url=new URL(req.url,origin),p=url.pathname,auth=req.headers.authorization==='Bearer '+session;
  if(p==='/control/'||p==='/private/scratch-operator.js'){if(!auth||req.method!=='GET'){send(res,403,{});return;}const file=path.join(uiDir,p==='/control/'?'transaction.html':'transaction.js');res.writeHead(200,{'Content-Type':p==='/control/'?'text/html; charset=utf-8':'text/javascript; charset=utf-8','Cache-Control':'no-store','Referrer-Policy':'no-referrer','Content-Security-Policy':"default-src 'self'; script-src 'self'; style-src 'self' 'unsafe-inline'; connect-src 'self'; frame-ancestors 'none'; base-uri 'self'; form-action 'none'"});res.end(fs.readFileSync(file));return;}
  if(p==='/private/scratch-bootstrap'&&req.method==='GET'){if(!auth){send(res,403,{});return;}candidate=review();send(res,200,{scope:'a03_loopback_test_bootstrap',csrf,publicKey:server.publicKey.export({type:'spki',format:'der'}).toString('base64'),approval:candidate?{approvalId:candidate.approval.approvalId,generation:w.generation,witnessDigest:w.digest,name:candidate.request.candidate.name,kind:candidate.request.candidate.kind}:null,state:signedState()});return;}
  if(p==='/private/company-admission'){const request=new Request(origin+p,{method:req.method,headers:req.headers,...(['GET','HEAD'].includes(req.method)?{}:{body:require('node:stream').Readable.toWeb(req),duplex:'half'})});const r=await endpointInstance.fetch(request);res.writeHead(r.status,Object.fromEntries(r.headers));res.end(await r.text());return;}
  if(p==='/private/scratch-state'&&req.method==='GET'){if(!auth){send(res,403,{});return;}send(res,200,signedState());return;}
  if(p==='/private/scratch-test-step'&&req.method==='POST'){if(!auth||req.headers.origin!==origin||req.headers['x-csrf-token']!==csrf){send(res,403,{});return;}const x=JSON.parse(await body(req));if(Object.keys(x).join(',')!=='step')throw Error('test action');stateStep(x.step);send(res,200,signedState());return;}
  if(req.method!=='GET'){send(res,404,{});return;}
  // Only already allowlisted public files and local derived scratch registry projections.
  if(p==='/data/grid-listing-expansion-v1.json'||p==='/data/company-registry-unlisted-v1.json'){const projection=l.projection(w).body;const grid=JSON.parse(g);send(res,200,p.includes('grid-listing')?{...grid,records:[...grid.records,...projection.delta.listings]}:{records:projection.delta.unlisted});return;}
  const rel=p.slice(1);if(!allow.has(rel)){send(res,404,{});return;}
  const file=path.join(repoRoot,rel),ext=path.extname(file),type={'.html':'text/html; charset=utf-8','.js':'text/javascript; charset=utf-8','.mjs':'text/javascript; charset=utf-8','.css':'text/css; charset=utf-8','.json':'application/json','.svg':'image/svg+xml','.png':'image/png','.webp':'image/webp'}[ext]||'application/octet-stream';res.writeHead(200,{'Content-Type':type,'Cache-Control':'no-store'});res.end(fs.readFileSync(file));
 }catch(e){console.error('scratch harness:',e.message);if(!res.headersSent)send(res,409,{status:'blocked_review_required'});else res.end();}
});
await new Promise((resolve,reject)=>{srv.once('error',reject);srv.listen(0,'127.0.0.1',resolve)});origin='http://127.0.0.1:'+srv.address().port;
endpointInstance=endpoint(l,{mode:'scratch_only',origin,authenticate:t=>t==='Bearer '+session?{actor:'fictional-operator',role:'company_admission_operator',expiresAt:clock()+120,csrf}:null,resolveApproval:(id,actor)=>actor==='fictional-operator'&&candidate?.approval.approvalId===id?candidate:null,getWitness:()=>w,saveWitness:x=>{w=x},clock,operatorKey:op.publicKey,operatorSigner:op.privateKey,approvalKey:publicKey,evidenceKey:publicKey,outcomeSigner:server.privateKey,scratchFault:{afterLink:()=>{if(failOnce){failOnce=false;throw Error('simulated response loss')}}}});
try{const r=await promisify(execFile)('python3',[path.join(uiDir,'transaction_browser.py'),origin],{cwd:repoRoot,env:{...process.env,A03_SCRATCH_SESSION:session},timeout:180000,maxBuffer:1048576});console.log(r.stdout);const s=l.read(w).s;assert.equal(s.registry.listings.length,523);assert.equal(s.registry.unlisted.length,1);assert.equal(Object.keys(s.tasks).length,39);assert.equal(s.operatorReceipts.length,3);assert.equal(s.revisionHistory.length,184);assert.equal(s.historyRuns.length,2);assert.equal(s.historyRuns.at(-1).payload.bars.length,4);console.log('A03-09 native journal final parity: 523 listed, 1 unlisted, 39 tasks, 3 receipts, 184 revisions, 4 synthetic bars');}finally{await new Promise(r=>srv.close(r));}
}finally{fs.rmSync(dir,{recursive:true,force:true})}
`;
const m=new Module(filename,module);m.filename=filename;m.paths=module.paths;m._compile("(async()=>{\n"+original+added+"\n})().catch(e=>{console.error('Scratch browser failed:',e.stderr?String(e.stderr).slice(-5000):String(e.message));process.exitCode=1;});",filename);
