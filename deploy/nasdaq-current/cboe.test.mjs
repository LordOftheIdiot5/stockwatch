import test from "node:test";
import assert from "node:assert/strict";
import {validateCboe,cboeHtml} from "./cboe.mjs";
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
