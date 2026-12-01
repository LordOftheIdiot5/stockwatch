import test from "node:test";
import assert from "node:assert/strict";
import {csv,snapshot,marketOpen,mergeCurrent} from "./csv.mjs";
const header="Trading date and time;Instrument identification code;Price;Missing Price;Price currency;Price notation;Quantity;Venue of execution;Trading system;Publication date and time;Venue of publication;Transaction identification code;Flags";
const t={listingId:"ref:XHEL:NOKIA",symbol:"NOKIA",isin:"FI0009000681",mic:"XHEL",currency:"EUR"};
const now=Date.parse("2026-12-01T12:45:00Z");
function files(){return Array.from({length:5},(_,i)=>{const m=String(20+i);const stamp="2026-12-01T12:"+m+":01.123456Z";return {name:"NordicEquity-posttrade-2026-12-01T13"+m+".csv",text:'"sep=;"\r\n'+header+"\r\n"+[stamp,t.isin,"5.21","","EUR","MONE","10","XHEL","CLOB",stamp,"XHEL","T"+i,"ALGO"].join(";")+"\r\n"};});}
test("five exact source minutes",()=>{const r=snapshot(files(),[t],now);assert.equal(r.counts.published,1);assert.equal(r.value.rows[0].tradeTime,"2026-12-01T12:24:01.123456Z")});
test("reject gap and incomplete delay",()=>{let f=files();f[4].name="NordicEquity-posttrade-2026-12-01T1325.csv";assert.throws(()=>snapshot(f,[t],now));assert.throws(()=>snapshot(files(),[t],Date.parse("2026-12-01T12:39:30Z")))});
test("reject correction and malformed data",()=>{let f=files();f[4].text=f[4].text.replace("ALGO","CANC");assert.throws(()=>snapshot(f,[t],now));assert.throws(()=>csv("invalid;header"))});
test("preserve microseconds",()=>{let f=files();let r=f[4].text.split("\r\n")[2];f[4].text+=r.replaceAll("123456","123457").replace("5.21","5.22").replace("T4","T5")+"\r\n";assert.equal(snapshot(f,[t],now).value.rows[0].price,"5.22")});
test("market window",()=>{assert.equal(marketOpen(now),true);assert.equal(marketOpen(Date.parse("2026-12-05T12:45:00Z")),false)});

const t2={listingId:"ref:XHEL:FORTUM",symbol:"FORTUM",isin:"FI0009007132",mic:"XHEL",currency:"EUR"};
function newerFiles(target=t2,flag="ALGO"){
 return Array.from({length:5},(_,i)=>{const m=String(25+i);const stamp="2026-12-01T12:"+m+":01.123456Z";return {name:"NordicEquity-posttrade-2026-12-01T13"+m+".csv",text:'"sep=;"\r\n'+header+"\r\n"+[stamp,target.isin,"8.21","","EUR","MONE","10","XHEL","CLOB",stamp,"XHEL","N"+i,flag].join(";")+"\r\n"};});
}
test("accumulate current observations across sampled batches without history",()=>{
 const previous=snapshot(files(),[t,t2],now).value;
 const n=Date.parse("2026-12-01T12:50:00Z");
 const batch=snapshot(newerFiles(),[t,t2],n,{allowEmpty:true});
 const merged=mergeCurrent(previous,batch,[t,t2],n);
 assert.equal(merged.rows.length,2);
 assert.equal(merged.rows.find(r=>r.listingId===t.listingId).tradeTime,previous.rows[0].tradeTime);
 assert.equal(merged.checkedAt,batch.value.checkedAt);
 const stale={...previous,checkedAt:"2026-11-28T12:45:00Z"};
 assert.equal(mergeCurrent(stale,batch,[t,t2],n).rows.length,1);
});
test("correction and invalidation remove affected retained listing",()=>{
 const previous=snapshot(files(),[t],now).value;
 const n=Date.parse("2026-12-01T12:50:00Z");
 const batch=snapshot(newerFiles(t,"CANC"),[t],n,{allowEmpty:true});
 assert.equal(batch.value.rows.length,0);
 assert.deepEqual(batch.withheld,[t.listingId]);
 assert.equal(mergeCurrent(previous,batch,[t],n).rows.length,0);
});
test("identity mismatch does not carry old price into new listing",()=>{
 const previous=snapshot(files(),[t],now).value;
 const n=Date.parse("2026-12-01T12:50:00Z");
 const batch=snapshot(newerFiles(),[t2],n,{allowEmpty:true});
 assert.equal(mergeCurrent(previous,batch,[t2],n).rows.length,1);
});
test("same-time conflicting retained observation is removed",()=>{
 const previous=snapshot(files(),[t],now).value;
 const batch=snapshot(files(),[t],now,{allowEmpty:true});
 batch.value.rows[0].price="5.22";
 assert.equal(mergeCurrent(previous,batch,[t],now).rows.length,0);
});
