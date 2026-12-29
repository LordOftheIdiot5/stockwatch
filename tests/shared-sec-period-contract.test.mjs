import test from "node:test";
import assert from "node:assert/strict";
import {readFileSync} from "node:fs";
import {normalizeIssuer,validateSnapshot,pageObservations,selectFilingVintages} from "../scripts/shared-edgar.mjs";
import {annualCashFlow} from "../scripts/shared-sec-cash-flow.mjs";
import {annualRatios} from "../scripts/shared-sec-ratios.mjs";
const concepts=JSON.parse(readFileSync(new URL("./fixtures/sec-period-contract.json",import.meta.url),"utf8")).concepts;
const cik="0000000001",last="2026-12-09T00:00:00Z",accession="0000000001-26-000001";
function fixture(tag,unit,start){
 const r={tag,unit,start,end:"2025-12-31",filed:"2026-03-01",accession,form:"10-K",value:0,sourceUrl:"https://www.sec.gov/Archives/edgar/data/1/000000000126000001/0000000001-26-000001-index.htm"};
 const key=[tag,unit,start??"",r.end,accession].join("|");
 const index={schemaVersion:1,lastAttempt:last,issuers:{[cik]:{path:"data/sec-companyfacts/"+cik+".json",records:1,lastSuccess:last,status:"ok",listingIds:["XNYS:TEST"]}}};
 const doc={cik,taxonomy:"us-gaap",lastSuccess:last,records:{[key]:r}};
 const snapshot={schemaVersion:1,cik,taxonomy:"us-gaap",lastSuccess:last,lastAttempt:last,collectionStatus:"ok",sourceUrl:"https://www.sec.gov/search-filings/edgar-application-programming-interfaces",observations:[{...r,cik,taxonomy:"us-gaap",id:"sec:"+cik+":us-gaap:"+key}]};
 return {index,doc,snapshot};
}
const consumers=[s=>validateSnapshot(s),s=>pageObservations(s,{tag:"NotSelected"}),s=>selectFilingVintages(s,{mode:"as-of",asOf:"2024-12-31"}),s=>annualCashFlow(s,{asOf:"2024-12-31"}),s=>annualRatios(s,{asOf:"2024-12-31"})];
for(const [tag,[unit,period]] of Object.entries(concepts)){
 test("reviewed SEC structural contract "+tag,()=>{
  const correct=period==="instant"?null:"2025-12-31",inverse=correct===null?"2025-12-31":null;
  const good=fixture(tag,unit,correct);
  assert.equal(normalizeIssuer(good.index,good.doc,cik).observations.length,1);
  for(const run of consumers)run(good.snapshot);
  const bad=fixture(tag,unit,inverse);
  assert.throws(()=>normalizeIssuer(bad.index,bad.doc,cik),/invalid_observation_period_type/);
  for(const run of consumers)assert.throws(()=>run(bad.snapshot),/invalid_observation_period_type/);
  const wrongUnit=fixture(tag,unit==="USD"?"EUR":"USD",correct);
  assert.throws(()=>normalizeIssuer(wrongUnit.index,wrongUnit.doc,cik),/invalid_observation/);
  for(const run of consumers)assert.throws(()=>run(wrongUnit.snapshot),/invalid_observation/);
  const missing=fixture(tag,unit,correct);delete missing.snapshot.observations[0].start;
  assert.throws(()=>validateSnapshot(missing.snapshot),/invalid_observation/);
 });
}
