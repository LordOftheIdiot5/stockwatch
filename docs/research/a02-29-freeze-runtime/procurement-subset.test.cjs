'use strict';
// Test-only stage projection. No full contract lifecycle method, no provider or publication.
const fs=require('node:fs'),path=require('node:path'),assert=require('node:assert/strict');
const {blob}=require('../a02-22-real-economy/retained-runner.cjs');
const modulePath=path.join(__dirname,'../a02-23-platform-acceptance/evidence-algorithms.cjs');
assert.equal(blob(fs.readFileSync(modulePath)),'d7b7c0609b25d3b77244d4964152961b5fca94e4');
const {procurement}=require(modulePath),raw=fs.readFileSync(path.join(__dirname,'contract-lifecycle-slice.json'));
assert.equal(blob(raw),'c609535cffb75f12661c64efed328961821b8ed4');const slice=JSON.parse(raw);assert.equal(slice.source.blob,'32a00ce0646d39fcc7ac5e72bfb1e6cde7e9847d');
const cases=new Map(slice.cases.map(c=>[c.id,c]));assert.equal(cases.size,6);assert.ok(slice.cases.every(c=>c.synthetic===true&&c.productionEligible===false&&c.publicationAuthorized===false));
let n=0;const test=(name,f)=>{f();n++;console.log('PASS '+name)};
// All missing event identifiers, evidence and dates are explicitly fictional test scaffolding.
// No receipt is transformed into a delivered event; no option is added to signed base.
function project(name){const c=cases.get('synthetic:'+name),i=c.input,evidence={sourceId:'synthetic-fixture',recordId:c.id,observedOn:'2026-12-11'};const row={id:c.id+':v1',eventId:c.id,projectId:i.project,scopeId:'SYNTHETIC-TEST-SCOPE',buyerId:'SYNTHETIC-TEST-BUYER',supplierId:null,stage:i.stage,effectiveOn:'2026-12-09',amount:i.signedBase,currency:i.currency,amountBasis:i.signedBase===null?null:'firm_contract',evidence};const ctx={asOf:'2026-12-11',resolve:r=>r.sourceId===evidence.sourceId&&r.recordId===evidence.recordId};return {c,row,ctx};}
const held=x=>x.actualRevenue===null&&x.executionAuthorized===false&&x.publicationAuthorized===false;
test('life-ok signed base only, no option or delivery inference',()=>{const {row,ctx}=project('life-ok'),[x]=procurement([row],ctx);assert.equal(x.latestStage,'signed');assert.equal(x.versions[0].amount,100);assert.equal(x.versions.length,1);assert.ok(held(x));assert.equal(x.confirmedDeliveredQuantity,undefined)});
test('life-duplicate duplicate event-row ID rejected; receipt dedup remains unsupported',()=>{const {c,row,ctx}=project('life-duplicate');assert.equal(c.input.receipts[0].id,c.input.receipts[1].id);assert.throws(()=>procurement([row,row],ctx),/procurement identity/);assert.equal(procurement([row],ctx).length,1)});
test('life-no-delivery unconfirmed receipt does not create a delivered event',()=>{const {c,row,ctx}=project('life-no-delivery');assert.equal(c.input.receipts[0].confirmed,false);const [x]=procurement([row],ctx);assert.equal(x.latestStage,'signed');assert.ok(held(x));assert.equal(x.confirmedDeliveredQuantity,undefined)});
test('life-wrong-project conflicting project version rejected',()=>{const {c,row,ctx}=project('life-wrong-project');assert.throws(()=>procurement([row,{...row,id:row.id+':other',projectId:c.input.receipts[0].project,effectiveOn:'2026-12-10'}],ctx),/event identity conflict/)});
test('life-revision separate hypothetical disclosed version retained, no aggregation',()=>{const {c,row,ctx}=project('life-revision');assert.equal(c.input.amendment.signed,true);const hypotheticalDisclosedAmount=c.expected.bindingValue;const [x]=procurement([row,{...row,id:row.id+':v2',effectiveOn:'2026-12-10',amount:hypotheticalDisclosedAmount}],ctx);assert.deepEqual(x.versions.map(v=>v.amount),[100,80]);assert.ok(held(x));assert.equal(x.bindingValue,undefined)});
test('life-plan unsigned award remains award with missing amount',()=>{const {row,ctx}=project('life-plan'),[x]=procurement([row],ctx);assert.equal(x.latestStage,'award_decision');assert.equal(x.versions[0].amount,null);assert.ok(held(x))});
console.log(JSON.stringify({node:process.version,checks:n,scope:'partial synthetic existing procurement stage/scope/version tests only',fullMethodAcceptances:0,productionEligible:false}));
