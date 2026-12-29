import test from 'node:test';
import assert from 'node:assert/strict';
import {readFileSync} from 'node:fs';
import {normalizeIssuer} from '../scripts/shared-edgar.mjs';
import {annualRatios} from '../scripts/shared-sec-ratios.mjs';
const load=p=>JSON.parse(readFileSync(new URL('../'+p,import.meta.url),'utf8'));
const definitions={
 operatingMargin:['OperatingIncomeLoss','revenue'],
 netMargin:['NetIncomeLoss','revenue'],
 operatingCashMargin:['NetCashProvidedByUsedInOperatingActivities','revenue'],
 freeCashFlowMargin:['NetCashProvidedByUsedInOperatingActivities','PaymentsToAcquirePropertyPlantAndEquipment','revenue'],
 reportedLiabilitiesToAssets:['Liabilities','Assets'],
 reportedStockholdersEquityToAssets:['StockholdersEquity','Assets']
};
const revenues=new Set(['RevenueFromContractWithCustomerExcludingAssessedTax','Revenues','SalesRevenueNet']);
const stock=new Set(['Assets','Liabilities','StockholdersEquity']);
test('retained SEC ratio corpus preserves exact inputs and reconciles coverage',()=>{
 const idx=load('data/sec-companyfacts/index.json'),entries=Object.entries(idx.issuers);
 assert.ok(entries.length>0);
 const counts=Object.fromEntries(Object.keys(definitions).map(k=>[k,0])),latest={...counts},reasons={};
 let periods=0,issuersWithPeriods=0,observations=0;
 for(const [cik,m] of entries){
  const s=normalizeIssuer(idx,load(m.path),cik),byId=new Map(s.observations.map(r=>[r.id,r]));
  assert.equal(byId.size,m.records);observations+=m.records;
  const asOf=s.lastSuccess.slice(0,10);
  for(const cutoff of [asOf,'2024-12-31'].filter(d=>d<=asOf)){
   const result=annualRatios(s,{asOf:cutoff}),current=cutoff===asOf;
   assert.equal(result.cik,cik);assert.equal(result.asOf,cutoff);
   if(current){periods+=result.periods.length;if(result.periods.length)issuersWithPeriods++}
   for(const [i,p] of result.periods.entries()){
    assert.ok(p.end<=cutoff);
    if(i>0)assert.ok(result.periods[i-1].end<p.end);
    assert.deepEqual(Object.keys(p.ratios).sort(),Object.keys(definitions).sort());
    for(const [name,ratio] of Object.entries(p.ratios)){
     const evidence=ratio.evidence.map(e=>{const fact=byId.get(e.id);assert.ok(fact);assert.equal(fact.tag,e.tag);assert.equal(String(fact.value),e.value);assert.equal(fact.sourceUrl,e.sourceUrl);assert.equal(fact.accession,p.accession);assert.equal(fact.filed,p.selectedFiled);assert.ok(fact.filed<=cutoff);assert.equal(fact.end,p.end);assert.equal(fact.unit,'USD');return fact});
     assert.equal(new Set(evidence.map(e=>e.id)).size,evidence.length);
     if(ratio.basisPoints===null){assert.ok(ratio.reason);if(current)reasons[ratio.reason]=(reasons[ratio.reason]??0)+1;continue}
     assert.equal(ratio.reason,null);
     assert.equal(evidence.length,definitions[name].length);
     const values=evidence.map((e,j)=>{const tag=definitions[name][j];assert.ok(tag==='revenue'?revenues.has(e.tag):e.tag===tag);assert.equal(e.start,stock.has(e.tag)?null:p.start);assert.ok(Number.isSafeInteger(e.value));return BigInt(e.value)});
     const d=values.at(-1),n=values.length===3?values[0]-values[1]:values[0];
     assert.ok(d>0n);
     if(name==='freeCashFlowMargin')assert.ok(values[1]>=0n);
     if(name==='reportedLiabilitiesToAssets')assert.ok(n>=0n);
     const scaled=n*10000n,abs=scaled<0n?-scaled:scaled;
     assert.equal(ratio.basisPoints,((scaled<0n?-1n:1n)*((abs+d/2n)/d)).toString());
     if(current){counts[name]++;if(i===result.periods.length-1)latest[name]++}
    }
   }
  }
 }
 assert.equal(observations,entries.reduce((n,[,m])=>n+m.records,0));
 const calculated=Object.values(counts).reduce((n,v)=>n+v,0),unavailable=Object.values(reasons).reduce((n,v)=>n+v,0);
 assert.ok(calculated>0);assert.equal(calculated+unavailable,periods*Object.keys(definitions).length);
 console.log(JSON.stringify({issuers:entries.length,issuersWithPeriods,observations,periods,calculated,unavailable,counts,latest,reasons}));
});
