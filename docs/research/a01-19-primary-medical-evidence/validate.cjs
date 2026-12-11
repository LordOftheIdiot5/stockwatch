'use strict';
// Offline research-only validator. Does not fetch, publish or activate sources.
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const d = JSON.parse(fs.readFileSync(path.join(__dirname,'dataset.json'),'utf8'));
const prior = JSON.parse(fs.readFileSync(path.join(__dirname,'../a01-18-historical-medicine-prices/dataset.json'),'utf8'));
const flags = ['publicationAuthorized','retentionAuthorized','executionAuthorized','collectionAuthorized','admissionAuthorized','sourceBytesArchived'];
const collections = ['prices','reimbursementEvents','geography','projectMilestones','procurements','events','candidates','findings','sourceRegister'];
function validate(d, prior) {
  for (const f of flags) assert.equal(d[f],false);
  for (const k of collections) for(const row of d[k]) for(const f of flags) assert.equal(row[f],false);
  assert.deepEqual(d.financialBaseline,prior.financialBaseline);
  assert.equal(d.financialBaseline.benchmark,521);
  assert.deepEqual(d.geography.map(g=>g.projectId).sort(),prior.projects.map(p=>p.id).sort());
  assert.equal(d.geography.length,27);
  for(const g of d.geography) {assert.equal(g.geometry,null);assert.equal(g.latitude,null);assert.equal(g.longitude,null);assert.equal(g.mapEligible,false);}
  assert.equal(d.geography.filter(g=>g.address&&g.addressSource).length,2);
  for(const k of ['prices','procurements','events']) {assert.equal(new Set(d[k].map(r=>r.id)).size,d[k].length);assert.ok(d[k].every(r=>!prior[k].some(p=>p.id===r.id)));}
  for(const p of d.prices) {assert.equal(p.currentPriceEligible,false);assert.ok(p.source&&p.dateBasis&&Number.isFinite(p.amount));if(p.market==='DE')assert.equal(p.effectiveFrom,null);}
  assert.equal(d.prices.find(p=>p.id==='GB:wegovy:7.2:2026-12-tariff').amount,330);
  assert.equal(d.procurements.reduce((n,p)=>n+p.amount,0),9217000);
  for(const p of [...d.procurements,...d.projectMilestones]) {assert.equal(p.deliveryDate,null);assert.equal(p.commissioningDate,null);}
  for(const p of d.projectMilestones) assert.ok(prior.projects.some(x=>x.id===p.projectId));
  for(const e of d.events.filter(e=>e.trialId)) {assert.equal(e.results,null);assert.equal(e.trialStatus,null);}
  for(const c of d.candidates)assert.equal(c.stockwatchId,null);
  assert.deepEqual(d.a03Contract.publicProjection,[]);
  return true;
}
if(require.main===module){validate(d,prior); console.log('A01-19 offline validation passed');}
module.exports={validate};
