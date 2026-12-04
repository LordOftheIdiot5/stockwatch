import test from "node:test";
import assert from "node:assert/strict";
import {validateEuronext,readEuronext,combinedCoverage,euronextHtml} from "./euronext.mjs";
const now=Date.parse("2026-12-02T12:00:00Z");
const inventory=[{id:"A",mic:"XOSL",name:"Example <company>",priceDate:null},{id:"B",mic:"XOSL",name:"Already priced",priceDate:"2026-12-01"}];
const row={listingId:"A",mic:"XOSL",currency:"NOK",price:"10.25",date:"2026-12-01",tradeTime:"2026-12-01T15:00:00Z",publicationTime:"2026-12-01T15:00:01Z",kind:"observed_central_order_book_last_trade_not_official_close",officialClose:false};
const doc={schemaVersion:1,source:"Euronext",sourceTerms:"https://marketdata.euronext.com/data-reporting-service/trades-file",scope:"free_noncommercial_current_display",checkedAt:"2026-12-02T06:35:00Z",maxTradeAgeHours:48,maxSnapshotAgeHours:24,rows:[row]};
test("valid prior session, original listing identity and date",()=>{const r=validateEuronext(doc,inventory,now);assert.equal(r.length,1);assert.equal(r[0].name,"Example <company>")});
test("reject stale, wrong currency, false close, same day and ambiguous rows",()=>{
 assert.deepEqual(validateEuronext(doc,inventory,now+48*3600000),[]);
 for(const change of [{currency:"EUR"},{officialClose:true},{date:"2026-12-02"},{mic:"XPAR"},{price:"NaN"}])assert.deepEqual(validateEuronext({...doc,rows:[{...row,...change}]},inventory,now),[]);
 assert.deepEqual(validateEuronext({...doc,rows:[row,row]},inventory,now),[]);
});
test("combined coverage uses unique original listing IDs",()=>assert.deepEqual(combinedCoverage(inventory,[row],[row,{listingId:"B"},{listingId:"unlisted"}]),{universe:2,baseline:1,additional:1,combined:2}));
test("reads only fixed latest object and honors disable",async()=>{
 const raw=new TextEncoder().encode(JSON.stringify(doc));
 const env={REFERENCES:{get:async k=>{assert.equal(k,"euronext-current/v1/latest.json");return {size:raw.byteLength,arrayBuffer:async()=>raw.buffer}}}};
 assert.equal((await readEuronext(env,inventory,now)).length,1);
 assert.deepEqual(await readEuronext({...env,EURONEXT_FREE_DISPLAY_DISABLED:"true"},inventory,now),[]);
});
test("disclaimer, escaped display names and no raw data links",()=>{
 const html=euronextHtml(validateEuronext(doc,inventory,now),{combined:2,universe:2,additional:1,baseline:1});
 assert.match(html,/© 2026 Euronext N.V. All Rights Reserved/);
 assert.match(html,/Example &lt;company&gt;/);
 assert.match(html,/not official close/);
 assert.match(html,/Combined dated coverage: 2 \/ 2/);
 assert.doesNotMatch(html,/euronext-current\/v1\/latest.json/);
});

test("Oslo Growth and Expand preserve their reviewed segment and NOK currency",()=>{for(const mic of ["MERK","XOAS"]){const inv=[{...inventory[0],mic}];const r={...row,mic};assert.equal(validateEuronext({...doc,rows:[r]},inv,now).length,1);assert.deepEqual(validateEuronext({...doc,rows:[r]},inventory,now),[]);assert.deepEqual(validateEuronext({...doc,rows:[{...r,currency:"EUR"}]},inv,now),[]);}});
