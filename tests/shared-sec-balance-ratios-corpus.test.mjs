import test from 'node:test';
import assert from 'node:assert/strict';
import {readFileSync} from 'node:fs';
import {normalizeIssuer} from '../scripts/shared-edgar.mjs';
import {annualRatios} from '../scripts/shared-sec-ratios.mjs';
import {balanceSheetRatios} from '../scripts/shared-sec-balance-ratios.mjs';
const load=p=>JSON.parse(readFileSync(new URL('../'+p,import.meta.url),'utf8'));
const tags={reportedLiabilitiesToAssets:'Liabilities',reportedStockholdersEquityToAssets:'StockholdersEquity'};
const forms=new Set(['10-K','10-K/A','20-F','20-F/A','40-F','40-F/A']);
test('balance vintage corpus selects latest retained date and preserves same-filing exact arithmetic',()=>{
 const idx=load('data/sec-companyfacts/index.json');let periods=0,available=0,earlier=0;
 for(const [cik,m] of Object.entries(idx.issuers)){
  const s=normalizeIssuer(idx,load(m.path),cik),ids=new Map(s.observations.map(r=>[r.id,r])),latest=s.lastSuccess.slice(0,10);
  for(const asOf of new Set([latest,'2024-12-31'].filter(d=>d<=latest))){
   const result=balanceSheetRatios(s,{asOf}),anchors=annualRatios(s,{asOf}).periods;
   assert.equal(result.cik,cik);assert.equal(result.asOf,asOf);
   assert.deepEqual(result.periods.map(p=>p.end),anchors.map(p=>p.end));
   for(const p of result.periods){
    const rows=s.observations.filter(r=>r.filed<=asOf&&r.end===p.end&&r.start===null&&forms.has(r.form)&&['Assets',...Object.values(tags)].includes(r.tag));
    const expected=rows.map(r=>r.filed).sort().at(-1)??null;
    assert.equal(p.latest.filed,expected);
    if(asOf===latest)periods++;
    for(const [k,tag] of Object.entries(tags)){
     const q=p.latest.ratios[k],alt=p.earlierComplete[k];
     if(q.basisPoints!==null){assert.equal(alt,null);if(asOf===latest)available++}
     if(alt){assert.equal(q.basisPoints,null);assert.ok(alt.filed<p.latest.filed);if(asOf===latest)earlier++}
     for(const [v,filed,accession] of [[q,p.latest.filed,p.latest.accession],...(alt?[[alt,alt.filed,alt.accession]]:[])]){
      if(v.basisPoints===null){assert.ok(v.reason);continue}
      assert.equal(v.reason,null);assert.equal(v.evidence.length,2);
      const facts=v.evidence.map(e=>{const r=ids.get(e.id);assert.ok(r);assert.equal(e.tag,r.tag);assert.equal(e.value,String(r.value));assert.equal(e.sourceUrl,r.sourceUrl);assert.equal(r.end,p.end);assert.equal(r.start,null);assert.equal(r.filed,filed);assert.ok(r.filed<=asOf);assert.equal(r.accession,accession);assert.equal(r.unit,'USD');assert.ok(Number.isSafeInteger(r.value));return r});
      assert.equal(facts[0].tag,tag);assert.equal(facts[1].tag,'Assets');assert.equal(facts[0].form,facts[1].form);
      const n=BigInt(facts[0].value),d=BigInt(facts[1].value);assert.ok(d>0n);if(tag==='Liabilities')assert.ok(n>=0n);
      const x=n*10000n,abs=x<0n?-x:x;
      assert.equal(v.basisPoints,((x<0n?-1n:1n)*((abs+d/2n)/d)).toString());
     }
    }
   }
  }
 }
 assert.ok(periods>0&&available>0);assert.ok(available+earlier<=periods*2);
 console.log(JSON.stringify({issuers:Object.keys(idx.issuers).length,periods,available,earlier}));
});
