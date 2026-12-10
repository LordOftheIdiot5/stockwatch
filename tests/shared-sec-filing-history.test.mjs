import test from 'node:test';
import assert from 'node:assert/strict';
import {summarizeFilingHistory} from '../scripts/shared-sec-filing-history.mjs';

function cases(assert,run){
 const cik="0000000001",lastSuccess="2026-12-09T00:00:00Z",base={schemaVersion:1,cik,taxonomy:"us-gaap",lastSuccess,lastAttempt:lastSuccess,collectionStatus:"ok",sourceUrl:"https://www.sec.gov/search-filings/edgar-application-programming-interfaces"};
 const row=(id,value,filed="2026-02-01",patch={})=>{
  const accession="0000000001-26-"+String(id.charCodeAt(0)).padStart(6,"0");
  const r={cik,taxonomy:"us-gaap",tag:"Assets",unit:"USD",start:null,end:"2025-12-31",filed,value,accession,form:"10-K",sourceUrl:`https://www.sec.gov/Archives/edgar/data/1/${accession.replaceAll("-","")}/${accession}-index.htm`,...patch};
  return {...r,id:`sec:${cik}:us-gaap:${[r.tag,r.unit,r.start??"",r.end,r.accession].join("|")}`};
 };
 const calc=(observations,asOf="2026-12-09")=>run({...base,observations},{asOf}).counts;
 return [
 ["empty snapshot",()=>assert.equal(calc([]).exactPeriods,0)],
 ["single day",()=>assert.equal(calc([row("a",1)]).singleFilingDay,1)],
 ["same value repeated on later dates",()=>assert.equal(calc([row("a",1),row("b",1,"2026-03-01")]).consistentAcrossDays,1)],
 ["different value on later dates",()=>assert.equal(calc([row("a",1),row("b",2,"2026-03-01")]).differentAcrossDays,1)],
 ["same-day different values withheld",()=>{const c=calc([row("a",1),row("b",2),row("c",3,"2026-03-01")]);assert.equal(c.ambiguousSameDay,1);assert.equal(c.differentAcrossDays,0)}],
 ["identical same-day copies are not multiple filing days",()=>assert.equal(calc([row("a",1),row("b",1)]).multipleFilingDays,0)],
 ["future observation excluded",()=>assert.equal(calc([row("a",1),row("b",2,"2026-03-01")],"2026-02-01").observations,1)],
 ["concepts and units stay separate",()=>assert.equal(calc([row("a",1),row("b",1,undefined,{tag:"Liabilities"}),row("c",1,undefined,{tag:"CommonStockSharesOutstanding",unit:"shares"})]).exactPeriods,3)],
 ["duration and instant concepts remain distinct",()=>assert.equal(calc([row("a",1),row("b",1,undefined,{tag:"Revenues",start:"2025-01-01"})]).exactPeriods,2)],
 ["reject forged source, future invalid row and wrong period before cutoff",()=>{for(const r of [{...row("a",1),sourceUrl:"https://example.invalid/"},{...row("b",1,"2026-03-01"),id:"forged"},{...row("c",1),value:null},row("d",1,undefined,{start:"2025-01-01"}),row("e",1,undefined,{tag:"Revenues"})])assert.throws(()=>calc([r],"2026-02-01"),/invalid_|provenance/)}],
 ["duplicate observation rejected",()=>assert.throws(()=>calc([row("a",1),row("a",2)]),/invalid_observation/)],
 ["identity mismatch rejected",()=>assert.throws(()=>calc([row("a",1,undefined,{cik:"0000000002"})]),/invalid_observation/)],
 ["future cutoff rejected",()=>assert.throws(()=>calc([],"2026-12-10"),/invalid_snapshot_or_cutoff/)]
 ];
}

for(const [name,run] of cases(assert,summarizeFilingHistory))test(name,run);
