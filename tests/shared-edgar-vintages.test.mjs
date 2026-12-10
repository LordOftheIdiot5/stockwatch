import test from 'node:test';
import assert from 'node:assert/strict';
import {normalizeIssuer,selectFilingVintages} from '../scripts/shared-edgar.mjs';

function vintageFixture(){
  const cik="0000000001",lastSuccess="2026-12-09T06:08:28Z",records={};
  const list=[
    ["Revenues","USD","2024-01-01","2024-12-31","2025-03-01","0000000001-25-000001",100,"10-K"],
    ["Revenues","USD","2024-01-01","2024-12-31","2026-03-01","0000000001-26-000002",105,"10-K"],
    ["Revenues","USD","2024-01-01","2024-12-31","2026-03-01","0000000001-26-000003",105,"10-K/A"],
    ["Revenues","USD","2024-01-01","2024-03-31","2024-05-01","0000000001-24-000001",20,"10-Q"],
    ["Assets","USD",null,"2024-12-31","2025-03-01","0000000001-25-000001",500,"10-K"],
    ["NetIncomeLoss","USD","2025-01-01","2025-12-31","2026-03-01","0000000001-26-000002",50,"10-K"]];
  for(const [tag,unit,start,end,filed,accession,value,form] of list){const r={tag,unit,start,end,filed,accession,value,form,sourceUrl:`https://www.sec.gov/Archives/edgar/data/1/${accession.replaceAll("-","")}/${accession}-index.htm`};records[[tag,unit,start??"",end,accession].join("|")]=r;}
  return {index:{schemaVersion:1,lastAttempt:lastSuccess,issuers:{[cik]:{path:`data/sec-companyfacts/${cik}.json`,records:list.length,lastSuccess,status:"ok",listingIds:["XNYS:TEST"]}}},document:{cik,taxonomy:"us-gaap",lastSuccess,records},cik};
}

function vintageChecks(assert,normalizeIssuer,selectFilingVintages){
 const snap=()=>{const {index,document,cik}=vintageFixture();return normalizeIssuer(index,document,cik)};
 const annual=r=>r.periods.find(p=>p.tag==="Revenues"&&p.start==="2024-01-01"&&p.end==="2024-12-31");
 return [
 ["first retained filing is preserved",()=>{const r=annual(selectFilingVintages(snap(),{mode:"first"}));assert.equal(r.value,100);assert.equal(r.selectedFiled,"2025-03-01");}],
 ["latest keeps same-day corroborating evidence",()=>{const r=annual(selectFilingVintages(snap()));assert.equal(r.value,105);assert.equal(r.selectedEvidence.length,2);}],
 ["historical cutoff excludes future filings and future-only periods",()=>{const r=selectFilingVintages(snap(),{mode:"as-of",asOf:"2025-03-01"});assert.equal(annual(r).value,100);assert.equal(annual(r).retainedEligibleVintages,1);assert.equal(r.periods.some(p=>p.tag==="NetIncomeLoss"),false);assert.equal(r.periods.every(p=>p.selectedEvidence.every(e=>e.filed<="2025-03-01")),true);}],
 ["conflicting latest date yields null rather than arbitrary choice",()=>{const s=snap();s.observations.find(r=>r.accession==="0000000001-26-000003").value=99;const r=annual(selectFilingVintages(s));assert.equal(r.value,null);assert.equal(r.status,"same-day-conflict");assert.equal(r.selectedEvidence.length,2);}],
 ["exact period and concept remain separate",()=>{const r=selectFilingVintages(snap(),{tag:"Revenues",unit:"USD"});assert.equal(r.periods.length,2);assert.equal(r.periods[0].value,20);assert.equal(r.periods[1].value,105);}],
 ["no data before first filing",()=>{assert.equal(selectFilingVintages(snap(),{mode:"as-of",asOf:"2024-01-01"}).periods.length,0);}],
 ["invalid mode, date and post-collection cutoff reject",()=>{const s=snap();for(const opts of [{mode:"bad"},{mode:"as-of",asOf:"2025-02-30"},{mode:"as-of",asOf:"2026-12-10"},{mode:"latest",asOf:"2025-01-01"},{mode:"as-of"}])assert.throws(()=>selectFilingVintages(s,opts),/invalid_/);}],
 ["does not mutate input or expose references",()=>{const s=snap(),before=JSON.stringify(s);const r=annual(selectFilingVintages(s));r.selectedEvidence[0].value=-1;assert.equal(JSON.stringify(s),before);}],
 ["amendment does not replace other concepts",()=>{const s=snap();assert.equal(selectFilingVintages(s).periods.find(p=>p.tag==="Assets").value,500);}]
 ];
}

for(const [name,run] of vintageChecks(assert,normalizeIssuer,selectFilingVintages)) test(name,run);
