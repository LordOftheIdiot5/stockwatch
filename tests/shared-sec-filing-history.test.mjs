import test from 'node:test';
import assert from 'node:assert/strict';
import {summarizeFilingHistory} from '../scripts/shared-sec-filing-history.mjs';

function cases(assert,run){
 const cik="0000000001",base={schemaVersion:1,cik,taxonomy:"us-gaap",lastSuccess:"2026-12-09T00:00:00Z"};
 const row=(id,value,filed="2026-02-01",patch={})=>({id,cik,taxonomy:"us-gaap",tag:"Assets",unit:"USD",start:null,end:"2025-12-31",filed,value,...patch});
 const calc=(observations,asOf="2026-12-09")=>run({...base,observations},{asOf}).counts;
 return [
 ["empty snapshot",()=>assert.equal(calc([]).exactPeriods,0)],
 ["single day",()=>assert.equal(calc([row("a",1)]).singleFilingDay,1)],
 ["same value repeated on later dates",()=>assert.equal(calc([row("a",1),row("b",1,"2026-03-01")]).consistentAcrossDays,1)],
 ["different value on later dates",()=>assert.equal(calc([row("a",1),row("b",2,"2026-03-01")]).differentAcrossDays,1)],
 ["same-day different values withheld",()=>{const c=calc([row("a",1),row("b",2),row("c",3,"2026-03-01")]);assert.equal(c.ambiguousSameDay,1);assert.equal(c.differentAcrossDays,0)}],
 ["identical same-day copies are not multiple filing days",()=>assert.equal(calc([row("a",1),row("b",1)]).multipleFilingDays,0)],
 ["future observation excluded",()=>assert.equal(calc([row("a",1),row("b",2,"2026-03-01")],"2026-02-01").observations,1)],
 ["concepts and units stay separate",()=>assert.equal(calc([row("a",1),row("b",1,undefined,{tag:"Liabilities"}),row("c",1,undefined,{unit:"shares"})]).exactPeriods,3)],
 ["duration and instant distinct",()=>assert.equal(calc([row("a",1),row("b",1,undefined,{start:"2025-01-01"})]).exactPeriods,2)],
 ["duplicate observation rejected",()=>assert.throws(()=>calc([row("a",1),row("a",2)]),/invalid_observation/)],
 ["identity mismatch rejected",()=>assert.throws(()=>calc([row("a",1,undefined,{cik:"0000000002"})]),/invalid_observation/)],
 ["future cutoff rejected",()=>assert.throws(()=>calc([],"2026-12-10"),/invalid_snapshot_or_cutoff/)]
 ];
}

for(const [name,run] of cases(assert,summarizeFilingHistory))test(name,run);
