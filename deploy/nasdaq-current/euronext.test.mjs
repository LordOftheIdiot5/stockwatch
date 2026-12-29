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

import paperService from "./euronext.mjs";
import {createHash} from "node:crypto";
import {readFileSync} from "node:fs";

const paperUrl = "https://stock.internal/v1/xosl/paper";
const asOf = "2026-12-27T23:20:00Z"; // Monday in Oslo, previous session Wednesday.
const pairs = [
  ["EQNR","NO0010096985"], ["DNB","NO0010161896"], ["MOWI","NO0003054108"],
  ["TEL","NO0010063308"], ["ORK","NO0003733800"],
].map(([ticker, isin]) => ({listingId:"ref:XOSL:" + ticker, isin}));
const prefix = "euronext-last-trade/v1/";
const hash = input => createHash("sha256").update(input).digest("hex");
// Mirror euronext_last_trade_r2.encoded (sorted keys, compact UTF-8).
const encode = value => Buffer.from(JSON.stringify(value, (_, v) =>
  v && typeof v === "object" && !Array.isArray(v) ? Object.fromEntries(Object.entries(v).sort()) : v));

function fixture(t, clock = asOf) {
  t.mock.timers.enable({apis:["Date"], now:Date.parse(clock)});
  const objects = new Map(), reads = [];
  function store(prefix, value, at) {
    const blob = encode(value);
    const digest = hash(blob);
    const key = prefix + digest + ".json";
    objects.set(key, {key, blob, uploaded:new Date(at)});
    return key;
  }
  function add(date = "2026-12-23", at = "2026-12-24T06:35:00.123456+00:00", edit = () => {}) {
    const data = {
      schemaVersion:1, market:"OSL", source:"Euronext", sourceTerms:doc.sourceTerms,
      classification:row.kind, sourceWindow:"PREVIOUS_TRADING_DAY", sourceSha256:hash(date),
      officialClose:false, publicPublicationAllowed:false, commercialExportAllowed:false,
      privateRetentionReviewed:true, records:pairs.map(({listingId}) => ({
        listingId, date, currency:"NOK", mic:"XOSL", lastTradePrice:"107.25",
        lastTradeAt:date+"T15:00:00+00:00", lastPublicationAt:date+"T15:00:01.000123+00:00",
        observedEligibleTrades:100, classification:row.kind, officialClose:false,
        historicalRetentionApproved:false, publicPublicationAllowed:false,
      })),
    };
    const receipt = {schemaVersion:1, market:"OSL", retrievedAt:at, privateRetentionReviewed:true,
      publicPublication:false, readbackVerified:true};
    edit(data, receipt);
    const objectKey = store(prefix + "OSL/", data, at);
    const receiptKey = store(prefix + "receipts/", {objectKey, objectSha256:hash(encode(data)), ...receipt}, at);
    return {data:objects.get(objectKey), receipt:objects.get(receiptKey)};
  }
  const env = {
    XOSL_PAPER_GRANT:{id:"xosl-private-paper-v1", validFrom:"2026-12-28", validUntil:"2027-02-15",
      privatePaper:true, derivedRetention:true, listings:structuredClone(pairs)},
    XOSL_PAPER_ARCHIVE:{
      async list({prefix, cursor}) {
        reads.push(prefix);
        const rows = [...objects.values()].filter(item => item.key.startsWith(prefix));
        const i = Number(cursor ?? 0);
        return {objects:rows.slice(i,i+10), truncated:i+10<rows.length, cursor:String(i+10)};
      },
      async get(key) {
        reads.push(key);
        const entry = objects.get(key);
        if (!entry) return null;
        return {size:entry.blob.byteLength, arrayBuffer:async () => Uint8Array.from(entry.blob).buffer};
      },
    },
  };
  const run = (url = paperUrl, method = "GET") => paperService.fetch(new Request(url,{method}), env);
  return {add, env, reads, run};
}

async function blocked(response, status = 503) {
  assert.equal(response.status, status);
  assert.equal(await response.text(), "");
  assert.equal(response.headers.get("Cache-Control"), "private, no-store");
}

test("private paper mapping matches the five reviewed directory identities", () => {
  const dir = JSON.parse(readFileSync(new URL("../../data/company-directory-v1.json",import.meta.url)));
  for (const {listingId, isin} of pairs) {
    const matches = dir.companies.filter(item => item.id === listingId);
    assert.equal(matches.length,1);
    assert.equal(matches[0].mic,"XOSL");
    assert.equal(matches[0].isin,isin);
  }
});

test("paper service accepts only its fixed binding request and never uses display storage", async t => {
  const {run, reads, env} = fixture(t);
  await blocked(await run("https://stocks.nordl.dev/v1/xosl/paper"),404);
  await blocked(await run(paperUrl+"?isin=other"),404);
  await blocked(await run(paperUrl,"POST"),404);
  env.REFERENCES = env.XOSL_PAPER_ARCHIVE;
  delete env.XOSL_PAPER_ARCHIVE;
  await blocked(await run());
  assert.deepEqual(reads,[]);
});

test("private paper verifies the exact current grant and pairs before storage access", async t => {
  const {env, run, reads} = fixture(t);
  const grant = env.XOSL_PAPER_GRANT;
  for (const edit of [null, {id:"other"}, {validFrom:"2026-12-29"}, {validUntil:"2026-12-27"},
    {validUntil:"2026-12-32"}, {derivedRetention:false}, {privatePaper:"true"}, {publicPublication:true},
    {listings:pairs.slice(1)}, {listings:[...pairs,pairs[0]]}, {listings:[pairs[1],...pairs.slice(1)]},
    {listings:[{...pairs[0], isin:pairs[1].isin},...pairs.slice(1)]}]) {
    env.XOSL_PAPER_GRANT = edit && {...grant,...edit};
    await blocked(await run());
  }
  assert.deepEqual(reads,[]);
});

test("Oslo previous session spans holidays, earliest duplicate is retained, only five allowed pairs leave", async t => {
  const {add, run, reads} = fixture(t);
  const extra = data => data.records.push({...data.records[0],listingId:"not-in-grant",mic:"MERK"});
  add(undefined,"2026-12-27T23:05:00Z",extra);
  add(undefined,"2026-12-24T06:35:00.123457Z",extra);
  add(undefined,undefined,extra);
  add(undefined,undefined,(_, receipt) => receipt.market = "PAR");
  const response = await run();
  assert.equal(response.status,200);
  assert.equal(response.headers.get("Cache-Control"),"private, no-store");
  const result = await response.json();
  assert.deepEqual(result.listings.map(({listingId,isin}) => ({listingId,isin})),pairs);
  assert.deepEqual(result.listings[0].observations,[{date:"2026-12-23",lastTradePrice:"107.25",
    lastTradeAt:"2026-12-23T15:00:00+00:00",observedAt:"2026-12-24T06:35:00.123456+00:00",
    sourceSha256:hash("2026-12-23"),observedEligibleTrades:100}]);
  assert.equal(result.calendar.id,"cash-dec2026-jan2027-v3");
  assert.equal(result.calendar.sessions.includes("2026-12-24"),false);
  assert.equal(result.calendar.sessions.includes("2027-01-01"),false);
  assert.equal(result.asOf,new Date(asOf).toISOString());
  assert.equal(reads.filter(s => s.startsWith(prefix+"OSL/")).length,1);
  assert.doesNotMatch(JSON.stringify(result),/not-in-grant|receipts|objectKey|lastPublicationAt|MERK/);
});

test("a complete multi-page archive returns only the 30 most recent sessions in ascending order",async t => {
  const {run, add} = fixture(t,"2027-01-29T12:00:00Z");
  let count = 0;
  for (let d = Date.parse("2027-01-28"); count < 33; d -= 86400000) {
    const date = new Date(d).toISOString().slice(0,10);
    if (!(new Date(d).getUTCDay()%6) || ["2026-12-24","2026-12-25","2026-12-31","2027-01-01"].includes(date)) continue;
    add(date,new Date(d+86400000+7*3600000).toISOString());
    count++;
  }
  const result = await (await run()).json();
  assert.equal(result.listings.length,5);
  for (const {observations} of result.listings) {
    assert.equal(observations.length,30);
    assert.deepEqual(observations.map(o => o.date),result.calendar.sessions.slice(-31,-1));
  }
});

test("a partial warm-up is explicit, a missing later observation blocks the batch",async t => {
  const {run, add} = fixture(t);
  add(undefined,undefined,d => d.records.pop());
  const result = await (await run()).json();
  assert.deepEqual(result.listings.map(l => l.observations.length),[1,1,1,1,0]);
  add("2026-12-22","2026-12-23T07:00:00Z");
  await blocked(await run());
});

test("the previous session receipt and gap-free archive are mandatory", async t => {
  const {run,add} = fixture(t);
  await blocked(await run());
  add("2026-12-21","2026-12-22T06:30:00Z");
  await blocked(await run());
  add();
  await blocked(await run());
});

test("two objects for one session are a revision even if individually valid", async t => {
  const {run,add} = fixture(t);
  add();
  add(undefined,"2026-12-25T06:30:00Z",d => d.records[0].lastTradePrice="107.26");
  await blocked(await run());
});

test("an incomplete R2 list or failed read never produces a partial response", async t => {
  const {run,add,env} = fixture(t);
  add();
  const archive = env.XOSL_PAPER_ARCHIVE;
  const list = archive.list;
  archive.list = async opt => ({...await list(opt), truncated:true, cursor:"loop"});
  await blocked(await run());
  archive.list = list;
  archive.get = async () => {throw new Error("confidential");};
  await blocked(await run());
});

test("both receipt and archive content hashes must match", async t => {
  const {run,add} = fixture(t);
  const entries = add();
  for (const item of Object.values(entries)) {
    const original = item.blob;
    item.blob = Buffer.from(original.toString().replace("2026","2025"));
    assert.notDeepEqual(item.blob,original);
    await blocked(await run());
    item.blob = original;
  }
});

test("unreviewed calendar extensions, weekends, or holidays cannot be substituted", async t => {
  const {run,add,env} = fixture(t,"2027-02-02T07:00:00Z");
  add("2027-02-01","2027-02-02T06:35:00Z");
  await blocked(await run());
  const calendar = {id:"test-extension-v1",from:"2027-01-29",through:"2027-02-02",reviewed:true,
    sessions:["2027-01-29","2027-02-01","2027-02-02"]};
  for (const edit of [{reviewed:false},{through:"2027-02-01"},{sessions:calendar.sessions.slice(1)},
    {sessions:["2027-01-29","2027-01-30","2027-02-01"]}]) {
    env.XOSL_PAPER_CALENDAR = {...calendar,...edit};
    await blocked(await run());
  }
  env.XOSL_PAPER_CALENDAR = calendar;
  const result = await (await run()).json();
  assert.deepEqual(result.calendar.sessions,calendar.sessions);
  assert.equal("reviewed" in result.calendar,false);
});

for (const [target, patches] of Object.entries({
  receipt:[{readbackVerified:false},{publicPublication:true},{privateRetentionReviewed:false},
    {objectKey:"arbitrary/path"},{objectSha256:hash("other")},{retrievedAt:"2026-12-29T07:00:00Z"}],
  data:[{source:"wrong"},{sourceTerms:"other"},{sourceWindow:"today"},{sourceSha256:"bad"},
    {officialClose:true},{publicPublicationAllowed:true},{commercialExportAllowed:true},
    {privateRetentionReviewed:false},{market:"DUB"},{classification:"close"}],
  row:[{mic:"MERK"},{currency:"EUR"},{date:"2026-12-22"},{isin:pairs[1].isin},
    {lastTradeAt:"2026-12-23T23:05:01Z"},{lastPublicationAt:"2026-12-23T14:00:00Z"},
    {lastTradePrice:123},{lastTradePrice:"0"},{lastTradePrice:"1e3"},{observedEligibleTrades:0},
    {publicPublicationAllowed:true},{historicalRetentionApproved:true},{officialClose:true},{revision:true}],
})) {
  for (const patch of patches) test("private paper rejects invalid "+target+" "+JSON.stringify(patch),async t => {
    const {add,run} = fixture(t);
    add(undefined,undefined,(data,receipt) => Object.assign({data, receipt, row:data.records[0]}[target],patch));
    await blocked(await run());
  });
}

test("publication a microsecond before trade is rejected",async t => {
  const {add,run} = fixture(t);
  add(undefined,undefined,d => Object.assign(d.records[0],{
    lastTradeAt:"2026-12-23T15:00:00.000001+00:00", lastPublicationAt:"2026-12-23T15:00:00Z"
  }));
  await blocked(await run());
});

test("duplicate identity within an archive is blocked",async t => {
  const {add,run} = fixture(t);
  add(undefined,undefined,d => d.records.push(d.records[0]));
  await blocked(await run());
});


for (const reverse of [false, true]) {
  test("an identical 23 Dec replay cannot take 28 Dec's slot, reverse=" + reverse, async t => {
    const {add, run, reads} = fixture(t, "2026-12-29T14:00:00Z");
    const original = () => add("2026-12-23", "2026-12-24T06:00:00Z");
    const stale = () => add("2026-12-23", "2026-12-29T06:00:00Z");
    const fresh = () => add("2026-12-28", "2026-12-29T10:00:00Z");
    for (const put of reverse ? [fresh, stale, original] : [original, stale, fresh]) put();
    const response = await run();
    assert.equal(response.status, 200);
    const {listings} = await response.json();
    assert.equal(listings.length, 5);
    for (const item of listings) {
      assert.deepEqual(item.observations.map(o => o.date), ["2026-12-23", "2026-12-28"]);
      assert.deepEqual(item.observations.map(o => o.observedAt),
        ["2026-12-24T06:00:00Z", "2026-12-29T10:00:00Z"]);
    }
    assert.equal(reads.filter(k => k.startsWith(prefix + "OSL/")).length, 2);
  });
}

test("an old object with a later receipt cannot fill a missing session", async t => {
  const {add, run} = fixture(t, "2026-12-29T14:00:00Z");
  add("2026-12-23", "2026-12-29T06:00:00Z");
  await blocked(await run());
  add("2026-12-23", "2026-12-24T06:00:00Z");
  await blocked(await run());
});

test("a revised replay still blocks even with a valid current receipt", async t => {
  const {add, run} = fixture(t, "2026-12-29T14:00:00Z");
  add();
  add("2026-12-23", "2026-12-29T06:00:00Z", d => d.records[0].lastTradePrice = "107.26");
  add("2026-12-28", "2026-12-29T10:00:00Z");
  await blocked(await run());
});

test("a repeated receipt must pass integrity checks before coalescing", async t => {
  const {add, run} = fixture(t, "2026-12-29T14:00:00Z");
  add();
  add("2026-12-23", "2026-12-29T06:00:00Z", (_, r) => r.readbackVerified = false);
  add("2026-12-28", "2026-12-29T10:00:00Z");
  await blocked(await run());
});
