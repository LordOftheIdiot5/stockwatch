'use strict';
const fs=require('node:fs'),path=require('node:path'),Module=require('node:module');
const {blob}=require('../a02-22-real-economy/retained-runner.cjs');
const filename=path.join(__dirname,'../a02-26-operational-admission/history-integrated-native.cjs'),raw=fs.readFileSync(filename);
if(blob(raw)!=='28935e88fc1207c91ae878fecacaaee719290fe4')throw Error('prior lifecycle harness pin');
const extra=String.raw`
patch("test('first existing scanner cycle handles outage and revocation'",\`test('reviewed exact retained source pins reject signed wrong commit without mutation',()=>{const old=w;const p=life.signed({...p1.body,retained:{...p1.body.retained,inventoryCommit:'f'.repeat(40)}},privateKey);assert.throws(()=>caller(p,retainedOpts(b).retainedBytes),/source pin not reviewed/);assert.deepEqual(w,old);assert.equal(l.read(w).s.cycles.length,0)});
test('first existing scanner cycle handles outage and revocation'\`);
patch("const prior=w;assert.throws(()=>l.cycle(prior,p2,publicKey,{...retainedOpts(refreshed),afterLink:()=>{throw Error('interrupt')}}),/interrupt/);const x=l.read(prior);w={generation:x.h.generation,digest:x.h.digest};",\`const prior=w,interruptedCaller=require('../a02-26-operational-admission/existing-caller.cjs').existingCaller(l,{mode:'scratch_only',policyKey:publicKey,getWitness:()=>w,saveWitness:v=>{w=v},scratchFault:{afterLink:()=>{throw Error('interrupt')}}});assert.throws(()=>interruptedCaller(p2,retainedOpts(refreshed).retainedBytes),/interrupt/);assert.deepEqual(w,prior);const recovered=caller(p2,retainedOpts(refreshed).retainedBytes);assert.equal(recovered.replayed,true);assert.ok(life.verify(recovered.projection,server.publicKey));w=recovered.witness;\`);
patch("test('rollback below independent witness rejected'",\`test('pending history claim blocks a different window in the same listing work group',()=>{const another=historyInput(secondHistory.csv.toString(),'refresh','2026-12-02','2026-12-05');assert.throws(()=>l.history(w,another,cfg),/history group recovery review required/);assert.equal(l.read(w).s.historyRuns.length,3)});
test('Thor exact existing listing and reviewed identifier associations are held',()=>{const {guard}=require('../a02-26-operational-admission/identity-guard.cjs');for(const c of [{name:'Thor Medical ASA'},{mic:'XOSL',symbol:'TRMED'},{isin:'NO0010597883'},{country:'NO',registrationNumber:'994297422'},{lei:'5967007LIEEXZXG6DK30'}])assert.throws(()=>guard({candidate:c},{}),/enrichment only/);assert.throws(()=>guard({candidate:{name:'Other'},possibleExistingListingIds:['TRMED.OL']},{}),/enrichment only/);assert.equal(l.read(w).s.registry.benchmarkIds.filter(x=>x==='TRMED.OL').length,1)});
test('rollback below independent witness rejected'\`);
`.replaceAll('\\`','`');
const anchor='const m=new Module(filename,module);m.filename=filename;m.paths=module.paths;m._compile(source,filename);';
const s=raw.toString().split(anchor);if(s.length!==2)throw Error('harness anchor');
const mod=new Module(filename,module);mod.filename=filename;mod.paths=module.paths;mod._compile(s[0]+extra+anchor+s[1],filename);
