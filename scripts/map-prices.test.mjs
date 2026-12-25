// Every price must reach its company on the Intelligence map. The same test runs on Stockwatch and nordl.dev.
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

async function run(files) {
  const window = {};
  let ready;
  const done = new Promise(r => { ready = r; });
  const document = { currentScript: { dataset: { scripts: "", data: "/" } }, querySelector: () => null, dispatchEvent: () => ready() };
  const fetch = async u => { const f = files[u.slice(1)]; return { ok: !!f, status: f ? 200 : 404, json: async () => structuredClone(f) }; };
  const box = vm.createContext({ window, document, fetch, Event: class {}, console });
  vm.runInContext(LIVE, box);
  await done;
  vm.runInContext(MAP + "\n;globalThis.out={prices:DATA.prices,ids:DATA.records.map(r=>r.id),move:NORDL_MOVE};", box);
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

test("published data: every price reaches a company", { skip: process.env.MAP_DATA ? false : "MAP_DATA not set" }, async () => {
  const from = process.env.MAP_DATA.replace(/\/$/, ""), files = {};
  await Promise.all(FILES.map(async f => {
    if (from.startsWith("https://")) {
      const r = await fetch(from + "/" + f);
      assert.ok(r.ok, f + " " + r.status);
      files[f] = await r.json();
    } else files[f] = JSON.parse(fs.readFileSync(path.join(from, f), "utf8"));
  }));
  const r = await run(files);
  console.log("prices on the map: " + Object.keys(r.prices).length);
  assert.deepEqual(r.lost, [], "prices that reach no company on the map: " + r.lost.join(", "));
});
