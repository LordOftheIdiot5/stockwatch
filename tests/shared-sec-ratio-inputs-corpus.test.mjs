import test from 'node:test';
import assert from 'node:assert/strict';
import {readFileSync} from 'node:fs';
import {normalizeIssuer} from '../scripts/shared-edgar.mjs';
import {diagnoseRatioInputs} from '../scripts/shared-sec-ratio-inputs.mjs';
const load=p=>JSON.parse(readFileSync(new URL('../'+p,import.meta.url),'utf8'));
const keys=['revenue','operatingIncome','netIncome','operatingCash','capex','assets','liabilities','equity'];
const statuses=new Set(['selected-single','selected-unsupported-precision','multiple-concepts-equal-value','multiple-concepts-different-value','other-retained-annual-filing','incompatible-period','not-retained-for-exact-period']);
test('all retained issuer input diagnostics reconcile at latest and historical cutoffs',()=>{
 const idx=load('data/sec-companyfacts/index.json'),entries=Object.entries(idx.issuers);
 assert.ok(entries.length>0);
 let periods=0,blocked=0,slots=0;
 for(const [cik,m] of entries){
  const s=normalizeIssuer(idx,load(m.path),cik),latest=s.lastSuccess.slice(0,10);
  for(const cutoff of new Set([latest,'2024-12-31'].filter(d=>d<=latest))){
   const before=JSON.stringify(s),result=diagnoseRatioInputs(s,{asOf:cutoff});
   assert.equal(JSON.stringify(s),before);assert.equal(result.cik,cik);assert.equal(result.asOf,cutoff);
   assert.ok(result.periodBlocked>=0&&result.periodBlocked<=result.periods);
   const expected=result.periods-result.periodBlocked;
   for(const k of Object.keys(result.counts))assert.ok(keys.includes(k));
   for(const k of keys){
    const row=result.counts[k]??{};
    for(const [status,n] of Object.entries(row)){assert.ok(statuses.has(status));assert.ok(Number.isSafeInteger(n)&&n>0)}
    assert.equal(Object.values(row).reduce((a,b)=>a+b,0),expected);
    const last=result.latest[k]??{};
    assert.ok(Object.values(last).reduce((a,b)=>a+b,0)<=1);
    for(const [status,n] of Object.entries(last)){assert.ok(statuses.has(status));assert.ok(n<=(row[status]??0))}
   }
   if(cutoff===latest){periods+=result.periods;blocked+=result.periodBlocked;slots+=expected*keys.length}
  }
 }
 assert.ok(periods>0);assert.equal(slots,(periods-blocked)*keys.length);
 console.log(JSON.stringify({issuers:entries.length,periods,blocked,slots}));
});
