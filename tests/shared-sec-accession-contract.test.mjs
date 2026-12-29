import test from "node:test";
import assert from "node:assert/strict";
import {readFileSync} from "node:fs";
import {normalizeIssuer,validateSnapshot,pageObservations,selectFilingVintages} from "../scripts/shared-edgar.mjs";
import {annualCashFlow} from "../scripts/shared-sec-cash-flow.mjs";
import {annualRatios} from "../scripts/shared-sec-ratios.mjs";
import {summarizeFilingHistory} from "../scripts/shared-sec-filing-history.mjs";
import {balanceSheetRatios} from "../scripts/shared-sec-balance-ratios.mjs";
import {diagnoseRatioInputs} from "../scripts/shared-sec-ratio-inputs.mjs";
import {annualHistoryCoverage} from "../scripts/shared-sec-history-coverage.mjs";
const cik="0000000001",last="2026-12-09T00:00:00Z";
function row(tag,patch={}){
 const r={tag,unit:"USD",start:tag==="Assets"?null:"2025-01-01",end:"2025-12-31",filed:"2026-03-01",accession:"0000000002-26-000001",form:"10-K",value:100,...patch};
 r.sourceUrl="https://www.sec.gov/Archives/edgar/data/1/"+r.accession.replaceAll("-","")+"/"+r.accession+"-index.htm";
 return r;
}
const key=r=>[r.tag,r.unit,r.start??"",r.end,r.accession].join("|");
function fixture(rows){
 const records=Object.fromEntries(rows.map(r=>[key(r),r]));
 const index={schemaVersion:1,lastAttempt:last,issuers:{[cik]:{path:"data/sec-companyfacts/"+cik+".json",lastSuccess:last,status:"ok",records:Object.keys(records).length,listingIds:["XNYS:TEST"]}}};
 const doc={cik,taxonomy:"us-gaap",lastSuccess:last,records};
 const snapshot={schemaVersion:1,cik,taxonomy:"us-gaap",lastSuccess:last,lastAttempt:last,collectionStatus:"ok",sourceUrl:"https://www.sec.gov/search-filings/edgar-application-programming-interfaces",observations:rows.map(r=>({...r,cik,taxonomy:"us-gaap",id:"sec:"+cik+":us-gaap:"+key(r)}))};
 return {index,doc,snapshot};
}
const cut={asOf:"2026-03-01"};
const consumers=[validateSnapshot,s=>pageObservations(s,{tag:"Assets"}),s=>selectFilingVintages(s,{mode:"as-of",...cut}),s=>annualCashFlow(s,cut),s=>annualRatios(s,cut),s=>summarizeFilingHistory(s,cut),s=>balanceSheetRatios(s,cut),s=>diagnoseRatioInputs(s,cut),s=>annualHistoryCoverage(s,cut)];
for(const patch of [{form:"10-K/A"},{filed:"2026-04-01"}]){
 test("same accession contradictory "+Object.keys(patch)[0]+" rejected before every consumer cutoff",()=>{
  const f=fixture([row("Revenues"),row("NetIncomeLoss",patch),row("NetCashProvidedByUsedInOperatingActivities"),row("PaymentsToAcquirePropertyPlantAndEquipment")]);
  assert.throws(()=>normalizeIssuer(f.index,f.doc,cik),/invalid_accession_metadata_conflict/);
  for(const run of consumers)assert.throws(()=>run(f.snapshot),/invalid_accession_metadata_conflict/);
 });
}
test("same accession multiple exact concepts and periods; amendments and same-day distinct accessions allowed",()=>{
 const f=fixture([row("Revenues"),row("NetIncomeLoss"),row("Assets"),row("Revenues",{start:"2024-01-01",end:"2024-12-31"}),row("Revenues",{accession:"0000000002-26-000002",form:"10-K/A"}),row("Revenues",{accession:"0000000002-26-000003",filed:"2026-04-01"})]);
 assert.equal(normalizeIssuer(f.index,f.doc,cik).observations.length,6);
 for(const run of consumers)run(f.snapshot);
 assert.throws(()=>validateSnapshot({...f.snapshot,observations:[...f.snapshot.observations,f.snapshot.observations[0]]}),/duplicate/);
});
test("retained corpus accession metadata consistency",()=>{
 const read=p=>JSON.parse(readFileSync(new URL("../"+p,import.meta.url),"utf8"));
 const index=read("data/sec-companyfacts/index.json");let issuers=0,facts=0,accessions=0;
 for(const [c,m] of Object.entries(index.issuers)){
  const s=normalizeIssuer(index,read(m.path),c);
  validateSnapshot(s);
  issuers++;facts+=s.observations.length;accessions+=new Set(s.observations.map(r=>r.accession)).size;
 }
 assert.equal(issuers,Object.keys(index.issuers).length);
 assert.equal(facts,Object.values(index.issuers).reduce((n,m)=>n+m.records,0));
 console.log("SEC_ACCESSION_CONSISTENCY",JSON.stringify({issuers,facts,issuerAccessions:accessions,conflicts:0}));
});
