import test from 'node:test';
import assert from 'node:assert/strict';
import {annualCashFlow} from '../scripts/shared-sec-cash-flow.mjs';

function cases(assert,run){
 const cik="0000002488",accession="0000002488-26-000018",date="2026-02-01",tags=["NetCashProvidedByUsedInOperatingActivities","PaymentsToAcquirePropertyPlantAndEquipment","NetIncomeLoss"];
 const row=(i,v,patch={})=>{const a=patch.accession??accession;const start=patch.start??"2024-12-29",end=patch.end??"2025-12-27";return {id:`sec:${cik}:us-gaap:${[tags[i],"USD",start,end,a].join("|")}`,cik,taxonomy:"us-gaap",tag:tags[i],unit:"USD",start:"2024-12-29",end:"2025-12-27",filed:date,accession:a,form:"10-K",value:v,sourceUrl:`https://www.sec.gov/Archives/edgar/data/2488/${a.replaceAll("-","")}/${a}-index.htm`,...patch}};
 const rows=[row(0,120),row(1,20),row(2,60)];
 const snap=(r=rows)=>({schemaVersion:1,cik,taxonomy:"us-gaap",lastSuccess:"2026-12-09T00:00:00Z",lastAttempt:"2026-12-09T00:00:00Z",collectionStatus:"ok",sourceUrl:"https://www.sec.gov/search-filings/edgar-application-programming-interfaces",observations:r});
 const calc=(r=rows,asOf="2026-12-09")=>run(snap(r),{asOf}).periods;
 return [
 ["same filing free cash flow and cash conversion",()=>{const r=calc()[0];assert.equal(r.freeCashFlow,"100");assert.equal(r.cashConversionBasisPoints,"20000")}],
 ["missing capex not zero",()=>assert.equal(calc([rows[0],rows[2]])[0].freeCashFlow,null)],
 ["negative capex not abs transformed",()=>assert.equal(calc([rows[0],row(1,-20),rows[2]])[0].freeCashFlow,null)],
 ["zero capex is legitimate reported input",()=>assert.equal(calc([rows[0],row(1,0),rows[2]])[0].freeCashFlow,"120")],
 ["negative operating cash retained",()=>assert.equal(calc([row(0,-10),rows[1],rows[2]])[0].freeCashFlow,"-30")],
 ["nonpositive earnings block conversion ratio",()=>{const r=calc([rows[0],rows[1],row(2,-1)])[0];assert.equal(r.cashConversionBasisPoints,null);assert.equal(r.cashConversionReason,"nonpositive-net-income");assert.equal(r.freeCashFlowReason,null)}],
 ["missing and negative inputs have metric-specific reasons",()=>{const m=calc([rows[0],rows[2]])[0];assert.equal(m.freeCashFlowReason,"missing-concepts");assert.equal(m.cashConversionReason,null);const n=calc([rows[0],row(1,-20),rows[2]])[0];assert.equal(n.freeCashFlowReason,"negative-capex-review");assert.equal(n.cashConversionReason,null)}],
 ["forged or shared fact IDs rejected before calculation",()=>{for(const r of [[{...rows[0],id:"forged"},rows[1],rows[2]],rows.map(x=>({...x,id:rows[0].id}))])assert.throws(()=>calc(r),/invalid_observation_identity_or_duplicate/)}],
 ["missing earnings does not block FCF",()=>assert.equal(calc(rows.slice(0,2))[0].freeCashFlow,"100")],
 ["latest partial filing does not borrow earlier values",()=>assert.equal(calc([...rows,row(0,130,{accession:"0000002488-26-000019",filed:"2026-03-01",form:"10-K/A"})])[0].freeCashFlow,null)],
 ["future filing excluded",()=>assert.equal(calc(rows,"2026-01-31").length,0)],
 ["quarterly period excluded",()=>assert.equal(calc(rows.map(r=>({...r,form:"10-Q"}))).length,0)],
 ["multiple starts blocked",()=>assert.equal(calc([...rows,row(0,130,{start:"2024-12-28"})])[0].reason,"ambiguous-period-start")],
 ["same day alternate accession blocked",()=>assert.equal(calc([...rows,row(0,130,{accession:"0000002488-26-000019"})])[0].reason,"ambiguous-filing")],
 ["duplicate fact rejected",()=>assert.throws(()=>calc([...rows,rows[0]]),/duplicate/)],
 ["foreign unit rejected",()=>assert.throws(()=>calc([rows[0],{...rows[1],unit:"EUR"},rows[2]]),/invalid_observation/)],
 ["source mismatch rejected",()=>assert.throws(()=>calc([rows[0],{...rows[1],sourceUrl:"https://example.invalid/"},rows[2]]),/provenance/)],
 ["invalid later filing cannot enter historical consumer",()=>assert.throws(()=>calc([...rows,{...row(0,130,{accession:"0000002488-26-000019",filed:"2026-03-01"}),value:null}],"2026-02-01"),/invalid_observation/)],
 ["unrelated malformed fact rejected before filtering",()=>assert.throws(()=>calc([...rows,{...rows[0],tag:"Assets",start:null,value:null}]),/invalid_observation/)],
 ["valid fractional source value withheld without rounding",()=>{const p=calc([row(0,120.25),rows[1],rows[2]])[0];assert.equal(p.reason,"unsupported-integer-precision");assert.equal(p.freeCashFlow,null);assert.equal(p.cashConversionBasisPoints,null)}],
 ["exact difference beyond safe integer range",()=>assert.equal(calc([row(0,-9007199254740991),row(1,9007199254740991),rows[2]])[0].freeCashFlow,"-18014398509481982")],
 ["cutoff beyond acquisition fails",()=>assert.throws(()=>calc(rows,"2026-12-10"),/invalid_snapshot_or_cutoff/)]
 ];
}

for(const [name,run] of cases(assert,annualCashFlow))test(name,run);
