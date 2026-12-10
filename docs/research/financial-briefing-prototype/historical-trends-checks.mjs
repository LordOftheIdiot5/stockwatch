import {readFileSync} from 'node:fs';
import {historicalTrends} from './historical-trends.mjs';
function checkHistorical(fn,fixture){
 const clone=x=>JSON.parse(JSON.stringify(x)),check=(x,m)=>{if(!x)throw Error(m)},passed=[],test=(n,f)=>{f();passed.push(n)},reject=(n,mut)=>test(n,()=>{let x=clone(fixture);mut(x);let blocked=false;try{fn(x)}catch{blocked=true}check(blocked,n)});
 const x=fn(fixture);
 test("18 quarterly comparisons",()=>check(x.counts.filings===18,"count"));
 test("12 contiguous acceleration comparisons",()=>check(x.counts.eligibleAccelerationPairs===12,"pairs"));
 test("six Q1 acceleration gaps",()=>check(x.issuers.every(i=>i.series.filter(q=>q.quarter===1).every(q=>q.metrics.revenueGrowthAccelerationPp===null)),"Q4 gap"));
 test("no production authorization",()=>check(!x.productionAuthorized&&!x.publicationAuthorized&&!x.valuationAuthorized,"authority"));
 test("deterministic",()=>check(JSON.stringify(x)===JSON.stringify(fn(clone(fixture))),"determinism"));
 test("input unchanged",()=>{let z=clone(fixture),s=JSON.stringify(z);fn(z);check(JSON.stringify(z)===s,"mutation")});
 test("NVIDIA Q3 latest reconciles",()=>check(x.issuers.find(i=>i.ticker==="NVDA").series.at(-1).metrics.revenueGrowthPct===103.21,"NVDA"));
 test("Dell Q3 latest reconciles",()=>check(x.issuers.find(i=>i.ticker==="DELL").series.at(-1).metrics.revenueGrowthPct===103.43,"DELL"));
 test("Walmart Q3 latest reconciles",()=>check(x.issuers.find(i=>i.ticker==="WMT").series.at(-1).metrics.revenueGrowthPct===5.2,"WMT"));
 test("NVIDIA missing FCF",()=>check(x.issuers.find(i=>i.ticker==="NVDA").series.every(q=>q.metrics.ytdFcfGrowthPct===null),"FCF"));
 test("Dell missing combined debt",()=>check(x.issuers.find(i=>i.ticker==="DELL").series.every(q=>q.metrics.debtComponentGrowthPct===null),"debt"));
 reject("duplicate issuer",z=>z[1]=z[0]);
 reject("duplicate accession",z=>z[0].accessions[1]=z[0].accessions[0]);
 reject("duplicate fact",z=>z[0].facts.push(z[0].facts[0]));
 reject("wrong taxonomy",z=>z[0].taxonomy="ifrs");
 reject("future source clock",z=>z[0].sourceClock="2027-01-01T00:00:00Z");
 reject("invalid period",z=>z[0].facts[0].end="2026-02-30");
 reject("wrong source URL",z=>z[0].facts[0].sourceUrl="https://example.com");
 reject("wrong form",z=>z[0].facts[0].form="10-K");
 reject("missing accession",z=>z[0].facts=z[0].facts.filter(f=>f.accession!==z[0].accessions[0]));
 return {native:false,kind:"direct_javascript_checks",passed:passed.length,tests:passed};
}
const input=JSON.parse(readFileSync(new URL('./historical-trends-input-2026-12-10.json',import.meta.url),'utf8'));
console.log(JSON.stringify(checkHistorical(historicalTrends,input),null,2));
