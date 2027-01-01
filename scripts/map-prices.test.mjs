// Every price must reach its company on the Intelligence map, and that company must be the right one. The same test runs on Stockwatch and nordl.dev.
//   node --test scripts/map-prices.test.mjs
// MAP_DATA=<folder or https address with signals.json, onboarding-registry.json and the close files>
//   checks those published files instead of the small examples below.
import test from "node:test";
import assert from "node:assert/strict";
import fs from "node:fs";
import path from "node:path";
import vm from "node:vm";
import { fileURLToPath } from "node:url";

const map = path.join(path.dirname(fileURLToPath(import.meta.url)), "..", "intelligence-map");
const LIVE = fs.readFileSync(path.join(map, "live.js"), "utf8");
// map.js up to the page itself: the snapshot, the company and price hooks and their labels.
const MAP = fs.readFileSync(path.join(map, "map.js"), "utf8").split("\nconst $=id=>")[0];
const FILES = ["signals.json", "onboarding-registry.json", "cboe-eod-closes-v1.json", "marketstack-closes-v1.json"];
const NAMES = ["company-relationships.json", "company-directory-v1.json", "instrument-directory.json"];   // names by ISIN, and by FIGI or exchange and ticker

// Real names that share no word: map record -> the other name. Add one only after checking that it is the same company.
const SAME_COMPANY = { "ref:XETR:BMW": ["BAYERISCHE MOTOREN WERKE AG"], "ref:XSTO:HM B": ["HENNES & MAURITZ AB-B SHS"],
  "ref:XSTO:SEB A": ["SKANDINAVISKA ENSKILDA BAN-A"], "ref:XSTO:SEB C": ["SKANDINAVISKA ENSKILDA BAN-C"] };
const GENERIC = new Set("a ab ag as asa b bv c co company corp corporation d group holding holdings inc limited ltd nv of oy oyj p plc publ s sa se sh shs spa the and aktiebolag".split(" "));
const words = s => new Set(String(s).toLowerCase().replace(/ø/g, "o").replace(/æ/g, "ae").replace(/ł/g, "l").normalize("NFKD").replace(/[\u0300-\u036f]/g, "")
  .replace(/[./]/g, "").split(/[^a-z0-9]+/).filter(w => w && !GENERIC.has(w)));
const same = (id, a, b) => { const w = words(b); return (SAME_COMPANY[id] || []).includes(b) || [...words(a)].some(x => w.has(x)); };

// Prices whose company has another name in the source than on the map, as "ticker: source name / map name".
function wrongNames(r, files) {
  const wrong = new Set(), has = x => Object.hasOwn(r.names, x), byIsin = {}, byListing = {}, count = { scan: 0, isin: 0, figi: 0 };
  const check = (kind, row, ticker, name) => {
    const id = r.find(ticker, String(row.mic || ""), String(row.currency || ""), has);
    if (!id || !name) return;
    count[kind]++;
    if (!same(id, r.names[id], name)) wrong.add(`${ticker}: ${name} / ${r.names[id]}`);
  };
  const scan = files["signals.json"].companies;
  for (const c of scan) if (typeof c.close === "number") check("scan", c, c.ticker, c.name);
  for (const c of [...(files["company-directory-v1.json"]?.companies || []), ...scan]) if (c.isin) (byIsin[c.isin] ??= new Set()).add(c.name);
  for (const x of files["instrument-directory.json"]?.records || []) { byListing[x.figi] = x.name; byListing[x.mic + ":" + x.ticker.replace(/[ /]/g, "")] = x.name; }
  for (const f of ["cboe-eod-closes-v1.json", "marketstack-closes-v1.json"]) {
    for (const row of [...(files[f]?.rows || []), ...(files[f]?.retained || [])]) {
      for (const name of byIsin[row.inventoryIsin || row.isin] || []) check("isin", row, row.listingId, name);
      const [kind, mic, code = ""] = row.listingId.split(":");
      check("figi", row, row.listingId, kind === "registry" ? byListing[code] : kind === "ref" ? byListing[mic + ":" + code.replace(/[ /]/g, "")] : null);
    }
  }
  return { wrong: [...wrong].sort(), count };
}

async function run(files) {
  const window = {};
  let ready;
  const done = new Promise(r => { ready = r; });
  const document = { currentScript: { dataset: { scripts: "", data: "/" } }, querySelector: () => null, dispatchEvent: () => ready() };
  const fetch = async u => { const f = files[u.slice(1)]; return { ok: !!f, status: f ? 200 : 404, json: async () => structuredClone(f) }; };
  const box = vm.createContext({ window, document, fetch, Event: class {}, console });
  vm.runInContext(LIVE, box);
  await done;
  vm.runInContext(MAP + "\n;globalThis.out={prices:DATA.prices,ids:DATA.records.map(r=>r.id),names:Object.fromEntries(DATA.records.map(r=>[r.id,r.name])),move:NORDL_MOVE,dir:DATA.directory,entities:DATA.entities,edges:DATA.edges,compiled:DATA.compiled};", box);
  return { ...box.out, lost: [...(window.NORDL_UNPLACED || ["the live prices were not used"])], find: window.NORDL_PRICE_RECORD };
}

const SESSION = "2026-12-24";
const row = (ticker, currency, mic, more = {}) => ({ ticker, currency, mic, close: 10, changePct: 1, date: SESSION, priceStatus: "reported", sessionComplete: true, ...more });
const added = (id, mic) => ({ id, mic, name: id, kind: "listed", status: "enabled", sector: "Construction" });
const { ids } = await run({});
const filler = ids.filter(i => /^[A-Z0-9-]+\.OL$/.test(i) && i !== "CADLR.OL").slice(0, 25).map(i => row(i, "NOK", undefined));
const example = (companies, extra = {}) => ({
  "signals.json": { generated: "2026-12-25T02:50:04+00:00", marketComparisonDate: SESSION, companies: [...filler, ...companies] },
  "onboarding-registry.json": { schema: 1, generation: 1, added: [added("listing:XNYS:NET", "XNYS"), added("listing:XHKG:2727", "XHKG")] },
  ...extra
});

test("a ticker reaches its listing when exchange, ticker ending and currency agree", async () => {
  const r = await run(example([row("NVDA", "USD", "XNAS"), row("HOT.DE", "EUR", "XETR"), row("BBY.L", "GBp", "XLON"), row("ESGR-B.ST", "SEK", "FNSE"),
    row("005930.KS", "KRW", "XKRX"), row("NET", "USD", "XNYS"), row("2727.HK", "HKD", "XHKG"), row("CDLR.OL", "NOK", undefined), row("RMDX.XNGM", "SEK", "XNGM")]));
  assert.deepEqual(r.lost, []);
  for (const id of ["listing:XNAS:NVDA", "listing:XETR:HOT", "listing:XLON:BBY", "listing:FNSE:ESGR-B", "listing:XKRX:005930", "listing:XNYS:NET", "listing:XHKG:2727", "CADLR.OL", "listing:XNGM:RMDX"])
    assert.equal(r.prices[id]?.close, 10, id);
});

test("the same ticker elsewhere is never taken for the same company", async () => {
  const wrong = [row("NVDA", "USD", "XNYS"), row("HOT.DE", "USD", "XETR"), row("NVDA.L", "GBp", "XNAS"), row("CEZ.PR", "EUR", "XPRA"),
    row("BHEL", "INR", "XNSE"), row("PTP.PA", "EUR", "XETR"), row("TEMX", "USD", undefined), row("CDLR.OL", "USD", undefined)];
  const r = await run(example(wrong));
  assert.deepEqual(r.lost.sort(), wrong.map(w => w.ticker).sort());
  assert.equal(r.find("NVDA", "", "USD", () => false), null);
  assert.equal(r.find("NVDA", undefined, "USD", x => x !== "NVDA"), null, "no exchange, no match");
  assert.equal(r.find("constructor", "constructor", "USD", x => x !== "constructor"), null);
});

test("an older close never looks like today's", async () => {
  const r = await run(example([row("NVDA", "USD", "XNAS", { date: "2026-12-23" }), row("TSM", "USD", "XNYS"),
    row("HOT.DE", "EUR", "XETR", { date: "2026-12-10" }), row("BBY.L", "GBp", "XLON", { date: "2026-12-22", priceStatus: "retained" })],
    { "cboe-eod-closes-v1.json": { rows: [{ listingId: "EN.PA", mic: "XPAR", currency: "EUR", close: 48, changePct: 2, date: "2026-12-01" },
      { listingId: "MT.AS", mic: "XAMS", currency: "EUR", close: 57, changePct: 1.5, date: "2026-12-23" }] } }));
  assert.deepEqual(r.lost, ["TSM"]);
  const say = id => r.move.txt(r.prices[id]) + " · " + r.move.when(r.prices[id]);
  assert.equal(say("listing:XNAS:NVDA"), "+1.00% · 2026-12-23 close");
  assert.equal(say("listing:XAMS:MT"), "+1.50% · 2026-12-23 Cboe close");
  assert.equal(say("listing:XETR:HOT"), "Last saved price · 2026-12-10 close");
  assert.equal(say("listing:XLON:BBY"), "Last saved price · 2026-12-22 close");
  assert.equal(say("listing:XPAR:EN"), "Last saved price · 2026-12-01 Cboe close");
});

test("a price under another company's name is found, by name and by ISIN", async () => {
  const cboe = (listingId, inventoryIsin) => ({ listingId, mic: "XOSL", currency: "NOK", close: 9, changePct: 1, date: SESSION, inventoryIsin });
  const files = example([row("EIOF.OL", "NOK", undefined, { name: "Eiendomsspar" }), row("NVDA", "USD", "XNAS", { name: "NVIDIA" })],
    { "cboe-eod-closes-v1.json": { rows: [cboe("ref:XOSL:DNB", "NO1"), cboe("ref:XOSL:EQNR", "NO2"), cboe("ref:XOSL:TEL")] },
      "company-directory-v1.json": { companies: [{ name: "Mowi ASA", isin: "NO1" }, { name: "EQUINOR ASA", isin: "NO2" }] },
      "instrument-directory.json": { records: [{ figi: "F1", mic: "XOSL", ticker: "TEL", name: "TELIA CO AB" }] } });
  assert.deepEqual(wrongNames(await run(files), files).wrong,
    ["EIOF.OL: Eiendomsspar / Eidesvik Offshore ASA", "ref:XOSL:DNB: Mowi ASA / DNB Bank", "ref:XOSL:TEL: TELIA CO AB / Telenor"]);
});

test("published data: every price reaches a company", { skip: process.env.MAP_DATA ? false : "MAP_DATA not set" }, async () => {
  const from = process.env.MAP_DATA.replace(/\/$/, ""), files = {};
  await Promise.all([...FILES, ...NAMES].map(async f => {
    if (from.startsWith("https://")) {
      const r = await fetch(from + "/" + f);
      assert.ok(r.ok, f + " " + r.status);
      files[f] = await r.json();
    } else files[f] = JSON.parse(fs.readFileSync(path.join(from, f), "utf8"));
  }));
  const r = await run(files);
  const directory = files["company-directory-v1.json"];
  const graph = files["company-relationships.json"];
  assert.equal(r.dir?.total,directory.companies.length);
  assert.equal(r.dir.unlisted,directory.coverage.unlisted);
  assert.equal(r.ids.length,directory.companies.reduce((n,c)=>n+(c.listingIds.length||1),0));
  assert.equal(new Set(r.ids).size,r.ids.length);
  assert.equal(r.compiled,graph.compiledOn);
  assert.equal(r.edges.length,graph.relationships.length);
  assert.equal(r.dir.ids.get("AHR.XTSX"), "listing:XTSX:AHR");
  assert.equal(r.dir.ids.get("CADLR.OL"),"CDLR.OL");
  assert.ok(r.ids.includes("unlisted:1x"));
  assert.equal(r.entities.cadeler.listing,"CDLR.OL");
  assert.equal(r.entities.equinor.listing,"ref:XOSL:EQNR");
  console.log("directory",r.dir.total,r.ids.length,"records",r.edges.length,"disclosures");
  console.log("prices on the map: " + Object.keys(r.prices).length);
  assert.deepEqual(r.lost, [], "prices that reach no company on the map: " + r.lost.join(", "));
  const { wrong, count } = wrongNames(r, files);
  console.log("names compared: " + JSON.stringify(count));
  assert.ok(count.scan > 100, "too few names compared");
  assert.deepEqual(wrong, [], "prices under another company's name (source / map): " + wrong.join("; "));
  // corrections the Stockwatch registry has published for companies already on the map
  const fixed = (files["onboarding-registry.json"].listingRevision?.rows || []).filter(x => r.names[x.id] && !same(x.id, r.names[x.id], x.name));
  assert.deepEqual(fixed.map(x => `${x.id}: ${x.name} / ${r.names[x.id]}`), [], "names corrected in the registry but not on the map");
});

function sampleDirectory(){
  const payloadHash = "a".repeat(64);
  return example([],{
    "onboarding-registry.json":{schema:1,generation:7,signed:true,payloadHash,added:[added("listing:XNYS:NET","XNYS")]},
    "company-directory-v1.json":{schema:1,generation:7,payloadHash,coverage:{generation:7,total:2,listed:1,unlisted:1},
      companies:[{id:"NET",kind:"listed",name:"New issuer",listingIds:["NET","NET-B"],members:["listing:XNYS:NET"]},
        {id:"unlisted:example",name:"Private issuer",kind:"unlisted",members:[],listingIds:[]}]}
  });
}
function finnishDirectory(member = "entity:FI:1704468-3") {
  const files = sampleDirectory();
  files["onboarding-registry.json"].added.push({
    id:member, name:"Deltamarin Ltd", kind:"unlisted", status:"enabled"
  });
  files["company-directory-v1.json"].companies[1] = {
    id:"unlisted:deltamarin", name:"Deltamarin Ltd", kind:"unlisted", members:[member], listingIds:[]
  };
  return files;
}

test("Finnish business IDs preserve the signed key including the check-digit hyphen", async () => {
  for (const member of ["entity:FI:1704468-3","entity:FI:0112038-9","entity:FI:1000002-0"]) {
    const r = await run(finnishDirectory(member));
    assert.equal(r.dir.total, 2);
    assert.equal(r.dir.unlisted, 1);
    assert.equal(r.dir.ids.get("unlisted:deltamarin"), member);
    assert.equal(r.dir.ids.get(member), member);
    assert.equal(r.ids.filter(id => id === member).length, 1);
    assert.equal(r.dir.ids.get("NET-B"), "NET-B");
  }
});

test("malformed Finnish IDs and hyphens in other entity namespaces fail closed", async () => {
  for (const member of ["entity:FI:1704468-4","entity:FI:0000006-0","entity:FI:0000000-0",
    "entity:FI:17044683","entity:FI:170446-3","entity:FI:1704468--3","entity:FI:1704468-3 ",
    "entity:FI:1704468-A","entity:FI:1704468-30","entity:SE:1704468-3"]) {
    assert.equal((await run(finnishDirectory(member))).dir, undefined, member);
  }
});

test("Finnish IDs cannot bypass signed directory membership", async () => {
  for (const change of [(d,r) => r.signed=false, (d,r) => r.generation++,
    (d,r) => r.added[1].status="paused", d => d.companies[1].members=["entity:FI:0112038-9"],
    d => d.companies[0].members.push("entity:FI:1704468-3")]) {
    const files = finnishDirectory();
    change(files["company-directory-v1.json"], files["onboarding-registry.json"]);
    assert.equal((await run(files)).dir, undefined);
  }
});

test("a new admission, two share classes and a private issuer retain distinct counts",async()=>{
  const r=await run(sampleDirectory());
  assert.equal(r.dir.total,2);
  assert.equal(r.dir.unlisted,1);
  assert.equal(r.ids.length,3);
  assert.equal(r.dir.ids.get("NET"),"NET");
  assert.equal(r.dir.ids.get("NET-B"),"NET-B");
  assert.equal(r.dir.ids.has("listing:XNYS:NET"),false);
  assert.ok(r.ids.includes("unlisted:example"));
});
test("reject stale, mismatched, duplicate and disabled membership before using a directory",async()=>{
  for(const change of [d=>d.generation--,d=>d.payloadHash="b".repeat(64),d=>d.companies[0].listingIds.push("NET"),
    (d,r)=>r.added[0].status="paused",d=>d.coverage.total++,d=>d.companies[1].members.push("entity:GB:0")]){
    const files=sampleDirectory();
    change(files["company-directory-v1.json"],files["onboarding-registry.json"]);
    const r=await run(files);
    assert.equal(r.dir,undefined);
    assert.ok(!r.ids.includes("unlisted:example"));
  }
});
test("connect only unique exact venue and listing references to the reviewed graph", async () => {
  const snapshot = await run(example([]));
  const read = async (changes, listings = ["grid:XNYS:VRT"]) => {
    const files = sampleDirectory(), d = files["company-directory-v1.json"];
    for (const id of listings) {
      d.companies.push({id, name:"Vertiv", kind:"listed", listingIds:[id], members:[]});
      d.coverage.total++;
      d.coverage.listed++;
    }
    const entities = Object.values(snapshot.entities).map(({id, name}) =>
      id === "vertiv" ? {id, name, ...changes} : {id, name});
    files["company-relationships.json"] = {schemaVersion:1, compiledOn:"2026-12-16", entities,
      relationships:[{id:"one",from:"vertiv",to:"nvidia",type:"partnership",subject:"Collaboration",
        status:"announced_collaboration",evidenceStatus:"issuer_disclosed",actualCashFlow:false,
        sourceLocator:"Test",sourceUrl:"https://example.org/disclosure",
        disclosedOn:"2025-10-13",reviewedOn:"2026-12-16"}]};
    return run(files);
  };
  const listingId = "XNYS:VRT";
  for (const prefix of ["grid:", "ref:"]) {
    const r = await read({listingId}, [prefix+listingId]);
    assert.equal(r.entities.vertiv.listing, prefix+listingId);
    assert.equal(r.entities.micron.listing, null);
    assert.equal(r.edges.length, 1);
  }
  for (const other of [undefined, "VRT", "XNAS:VRT", "XNYS:VRTB"]) {
    assert.equal((await read({listingId:other})).entities.vertiv.listing, null);
  }
  assert.equal((await read({listingId, profileId:"NET"})).compiled, undefined);
  assert.equal((await read({listingId}, ["grid:"+listingId, "ref:"+listingId])).compiled, undefined);
  assert.equal((await read({listingId}, [listingId, "grid:"+listingId])).compiled, undefined);
});

test("private, unreviewed and invalid evidence never enters the public dataset",async()=>{
  const graph=await run(example([]));
  const entities=Object.values(graph.entities);
  const edge={id:"test",from:"nvidia",to:"tsmc",type:"partnership",subject:"Reviewed",status:"historical",
    evidenceStatus:"issuer_disclosed",actualCashFlow:false,sourceLocator:"Test",sourceUrl:"https://example.org/disclosure",
    disclosedOn:"2026-10-10",reviewedOn:"2026-12-01"};
  const read=changes=>run(example([],{"company-relationships.json":{schemaVersion:1,compiledOn:"2026-12-01",entities,relationships:[{...edge,...changes}]}}));
  const good=await read({});
  assert.equal(good.compiled,'2026-12-01');
  assert.equal(good.edges[0].id,0);
  assert.equal(good.edges[0].disclosureId,'test');
  assert.equal(good.edges[0].reviewedOn,edge.reviewedOn);
  const ordered=relationships=>run(example([],{'company-relationships.json':{
    schemaVersion:1,compiledOn:'2026-12-01',entities,relationships}}));
  const second={...edge,id:'second',subject:'Another disclosure'};
  const reversed=await ordered([second,edge]);
  assert.equal(reversed.edges[1].id,1);
  assert.equal(reversed.edges[1].disclosureId,good.edges[0].disclosureId);
  assert.equal((await ordered([edge,edge])).compiled,undefined);
  assert.ok(graph.edges.every(e=>!e.disclosureId));
  for(const bad of [{to:"absent"},{type:"unknown"},{status:"unknown"},{status:"rejected"},{id:"bad id"},{candidate:true},{reviewRequired:true},{private:true},{pending:true},{sourceUrl:"javascript:void(0)"},{reviewedOn:"2026-02-31"},{evidenceStatus:"lead"}])
    assert.equal((await read(bad)).compiled,undefined);
});

test("compare only independently dated issuer capital with exact unambiguous evidence", async()=>{
  const graph=await run(example([])), entities=Object.values(graph.entities);
  const edge={id:"a",from:"nvidia",to:"tsmc",type:"equity_investment",status:"historical_holding",
    subject:"9.9% of share capital on 2026-09-30",ownershipPercent:9.9,eventOn:"2026-09-30",
    evidenceStatus:"issuer_disclosed",actualCashFlow:false,sourceLocator:"Capital column",
    sourceUrl:"https://example.org/disclosure",disclosedOn:"2026-10-16",reviewedOn:"2026-12-01"};
  const read=async(...relationships)=>(await run(example([],{"company-relationships.json":{
    schemaVersion:1,compiledOn:"2026-12-01",entities,relationships}}))).edges;
  assert.equal((await read(edge))[0].capitalPct,9.9);
  const second={...edge,id:"second",eventOn:"2026-09-29",ownershipPercent:100,
    subject:"100% of share capital on 2026-09-29",ownershipBasis:"share_capital"};
  assert.deepEqual(Array.from(await read(second,edge),e=>e.capitalPct),[100,9.9]);
  for(const change of [{eventOn:null},{ownershipPercent:"9.9"},{ownershipPercent:null},{ownershipBasis:"votes"},
      {shareClass:"A"},{stakeBasis:"voting_rights"},{asOf:"2026-09-29"},
      {subject:"9.9% of votes on 2026-09-30"},{eventOn:"2026-09-29"},{ownershipPercent:19.9},
      {ownershipPercent:101,subject:"101% of share capital on 2026-09-30"},
      {ownershipPercent:-1,subject:"-1% of share capital on 2026-09-30"},
      {ownershipPercent:0,subject:"0% of share capital on 2026-09-30"}]){
    const [held]=await read({...edge,...change});
    assert.equal(held.capitalPct,null);
    assert.doesNotMatch(held.subject,/%/);
  }
  for(const change of [{},{ownershipBasis:"votes"},{ownershipPercent:2.6,subject:"2.6% of share capital on 2026-09-30"}]){
    const rows=await read(edge,{...edge,...change,id:"duplicate",sourceUrl:"https://example.org/second"});
    assert.equal(rows.length,2);
    assert.ok(rows.every(e=>e.capitalPct===null && !e.subject.includes("%")));
  }
});

test("shared issuers require two unique historical holders with comparable capital evidence", async()=>{
  const graph=await run(example([])), entities=Object.values(graph.entities);
  const a={id:"a",from:"nvidia",to:"tsmc",type:"equity_investment",status:"historical_holding",
    subject:"9.9% of share capital on 2026-09-30",ownershipPercent:9.9,eventOn:"2026-09-30",
    evidenceStatus:"issuer_disclosed",actualCashFlow:false,sourceLocator:"Capital column",
    sourceUrl:"https://example.org/one",disclosedOn:"2026-10-16",reviewedOn:"2026-12-01"};
  const b={...a,id:"b",from:"coreweave",sourceUrl:"https://example.org/two",
    subject:"2.6% of share capital on 2026-09-30",ownershipPercent:2.6};
  const older={...b,id:"older",eventOn:"2026-06-30",subject:"2.6% of share capital on 2026-06-30"};
  const read=async(relationships,companies=entities)=>(await run(example([],{"company-relationships.json":{
    schemaVersion:1,compiledOn:"2026-12-01",entities:companies,relationships}}))).edges;
  for(const partner of [b,older]){
    const rows=await read([partner,a]);
    assert.equal(rows.length,2);
    for(const row of rows)assert.deepEqual(Array.from(row.sharedCapitalIds),[0,1]);
  }
  for(const others of [[{...b,eventOn:null}],[{...b,ownershipBasis:"votes"}],[{...b,shareClass:"A"}],
      [{...b,from:a.from}],[{...b,to:"openai"}],[{...b,status:"reported_investment"}],
      [b,{...b,id:"other",ownershipPercent:12}],[b,older],[b,{...b,id:"undated",eventOn:null}]]){
    const rows=await read([a,...others]);
    assert.equal(rows.length,others.length+1);
    assert.ok(rows.every(e=>!e.sharedCapitalIds));
  }
  const duplicateName=entities.map(r=>r.id===b.from?{...r,name:graph.entities[a.from].name.toUpperCase()}:r);
  const held=await read([a,b],duplicateName);
  assert.equal(held.length,2);
  assert.ok(held.every(e=>!e.sharedCapitalIds));
});

// The hub also runs these price tests without the Stockwatch investor model.
const model=new URL("../sw2/investor-model.mjs",import.meta.url);
if (fs.existsSync(model)) {
  const {reviewInvestorMapFixture:preview,validatePublicSnapshot}=await import(model.href);
  const selected={id:"fixture:map-1",company:"fixture:issuer-1",listing:"listing:XOSL:FIXTUREA",
    shareClass:"A",mic:"XOSL",isin:"XX0000000010",kind:"listed"};
  function sample(role="direct_registered") {
    const facts={investorId:"fixture:group-1",holderId:"fixture:holder-1",role,
      companyId:selected.company,listingId:selected.listing,mapId:selected.id,shareClass:selected.shareClass,
      isin:selected.isin,mic:selected.mic,asOf:"2026-03-31",filedOn:"2026-04-03",source:"fixture:document-7",page:3};
    const range={validFrom:"2026-01-01",validUntil:"2026-07-01"};
    return {day:"2026-04-10",claims:[{...facts,status:"original"}],
      reviews:[{...facts,...range,status:"reviewed",verifiedOn:"2026-04-08"}],
      grants:[{...range,source:facts.source,status:"active",previewAllowed:true}]};
  }
  test("isolated map rehearsal keeps registered holders and reporting managers distinct",async()=>{
    for(const role of ["direct_registered","reporting_manager"]){
      const packet=sample(role);
      assert.deepEqual(preview(selected,packet),{role,holder:"holder-1",shareClass:"A",asOf:"2026-03-31",
        filedOn:"2026-04-03",source:"document-7",page:3,publicationAllowed:false});
      const directory=JSON.parse(fs.readFileSync(new URL("../data/investors-public-v1.json",import.meta.url)));
      assert.equal((await validatePublicSnapshot(directory)).observations.length,0);
      await assert.rejects(validatePublicSnapshot({...directory,observations:packet.claims}));
    }
  });
  test("activity binds the source, holder, class and day without converting balances into trades",()=>{
    function activity(kind,role="direct_registered") {
      const packet=sample(role),{source,page,holderId,listingId,asOf}=packet.claims[0];
      packet.activity={source,page,holderId,listingId,kind,shares:800,on:asOf};
      packet.activityReview={...packet.activity,status:"reviewed"};
      return packet;
    }
    for(const kind of ["buy","sell","position"]){
      const p=activity(kind);
      assert.equal(preview(selected,p).activity.kind,kind);
      assert.equal(preview(selected,p).publicationAllowed,false);
      p.grants[0].status="revoked";
      assert.equal(preview(selected,p),null);
    }
    for(const patch of [{shares:-1},{holderId:"fixture:holder-2"},{source:"fixture:document-1"},
                       {on:"2026-04-01"},{listingId:"listing:XOSL:FIXTUREB"},{kind:"change"}]){
      const p=activity("buy");
      Object.assign(p.activity,patch);
      Object.assign(p.activityReview,patch);
      assert.equal(preview(selected,p),null);
    }
    assert.equal(preview(selected,activity("sell","reporting_manager")),null);
    const p=activity("position");
    p.activityReview.kind="buy";
    assert.equal(preview(selected,p),null);
  });
  test("map preview rejects sibling classes, reassignment and mismatched reviewed facts",()=>{
    for(const key of Object.keys(selected)) assert.equal(preview({...selected,[key]:"other"},sample()),null);
    for(const key of Object.keys(sample().claims[0])){
      const packet=sample();
      packet.claims[0][key]="other";
      assert.equal(preview(selected,packet),null,key);
    }
    for(const change of [{holderId:"INV001"},{investorId:"INV030"},{holderId:"fixture:holder-unknown"},
        {role:"owner"},{source:"https://example.org/report"},{page:0},{filedOn:"2026-02-29"},
        {filedOn:"2026-03-30"},{filedOn:"2026-04-09"},{asOf:"2025-12-31"}]){
      const packet=sample();
      Object.assign(packet.claims[0],change);
      Object.assign(packet.reviews[0],change);
      assert.equal(preview(selected,packet),null);
    }
  });
  test("missing, conflicting, superseded, revoked and expired evidence always hides the panel",()=>{
    for(const field of ["claims","reviews","grants"]){
      for(const changes of [[],[...sample()[field],{...sample()[field][0],status:"withdrawn"}],
          ...["withdrawn","superseded","revoked"].map(status=>[{...sample()[field][0],status}])]){
        assert.equal(preview(selected,{...sample(),[field]:changes}),null);
      }
    }
    for(const field of ["reviews","grants"]){
      for(const patch of [{validFrom:"2026-04-04"},{validUntil:"2026-04-10"},
                           {verifiedOn:"2026-04-11"},{source:"fixture:document-9"},{previewAllowed:1}]){
        const packet=sample();
        Object.assign(packet[field][0],patch);
        assert.equal(preview(selected,packet),null);
      }
    }
  });
}
