import test from 'node:test';
import assert from 'node:assert/strict';
import {buildSyntheticTransactionView} from '../scripts/shared-transaction-explorer.mjs';

function fixture(){
 const m=(factId,basis,measurementDate,reportedMinorUnits,status)=>({factId:"synthetic:"+factId,basis,measurementDate,reportedMinorUnits,status,currency:"USD",exponent:2,precisionMinorUnits:"100000000"});
 const event=(name,kind,eventDate,publishedDate,issuerId,measurements)=>({eventId:"synthetic:"+name,kind,eventDate,publishedDate,source:{documentId:"synthetic:doc-"+name,issuerId,section:"Illustrative disclosure",reference:"https://example.invalid/"+name},measurements});
 return {dataset:"synthetic",transactionId:"synthetic:deal-01",scopeId:"synthetic:whole",title:"Illustrative acquisition",parties:[{entityId:"synthetic:buyer",name:"Example Buyer",role:"buyer"},{entityId:"synthetic:target",name:"Example Target",role:"target"}],events:[
 event("completion","completion","2025-06-30","2025-07-01","synthetic:target",[]),
 event("announcement","announcement","2025-01-10","2025-01-10","synthetic:buyer",[m("ev","enterprise-value","2025-01-10","15000000000","announced")]),
 event("accounting","accounting-disclosure","2025-06-30","2025-08-01","synthetic:buyer",[m("gross","gross-consideration","2025-06-30","13000000000","final"),m("cash","net-proceeds","2025-06-30",null,"unknown")]),
 event("revision","measurement-revision","2025-06-30","2026-02-01","synthetic:buyer",[m("revised","gross-consideration","2025-06-30","13100000000","final")])
 ]};
}

function cases(assert,build){
 const edit=(fn)=>{const f=fixture();fn(f);return build(f)};
 return [
 ["publication timeline sorted",()=>{const r=build(fixture());assert.equal(r.events.map(e=>e.kind).join(","),"announcement,completion,accounting-disclosure,measurement-revision")}],
 ["cutoff excludes later published events even when their measurement date is earlier",()=>{const r=build(fixture(),{asOf:"2025-07-01"});assert.equal(r.events.length,2);assert.equal(r.events.flatMap(e=>e.measurements).length,1)}],
 ["empty cutoff returns no event or party information",()=>{const r=build(fixture(),{asOf:"2024-12-31"});assert.equal(r.events.length,0);assert.equal(r.parties.length,0)}],
 ["original and revised figures preserved independently",()=>{const r=build(fixture());assert.equal(r.events[2].measurements[0].reportedMinorUnits,"13000000000");assert.equal(r.events[3].measurements[0].reportedMinorUnits,"13100000000")}],
 ["unknown amount and approximate precision preserved",()=>{const r=build(fixture());assert.equal(r.events[2].measurements[1].reportedMinorUnits,null);assert.equal(r.events[2].measurements[0].precisionMinorUnits,"100000000")}],
 ["unregistered source issuer rejected",()=>assert.throws(()=>edit(f=>f.events[0].source.issuerId="synthetic:other"),/invalid_event/)],
 ["duplicate events and facts rejected",()=>{assert.throws(()=>edit(f=>f.events.push(f.events[0])),/invalid_event/);assert.throws(()=>edit(f=>f.events[2].measurements[0].factId=f.events[1].measurements[0].factId),/invalid_measurement/)}],
 ["non-synthetic records and external URLs rejected",()=>{assert.throws(()=>edit(f=>f.dataset="real"),/invalid_record/);assert.throws(()=>edit(f=>f.events[0].source.reference="https://example.com/real"),/invalid_event/)}],
 ["invalid date and future measurement rejected",()=>{assert.throws(()=>build(fixture(),{asOf:"2025-02-30"}),/invalid_cutoff/);assert.throws(()=>edit(f=>f.events[1].measurements[0].measurementDate="2025-01-11"),/invalid_measurement/)}],
 ["exact amounts remain strings and input not mutated",()=>{const f=fixture();f.events[1].measurements[0].reportedMinorUnits="900719925474099312345";const before=JSON.stringify(f);const r=build(f);assert.equal(r.events[0].measurements[0].reportedMinorUnits,"900719925474099312345");r.events[0].measurements[0].reportedMinorUnits="0";assert.equal(JSON.stringify(f),before)}],
 ["unknown arbitrary record fields not emitted",()=>{const r=edit(f=>{f.events[0].privateNote="not exported";f.parties[0].extra="not exported"});assert.equal(Object.hasOwn(r.events[1],"privateNote"),false);assert.equal(Object.hasOwn(r.parties[0],"extra"),false)}]
 ];
}

for(const [name,run] of cases(assert,buildSyntheticTransactionView))test(name,run);
