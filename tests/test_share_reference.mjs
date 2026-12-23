import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { test } from "node:test";
const js = readFileSync(new URL("../sw2/common-v2.js", import.meta.url),"utf8");
const {pairReferences, eodRows, quoteLink} = await import("data:text/javascript;base64,"+Buffer.from(js).toString("base64"));
const pair = {a:"ATCO-A.ST",b:"ATCO-B.ST",aPrice:20,bPrice:19,currency:"SEK",
  observationStatus:"reported",latestPairEligible:true, priceDate:"2026-12-11",
  aLatestDate:"2026-12-11",bLatestDate:"2026-12-11",
  aDailyMove:{method:"individual_daily_closes",date:"2026-12-11",previousDate:"2026-12-10",previousClose:18}};
test("separate share classes, no inferred prior and no fabricated dates",()=>{
  const [a,b]=pairReferences({shareClasses:[pair]});
  assert.equal(a.previous.close,18);
  assert.equal(a.listingId,"ref:XSTO:ATCO A");
  assert.equal(b.close,19);
  assert.equal(b.previous,undefined);
  for(const patch of [{currency:"EUR"},{b:"ATCO-B.HE"},{latestPairEligible:false},{aLatestDate:"2026-12-12"}])
    assert.deepEqual(pairReferences({shareClasses:[{...pair,...patch}]}),[]);
  assert.deepEqual(pairReferences({shareClasses:[pair,pair]}),[]);
  assert.equal(quoteLink({quoteSymbol:"javascript:bad.ST"}),null);
});
test("retention labelled, newer Cboe close remains intact",()=>{
  const d={context:{shareClasses:[{...pair,observationStatus:"retained",latestPairEligible:false}]},
    cb:{session:"2026-12-14",rows:[{listingId:"ref:XSTO:ATCO A",mic:"XSTO",currency:"SEK",close:25,date:"2026-12-14"}]}};
  const rows=eodRows(d);
  assert.equal(rows.length,2);
  assert.equal(rows.find(r=>r.close===25).src,"Cboe Europe");
  assert.equal(rows.find(r=>r.close===19).priceStatus,"retained");
});
