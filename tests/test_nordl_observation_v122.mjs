import test from 'node:test';
import assert from 'node:assert/strict';
import {readFileSync} from 'node:fs';
import {shippingPilot} from '../scripts/nordl-shipping-pilot-v122.mjs';
import {observation,weeklyChange} from '../scripts/nordl-observation-v122.mjs';
// Pin two consecutive weeks from the 14 Dec snapshot. A refresh may have a reporting gap.
const asOf='2026-12-14T21:48:45Z';
const data={generated:asOf,source:{status:'ok'},series:[
 ['usda:gulf-japan-index',184.97,184.97],
 ['usda:pnw-japan-index',187.65,191.21],
].map(([key,previous,value])=>({
 key,provider:'USDA Agricultural Marketing Service',frequency:'weekly',unit:'index, 2017 = 100',baseYear:2017,
 sourceUrl:'https://agtransport.usda.gov/Transportation-Costs/Grain-Transportation-Cost-Indicators/8uye-ieij',
 license:'USDA/AMS aggregated non-confidential, non-copyrighted source; attribution given; check underlying source notes',
 period:'2026-11-25',value,history:[{date:'2026-11-18',value:previous},{date:'2026-11-25',value}],
}))};
test('a missing USDA week cannot become a weekly signal',()=>{
 const d=structuredClone(data);
 for(const [i,s] of d.series.entries()){
  s.period='2026-12-09';s.value=[184.97,200.71][i];
  s.history.push({date:s.period,value:s.value});
 }
 const p=shippingPilot(d,asOf);
 assert.equal(p.results.length,0);assert.equal(p.missing.length,2);
});
test('current snapshot accounts for both routes and never compares across gaps',()=>{
 const live=JSON.parse(readFileSync(new URL('../data/shipping-open.json',import.meta.url)));
 const p=shippingPilot(live,live.generated);
 assert.equal(p.results.length+p.missing.length,2);
 for(const {current,previous} of p.results)assert.equal(Date.parse(current.periodEnd)-Date.parse(previous.periodEnd),7*86400000);
});
test('actual stored USDA data yields comparable private observations',()=>{
 const p=shippingPilot(data,asOf);assert.equal(p.results.length,2);assert.equal(p.missing.length,0);
 for(const x of p.results){assert.equal(x.signal.publicEligible,false);assert.equal(x.current.publishedAt,null);assert.equal(x.current.rights.export,'unreviewed');assert.equal(x.signal.changePct,(x.current.value/x.previous.value-1)*100);}
});
test('wrong unit, wrong source, duplicates and missing dates fail closed',()=>{
 for(const mutate of [s=>s.unit='USD/t',s=>s.sourceUrl='https://example.com/x',s=>s.history.push(s.history.at(-1)),s=>s.history.at(-2).date='2000-01-01']){
 const d=structuredClone(data);mutate(d.series[0]);assert.equal(shippingPilot(d,asOf).results.length,1);
 }
});
test('future vintage and stale records rejected',()=>{
 assert.equal(shippingPilot(data,'2000-01-01T00:00:00Z').results.length,0);
 assert.equal(shippingPilot(data,'2099-01-01T00:00:00Z').results.length,0);
});
test('different identities and periods cannot be compared',()=>{
 const {current,previous}=shippingPilot(data,asOf).results[0];
 assert.equal(weeklyChange(current,{...previous,entityId:'other'}),null);
 assert.equal(weeklyChange(current,{...previous,periodEnd:current.periodEnd}),null);
});
test('missing policy cannot authorize collection',()=>assert.throws(()=>observation({},null,asOf)));
