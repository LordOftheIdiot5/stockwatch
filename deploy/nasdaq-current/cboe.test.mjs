import test from "node:test";
import assert from "node:assert/strict";
import {readCboeResult,readCboe,validateCboe,cboeHtml} from "./cboe.mjs";
import {scopeRows} from "./listing-scope.mjs";
const now=Date.parse("2026-12-03T07:00:00Z");
const inv=[{id:"A",mic:"XHEL",name:"Example",isin:"FI0009000681"}];
const row={listingId:"A",isin:"FI0009000681",mic:"XHEL",currency:"EUR",executionMic:"CEUX",kind:"observed_ceux_clob_daily_ohlc",date:"2026-12-02",officialClose:false,open:"4.0000",high:"5.0000",low:"3.0000",close:"4.5000",eligibleTradeCount:50};
const doc={schemaVersion:1,source:"Cboe Europe CEUX public post-trade daily file",sourceUrl:"https://www.cboe.com/markets/eu/equities/transparency-data/",policy:"https://cdn.cboe.com/resources/participant_resources/Cboe_Europe_Data_Policy_August_2026.pdf",scope:"completed_session_eod_aggregate",date:"2026-12-02",checkedAt:"2026-12-03T06:25:00Z",rows:[row]};
test("valid completed-session aggregates",()=>assert.equal(validateCboe(doc,inv,[],now).length,1));
test("reject identity, price bounds, official-close claim and expiry",()=>{
 for(const change of [{isin:"FI0009000682"},{currency:"SEK"},{high:"3.0000"},{low:"5.0000"},{officialClose:true}])assert.deepEqual(validateCboe({...doc,rows:[{...row,...change}]},inv,[],now),[]);
 assert.deepEqual(validateCboe({...doc,rows:[row,row]},inv,[],now),[]);
 assert.deepEqual(validateCboe(doc,inv,[],now+48*3600000),[]);
});
test("four-source summary and clear alternate venue",()=>{
 const h=cboeHtml(validateCboe(doc,inv,[],now),{combined:1,universe:1,additional:1,baseline:0});
 assert.match(h,/Nasdaq\/Euronext\/Aquis\/Cboe/);
 assert.match(h,/not the primary exchange official closing price/);
});

test("reviewed expanded identities accept only matching CEUX observations",()=>{const identity={id:"grid:XETR:ENR",name:"Siemens Energy",mic:"XETR",isin:"DE000ENER6Y0"};const r={...row,listingId:identity.id,mic:"XETR",isin:identity.isin};assert.equal(validateCboe({...doc,rows:[r]},[identity],[],now).length,1);assert.equal(validateCboe({...doc,rows:[{...r,isin:"DE0005190003"}]},[identity],[],now).length,0);assert.equal(validateCboe({...doc,rows:[r]},[],[],now).length,0)});

test("Friday verification bridges weekend and Monday within existing source-date cap",()=>{
 const friday={...doc,date:"2026-12-03",checkedAt:"2026-12-04T06:25:00Z",rows:[{...row,date:"2026-12-03"}]};
 for(const at of ["2026-12-05T13:00:00Z","2026-12-06T12:39:00Z","2026-12-07T06:25:00Z","2026-12-07T12:25:00Z"]){
  const rows=validateCboe(friday,inv,[],Date.parse(at));assert.equal(rows.length,1,at);assert.equal(rows[0].date,"2026-12-03");
 }
 assert.deepEqual(validateCboe(friday,inv,[],Date.parse("2026-12-07T12:25:00.001Z")),[]);
 assert.deepEqual(validateCboe(friday,inv,[],Date.parse("2026-12-08T00:00:00Z")),[]);
 const old={...friday,date:"2026-12-02",rows:[{...row,date:"2026-12-02"}]};
 assert.deepEqual(validateCboe(old,inv,[],Date.parse("2026-12-07T00:00:00Z")),[]);
 assert.deepEqual(validateCboe(friday,inv,[],Date.parse("2026-12-04T06:24:59Z")),[]);
 assert.match(cboeHtml(validateCboe(friday,inv,[],Date.parse("2026-12-06T12:39:00Z")),{combined:1,universe:1,additional:1,baseline:0}),/last-known aggregate/);
});
test("ordinary weekday verification still expires after 30 hours",()=>{
 assert.equal(validateCboe(doc,inv,[],Date.parse("2026-12-04T12:25:00Z")).length,1);
 assert.deepEqual(validateCboe(doc,inv,[],Date.parse("2026-12-04T12:25:00.001Z")),[]);
});

const id="grid:XETR:ENR";
const enr={...row,listingId:id,mic:"XETR",isin:"DE000ENER6Y0"};
const inventory=[...inv,{id,mic:"XETR",isin:enr.isin,name:"Siemens Energy"}];
function mock(data){
 const bytes=new TextEncoder().encode(typeof data==="string"?data:JSON.stringify(data));
 return {REFERENCES:{get:async()=>({size:bytes.length,arrayBuffer:async()=>bytes.buffer})}};
}
async function check(env,expected,at=now){
 const result=await readCboeResult(env,inventory,[],at,id);
 const visible=scopeRows(result.rows,id);
 assert.equal(result.reason,expected);
 assert.equal(visible.length,expected?0:1);
 const html=cboeHtml(visible,{combined:1,universe:2,additional:1,baseline:0},result.reason);
 assert.doesNotMatch(html,/Example|private_marker|FI0009000681|DE000ENER6Y0/);
 assert.equal(html.includes('role="status"'),!!expected);
 return html;
}
test("only a validated exact listing reaches the scoped display",async()=>{
 assert.match(await check(mock({...doc,rows:[row,enr]}),null),/Siemens Energy/);
 assert.match(await check(mock(doc),"absent"),/exact listing/);
 assert.equal((await readCboe(mock(doc),inventory,[],now)).length,1);
});
test("alternate venue, invalid price and retained rows cannot replace the listing",async()=>{
 for(const delta of [{mic:"XHEL"},{executionMic:"XETR"},{close:"0.0000"},{priceStatus:"retained"},{retained:true},{retained:"true"},{observationStatus:"retained"},{priceStatus:"unavailable"}]){
  assert.match(await check(mock({...doc,rows:[row,{...enr,...delta}]}),"ineligible"),/did not pass/);
 }
 await check(mock({...doc,rows:[{...row,eligibleTradeCount:0}]}),"empty");
});
test("invalid aggregates remain distinct from age and read failures",async()=>{
 for(const d of ["private_marker",{...doc,rows:[]},{...doc,rows:[row,row]},{...doc,source:"private_marker"}])
  assert.match(await check(mock(d),"invalid"),/failed validation/);
 await check(mock(doc),"expired",now+32*3600000);
 await check({REFERENCES:{get:async()=>null}},"unavailable");
 await check({REFERENCES:{get:async()=>{throw Error("private_marker")}}},"unavailable");
 await check({CBOE_EOD_DISABLED:"true"},"disabled");
 assert.doesNotMatch(cboeHtml([],{},"private_marker"),/private_marker/);
});
