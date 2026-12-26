import test from 'node:test';
import assert from 'node:assert/strict';
import {readFileSync} from 'node:fs';
import {normalizeIssuer} from '../scripts/shared-edgar.mjs';
import {annualCashFlow} from '../scripts/shared-sec-cash-flow.mjs';

const load=path=>JSON.parse(readFileSync(new URL('../'+path,import.meta.url),'utf8'));

test('all retained SEC issuers reconcile to index and annual cash flow preserves evidence',()=>{
 const index=load('data/sec-companyfacts/index.json');
 const entries=Object.entries(index.issuers);
 assert.ok(entries.length>0);
 let count=0,annual=0;
 for(const [cik,meta] of entries){
  const snapshot=normalizeIssuer(index,load(meta.path),cik);
  assert.equal(snapshot.observations.length,meta.records);
  count+=meta.records;
  const asOf=snapshot.lastSuccess.slice(0,10);
  const result=annualCashFlow(snapshot,{asOf});
  assert.equal(result.cik,cik);
  assert.equal(result.asOf,asOf);
  const ids=new Map(snapshot.observations.map(r=>[r.id,r]));
  for(const period of result.periods){
   annual++;
   assert.ok(period.end<=asOf);
   if(period.status==='unavailable'){
    assert.equal(period.freeCashFlow,null);
    assert.equal(period.cashConversionBasisPoints,null);
    continue;
   }
   assert.ok(period.selectedFiled<=asOf);
   const mapped=new Map();
   for(const e of period.evidence){
    const fact=ids.get(e.id);
    assert.ok(fact);
    assert.equal(fact.accession,period.accession);
    assert.equal(fact.filed,period.selectedFiled);
    assert.equal(fact.start,period.start);
    assert.equal(fact.end,period.end);
    assert.equal(fact.unit,'USD');
    assert.equal(fact.sourceUrl,e.sourceUrl);
    assert.equal(String(fact.value),e.value);
    assert.equal(fact.tag,e.tag);
    assert.ok(!mapped.has(e.metric));
    mapped.set(e.metric,e.value);
   }
   for(const metric of ['operatingCash','capex','netIncome'])
    assert.equal(period[metric],mapped.get(metric)??null);
   const oc=period.operatingCash,cx=period.capex,ni=period.netIncome;
   assert.equal(period.freeCashFlow,oc!==null&&cx!==null&&BigInt(cx)>=0n?(BigInt(oc)-BigInt(cx)).toString():null);
   if(oc===null||ni===null||BigInt(ni)<=0n)assert.equal(period.cashConversionBasisPoints,null);
   else{
    const n=BigInt(oc),d=BigInt(ni);
    const expected=(n<0n?-1n:1n)*(((n<0n?-n:n)*10000n+d/2n)/d);
    assert.equal(period.cashConversionBasisPoints,expected.toString());
   }
  }
 }
 assert.equal(count,entries.reduce((n,[,m])=>n+m.records,0));
 assert.ok(annual>0);
});
