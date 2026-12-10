'use strict';
const assert=require('node:assert/strict');
const {project}=require('./admission-readiness.cjs');
function run(plan,evidence){
 const clone=x=>JSON.parse(JSON.stringify(x)),out=[];
 function check(name,fn){fn();out.push(name);}
 const p=project(plan,evidence);
 check('actual plan held',()=>{assert.equal(p.plannedTasks,13);assert.equal(p.heldTasks,13);assert.equal(p.readyForExecution,0);});
 check('all rights denied',()=>assert.ok(p.rows.every(r=>!r.executionAuthorized&&!r.collectionAuthorized&&!r.retentionAuthorized&&!r.publicationAuthorized)));
 check('commercial price distinction',()=>assert.ok(p.rows.find(r=>r.kind==='historical_prices').reasons.includes('historical_commercial_rights_missing')));
 check('financial hold',()=>assert.ok(p.rows.find(r=>r.kind==='financials').reasons.includes('financial_publication_hold')));
 check('all budget held',()=>assert.ok(p.rows.every(r=>r.reasons.includes('live_account_budget_unverified'))));
 check('deterministic order',()=>{const q=clone(plan);q.records[0].tasks.reverse();assert.deepEqual(project(q,evidence),p);});
 check('immutable inputs',()=>{const prior=JSON.stringify(plan);project(plan,evidence);assert.equal(JSON.stringify(plan),prior);});
 for(const key of ['executionAuthorized','collectionAuthorized','retentionAuthorized','publicationAuthorized'])check('task escalation '+key,()=>{const q=clone(plan);q.records[0].tasks[0][key]=true;assert.throws(()=>project(q,evidence));});
 for(const key of ['liveAccountBudgetVerified','archiveProductionAccepted','financialPublicationApproved','commercialPriceRightsApproved'])check('untrusted override '+key,()=>assert.throws(()=>project(plan,{...evidence,[key]:true})));
 check('missing task',()=>{const q=clone(plan);q.records[0].tasks.pop();assert.throws(()=>project(q,evidence));});
 check('duplicate task',()=>{const q=clone(plan);q.records[0].tasks[1]=q.records[0].tasks[0];assert.throws(()=>project(q,evidence));});
 check('wrong task id',()=>{const q=clone(plan);q.records[0].tasks[0].id='other';assert.throws(()=>project(q,evidence));});
 check('unknown kind',()=>{const q=clone(plan);q.records[0].tasks[0].kind='download';assert.throws(()=>project(q,evidence));});
 check('rejected input',()=>assert.throws(()=>project({...plan,rejected:[{}]},evidence)));
 check('wrong denominator',()=>assert.throws(()=>project({...plan,researchUniverse:521},evidence)));
 check('duplicate listing',()=>assert.throws(()=>project({...plan,plannedListings:2,researchUniverse:523,records:[plan.records[0],plan.records[0]]},evidence)));
 check('top-level escalation',()=>assert.throws(()=>project({...plan,executionAuthorized:true},evidence)));
 check('unverified issuer substitution',()=>{const q=clone(plan);q.records[0].issuerId='invented';assert.throws(()=>project(q,evidence));});
 return out;
}
module.exports={run};
if(require.main===module){
 const fs=require('node:fs'),path=require('node:path'),root=__dirname;
 const read=p=>JSON.parse(fs.readFileSync(path.join(root,p),'utf8'));
 console.log(JSON.stringify(run(read('cenergy-plan-receipt-2026-12-10.json').plan,read('cenergy-readiness-receipt-2026-12-10.json').evidence)));
}
