/* Stockwatch Intelligence map acceptance (Chromium, desktop 1440 + phone 390).
   node scripts/intelligence-map-browser.cjs http://127.0.0.1:8768 [shotdir]
   - Today: globe view by default, live closes loaded, every existing Today section still present and below
     the map, the Market moves view still draws its dots, no page errors, no horizontal overflow.
   - /intelligence-map/: live note, newest admitted company found by search.
   - Menu: "Intelligence map" on the Today page and on another page.
   These get the published signals.json as it looks during trading: every dated close marked "reported".
   - Night (1200 + 390): every close "retained", as at night, on weekends and on holidays. The map still uses them, and
     a price from another day, from the scan or from Cboe, is shown with its date and without a change. */
const {chromium} = require("playwright"), assert = require("node:assert/strict"), fs = require("fs"), path = require("path");
const BASE = (process.argv[2] || "http://127.0.0.1:8768").replace(/\/$/, ""), SHOTS = process.argv[3] || "";
const SECTIONS = ["today", "news", "heatmap", "filings", "economy", "data"];
async function checkEarlySearch(page, url, clear) {
  // The input is usable while live.js is still loading the company data and renderer.
  const script = "**/intelligence-map/map.js*";
  let release;
  const gate = new Promise(resolve => { release = resolve; });
  await page.route(script, async route => { await gate; await route.continue(); }, {times: 1});
  const request = page.waitForRequest(script);
  const loading = page.goto(url, {waitUntil: "load"});
  const frame = (await request).frame();
  const input = frame.locator("#search");
  const results = frame.locator("#results");
  try {
    await input.fill("SK hynix");
    if (clear) await input.fill("");
    else await input.evaluate(el => el.setSelectionRange(1, 4));
  } finally {
    release();
  }
  await loading;
  await frame.waitForFunction(() => window.NORDL_MAP_READY === true);
  const query = clear ? "" : "SK hynix";
  assert.equal(await input.inputValue(), query);
  assert.ok(await input.evaluate(el => el === document.activeElement));
  assert.equal(new URL(frame.url()).searchParams.has("company"), false);
  if (clear) {
    assert.ok(await results.isHidden());
    assert.equal(await results.locator("[data-select]").count(), 0);
    return;
  }
  assert.deepEqual(await input.evaluate(el => [el.selectionStart, el.selectionEnd]), [1, 4]);
  assert.ok(await results.isVisible(), "Search entered before map startup was lost");
  const match = results.locator("[data-select]");
  assert.equal(await match.count(), 1);
  assert.match(await match.innerText(), /SK hynix/);
  const id = await match.getAttribute("data-select");
  await input.press("Escape");
  assert.ok(await results.isHidden());
  assert.equal(await input.inputValue(), query);
  assert.equal(await match.count(), 1);
  const initial = await frame.evaluate(() => state.selected);
  assert.notEqual(initial, id);
  await input.press("Enter");
  assert.equal(await frame.evaluate(() => state.selected), initial, "Enter opened a hidden result");
  await input.fill("hynix");
  assert.ok(await results.isVisible());
  await input.press("Enter");
  assert.equal(await frame.evaluate(() => state.selected), id);
  assert.ok(await results.isHidden());
}

async function mapPage(browser,options) {
  const page=await browser.newPage({...options,serviceWorkers:'block'});
  if(process.env.MAP_OFFLINE==='1') {
    await page.route(url=>/^https?:$/.test(url.protocol)&&url.origin!==new URL(BASE).origin,
      r=>r.fulfill({status:200,json:{},headers:{'access-control-allow-origin':'*'}}));
  }
  return page;
}
(async () => {
  const browser = await chromium.launch(process.env.PLAYWRIGHT_CHROMIUM ? {executablePath: process.env.PLAYWRIGHT_CHROMIUM} : {});
  const out = [];
  try {
    if(process.env.MAP_OFFLINE==='1' && process.env.INVEST7_ONLY==='1'){
      for(const width of [1440,390])await checkInvestorAppend(browser,width);
      return;
    }
    if(process.env.MAP_OFFLINE==='1' && process.env.MAP20_ONLY==='1'){
      for(const width of [1440,390]){
        const page=await mapPage(browser,{viewport:{width,height:900}}),errors=[];
        page.on('pageerror',err=>errors.push(err.message));
        await checkHistoricalCapital(page);
        await checkDisclosureRoles(page,BASE);
        await checkRoles(page);
        await checkNetwork(page);
        await checkInvestorContext(page);
        await checkEarlyInvestor(page);
        assert.deepEqual(errors,[]);
        await page.close();
      }
      return;
    }
    const reg = await (await fetch(BASE + "/data/onboarding-registry.json")).json();
    const newest = reg.added.filter(c => c.status === "enabled").sort((a, b) => b.admittedGeneration - a.admittedGeneration)[0];
    const signals = await (await fetch(BASE + "/data/signals.json")).json();
    const closes = signals.companies.filter(c => c.priceStatus === "reported" || c.priceStatus === "retained");
    closes.forEach(c => { c.priceStatus = "reported"; });
    assert.ok(closes.length >= 20, "too few dated closes in the published file: " + closes.length);
    const trading = p => p.route("**/data/signals.json*", r => {
      // only the map's own request; the rest of the page keeps the published file
      if (new URL(r.request().frame().url()).pathname.startsWith("/intelligence-map/")) return r.fulfill({json: signals});
      return r.continue();
    });
    for (const width of [1440, 390]) {
      const page = await mapPage(browser,{viewport: {width, height: 900}}), errors = [];
      page.on("pageerror", e => errors.push(String(e)));
      await trading(page);
      await checkEarlySearch(page, BASE + "/", false);
      await page.evaluate(() => { try { localStorage.removeItem("sw2-map-view"); } catch (e) {} });
      await checkEarlySearch(page, BASE + "/", true);
      assert.equal(await page.locator("#sw2-globe").isVisible(), true, "globe is the default view");
      const frame = page.frameLocator("#sw2-globe-frame");
      await frame.locator("canvas:visible, svg#map:visible").first().waitFor({timeout: 30000});
      await page.waitForFunction(() => { const f = document.getElementById("sw2-globe-frame"); return f && f.contentWindow && f.contentWindow.NORDL_PRICES_LIVE; }, null, {timeout: 20000});
      await page.waitForFunction(()=>document.getElementById('sw2-globe-frame')?.contentWindow?.NORDL_MAP_READY===true);
      assert.equal(await frame.locator('#edgeCount').evaluate(node=>node.previousElementSibling.textContent),'Reported links');
      const layout = await page.evaluate(ids => {
        const f = document.getElementById("sw2-globe-frame"), w = f.contentWindow;
        return {frameHeight: f.getBoundingClientRect().height, live: w.NORDL_PRICES_LIVE.count, closes: w.NORDL_CLOSES_LABEL || null,
          registryGen: w.NORDL_REGISTRY_LIVE && w.NORDL_REGISTRY_LIVE.generation,
          missing: ids.filter(id => !document.getElementById(id)),
          below: ids.slice(1).every(id => document.getElementById(id).getBoundingClientRect().top > f.getBoundingClientRect().bottom),
          overflow: document.documentElement.scrollWidth > innerWidth + 1,
          menu: [...document.querySelectorAll('a[href="intelligence-map/"]')].filter(a => a.textContent.trim() === "Intelligence map").length};
      }, SECTIONS);
      assert.deepEqual(layout.missing, [], "Today sections missing");
      assert.ok(layout.below, "a Today section is not below the map");
      assert.ok(layout.live >= 20, "live closes not loaded");
      assert.ok(!layout.overflow, "horizontal overflow");
      assert.ok(layout.menu >= 1, "Intelligence map missing from the menu");
      if (SHOTS) await page.screenshot({path: path.join(SHOTS, `today-globe-${width}.png`)});
      await page.click('.sw2-views button[data-view="moves"]');
      await page.locator(".sw2-map-svg .dot").first().waitFor({timeout: 30000});
      const dots = await page.locator(".sw2-map-svg .dot").count();
      assert.ok(dots > 50, "market moves map has too few dots");
      if (SHOTS) await page.screenshot({path: path.join(SHOTS, `today-moves-${width}.png`)});
      await page.click('.sw2-views button[data-view="globe"]');

      const map = await mapPage(browser,{viewport: {width, height: 900}}), mapErrors = [];
      map.on("pageerror", e => mapErrors.push(String(e)));
      await trading(map);
      for (const clear of [false, true]) await checkEarlySearch(map, BASE + "/intelligence-map/", clear);
      await map.waitForFunction(() => window.NORDL_MAP_READY === true && document.querySelector(".nordl-live-note"), null, {timeout: 30000});
      await map.waitForTimeout(800);
      const lost = await map.evaluate(() => window.NORDL_UNPLACED);
      assert.deepEqual(lost, [], "prices that reach no company on the map: " + lost);
      const q = newest.name.split(/\s+/)[0];
      await map.fill("#search", q);
      await map.waitForTimeout(500);
      const found = (await map.locator("#results").innerText()).includes(newest.name.split(/\s+/)[0]);
      assert.ok(found, "newest admitted company not found: " + newest.name);
      const mapOverflow = await map.evaluate(() => document.documentElement.scrollWidth > innerWidth + 1);
      assert.ok(!mapOverflow, "map page overflow");
      if (SHOTS) await map.screenshot({path: path.join(SHOTS, `map-${width}.png`)});

      const other = await mapPage(browser,{viewport: {width, height: 900}});
      await other.goto(BASE + "/stocks-v2.html", {waitUntil: "load"});
      await other.waitForTimeout(1200);
      const otherMenu = await other.locator('a[href="intelligence-map/"]').count();
      assert.ok(otherMenu >= 1, "Intelligence map missing from the menu on stocks-v2.html");

      assert.deepEqual(errors, [], "Today page errors");
      assert.deepEqual(mapErrors, [], "map page errors");
      out.push({width, earlySearch: "passed (home and map, filled and cleared)", ...layout, movesDots: dots, newest: newest.name, mapFound: found, otherMenu});

      assert.equal(await frame.locator('#issuerSites').count(),0);
      assert.ok(await frame.locator('body').evaluate(()=>!performance.getEntriesByType('resource').some(e=>e.name.includes('company-economic-segments'))));
      await checkVertiv(map, BASE);
      await checkReviewedPairs(map, BASE);
      await checkHistoricalCapital(map);
      await checkDisclosureRoles(map,BASE);
      await checkIssuerFocus(map, BASE);
      await checkInvestorContext(map);
      await checkEarlyInvestor(map);
      await checkOperations(map);
      await checkRoles(map);
      await checkNetwork(map);
      assert.deepEqual(mapErrors, [], "map interaction errors");
      await Promise.all([page.close(), map.close(), other.close()]);
    }
    for(const width of [320,1024]){
      const map=await mapPage(browser,{viewport:{width,height:820}}),errors=[];
      map.on('pageerror',e=>errors.push(String(e)));
      await checkIssuerFocus(map,BASE);
      await checkNetwork(map);
      await checkOperations(map);
      assert.deepEqual(errors,[],'map interaction errors at '+width);
      out.push({width,issuerFocus:true});
      await map.close();
    }
    const night = structuredClone(signals), session = night.marketComparisonDate;
    night.companies.forEach(c => { if (c.priceStatus === "reported") c.priceStatus = "retained"; });
    // A holiday comparison date may have no reported closes at all. Build
    // both scenarios in this browser fixture only, keeping real map identities.
    assert.match(session, /^\d{4}-\d{2}-\d{2}$/);
    const retained = night.companies.filter(c => c.priceStatus === "retained" && !c.mic && c.close > 0);
    const same = retained.find(c => c.date === session && Number.isFinite(c.changePct) && c.sessionComplete !== false)
      || retained.find(c => Number.isFinite(c.changePct) && c.sessionComplete !== false);
    assert.ok(same, "expected a dated completed price for the overnight scenario");
    const old = retained.find(c => c.ticker !== same.ticker);
    assert.ok(old, "expected a second distinct company to check a past close");
    Object.assign(same, {date: session, sessionComplete: true, changePct: same.changePct || 1.25});
    const earlier = new Date(Date.parse(session) - 7 * 86400000).toISOString().slice(0, 10);
    // Never inherit a session flag from a moving live snapshot. Both kinds
    // of saved price suppress returns, but only one is a completed close.
    Object.assign(old, {date: earlier, sessionComplete: true, close: 1.13, changePct: -2.42});
    const intraday = retained.find(c => c.ticker !== same.ticker && c.ticker !== old.ticker);
    assert.ok(intraday, "expected a third distinct company for an unfinished session");
    Object.assign(intraday, {date: session, sessionComplete: false, close: 1.17, changePct: 2.45});
    const cboe = await (await fetch(BASE + "/data/cboe-eod-closes-v1.json")).json();
    for (const width of [1200, 390]) {
      const map = await mapPage(browser,{viewport: {width, height: 900}}), errors = [];
      map.on("pageerror", e => errors.push(String(e)));
      await map.route("**/data/signals.json*", r => r.fulfill({json: night}));
      await map.goto(BASE + "/intelligence-map/", {waitUntil: "load"});
      await map.waitForFunction(() => window.NORDL_MAP_READY === true && document.querySelector(".nordl-live-note"), null, {timeout: 30000});
      const got = await map.evaluate(() => window.NORDL_PRICES_LIVE && {prices: DATA.prices, ids: DATA.records.map(r => r.id)});
      assert.ok(got, "at night the map fell back to its built-in snapshot prices");
      assert.equal(got.prices[same.ticker].change, same.changePct, "the session's own close keeps its change");
      const kept = (cboe.retained || []).find(r => got.ids.includes(r.listingId) && r.date !== session && !night.companies.some(c => c.ticker === r.listingId && c.close));
      const seen = [];
      const saved = [
        [old.ticker, earlier + " close"],
        [intraday.ticker, session + ", before the session closed"],
      ];
      if (kept) saved.push([kept.listingId, kept.date + " Cboe close"]);
      for (const [id, when] of saved) {
        assert.equal(got.prices[id] && got.prices[id].change, null, "a past price has no change: " + id);
        const text = await map.evaluate(x => { state.selected = x; renderDetail(); // Related companies can have valid returns. Inspect the selected company's own quote and change line.
          const price = document.querySelector("#detail .price");
          return price.textContent + " " + price.nextElementSibling.textContent; }, id);
        assert.match(text, /Last saved price/, id + ": " + text.slice(0, 200));
        assert.ok(text.includes(when), id + ": expected " + when + " in " + text.slice(0, 200));
        assert.ok(!/\d\.\d\d%/.test(text), "a past price must not show a change: " + text.slice(0, 200));
        seen.push(id);
      }
      const label = await map.evaluate(() => [NORDL_CLOSES_LABEL, quoteStats(DATA.records).n, Object.values(DATA.prices).filter(p => p.past).length]);
      assert.ok(label[2] >= 2, "expected a past close and an unfinished price");
      assert.ok(!(await map.evaluate(() => document.documentElement.scrollWidth > innerWidth + 1)), "map overflow at night");
      if (SHOTS) { await map.locator(".price").first().scrollIntoViewIfNeeded().catch(() => {}); await map.screenshot({path: path.join(SHOTS, `map-night-${width}.png`)}); }
      assert.deepEqual(errors, [], "map page errors at night");
      out.push({night: width, label, past: seen, note: (await map.locator(".nordl-live-note").textContent()).slice(0, 330)});
      await map.close();
    }
  } finally { await browser.close(); }
  console.log("STOCKWATCH_MAP_BROWSER " + JSON.stringify(out));
})().catch(e => { console.error(e); process.exit(1); });

async function checkRoles(page) {
  const width=page.viewportSize().width;
  const visit=async id=>{
    await page.goto(BASE+'/intelligence-map/?company='+encodeURIComponent(id));
    await page.waitForFunction(()=>window.NORDL_MAP_READY===true);
  };
  await visit('graph:spacex');
  const role=page.locator('#issuerRole'),panel=page.locator('#companyLens');
  assert.match(await panel.innerText(),/Space Exploration Technologies Corporation/);
  assert.equal(await page.locator('#connections button').count(),1);
  assert.match(await page.locator('#connections').innerText(),/Supplier/);
  assert.match(await page.locator('#connections').innerText(),/Financing to/);
  for(const mode of ['globe','flat']){
    await page.selectOption('#projectionMode',mode);
    assert.ok(await page.locator('#edgeDirection').isEnabled());
    for(const [value,title,day,subject] of [
      ['suppliers','Supplier','2026-11-10','First HJT'],
      ['finance','Financing to','2026-11-11','Subordinated secured loan']
    ]){
      await role.selectOption(value);
      assert.equal(await role.inputValue(),value);
      const story=await page.locator('.lens-story').textContent();
      assert.ok([title,day,subject].every(t=>story.includes(t)),story);
      assert.equal(await page.locator('#spotCount').textContent(),'1');
      assert.equal(await page.locator('#v8LedgerRows [data-evidence-id]').count(),1);
      const source=await page.locator('.lens-story a').getAttribute('href');
      assert.match(source,/^https:\/\//);
      assert.equal(await page.locator('#briefs a').getAttribute('href'),source);
      assert.equal(await page.locator('#detail .edgecard a').getAttribute('href'),source);
      assert.equal(await page.evaluate(()=>document.documentElement.scrollWidth>innerWidth+1),false);
      if(SHOTS&&mode==='globe'&&value==='suppliers')
        await panel.screenshot({path:path.join(SHOTS,'supplier-'+width+'.png')});
    }
    await role.selectOption('customers');
    assert.match(await panel.innerText(),/No reported links match/);
    assert.equal(await page.locator('#connections button,#briefs a,.lens-story').count(),0);
    await page.locator('#allEvidence').press('Enter');
    assert.equal(await role.inputValue(),'all');
    assert.equal(await page.locator('#v8LedgerRows [data-evidence-id]').count(),await page.evaluate(()=>edges.length));
  }
  await role.selectOption('suppliers');
  await page.locator('#connections button').press('Enter');
  assert.equal(await role.inputValue(),'all');
  await role.selectOption('customers');
  assert.match(await page.locator('.lens-story').textContent(),/Customer/);
  await page.locator('#groupEvidence summary').press('Enter');
  assert.match(await panel.innerText(),/Ownership remains unknown/);
  const ids=await page.evaluate(()=>[entities.investor.key,entities.nvidia.key]);
  for(const [id,value,status] of [
    [ids[0],'equity','historical holding'],
    [ids[1],'suppliers','conditional commitment']
  ]){
    await visit(id);
    await role.selectOption(value);
    const rows=page.locator('#connections button').filter({hasText:status});
    assert.ok(await rows.count(),status+' missing');
    assert.match(await rows.first().textContent(),/\d{4}-\d{2}-\d{2}/);
    assert.ok(await page.locator('#v8LedgerRows button').filter({hasText:status}).count());
    assert.ok(await page.locator('#briefs button').filter({hasText:status}).count());
  }
  const hydro=await page.evaluate(()=>DATA.directory.ids.get('NHY.OL'));
  assert.ok(hydro);
  await visit(hydro);
  const group=page.locator('#groupEvidence');
  assert.doesNotMatch(await panel.innerText(),/0 of 0|0 source URLs/);
  assert.match(await panel.innerText(),/Subsidiaries are shown separately/);
  assert.match(await group.innerText(),/Norsk Hydro → Hydro Energi AS/);
  assert.match(await group.innerText(),/100% reported as of 2025-12-31. Current stake unverified/);
  assert.equal(await group.locator('a').count(),2);
  assert.doesNotMatch(await page.locator('#connections').textContent(),/Hydro Energi AS/);
  if(SHOTS)await panel.screenshot({path:path.join(SHOTS,'hydro-'+width+'.png')});
  const pilot='**/data/ownership-pilot-v1.json*';
  await page.route(pilot,async route=>{
    const json=await (await route.fetch()).json();
    json.links[0].needsReview=true;
    await route.fulfill({json});
  });
  await visit(hydro);
  assert.match(await group.textContent(),/Subsidiary evidence unavailable/);
  assert.equal(await group.locator('a').count(),0);
  await page.unroute(pilot);
  for(const file of ['map.js','activity-data.js','globe.js','facility-data.js']){
    const pattern='**/intelligence-map/'+file+'*';
    await page.route(pattern,r=>r.fulfill({status:503,body:''}));
    await page.goto(BASE+'/intelligence-map/');
    await page.waitForFunction(()=>typeof window.NORDL_MAP_READY==='boolean');
    assert.equal(await page.evaluate(()=>window.NORDL_MAP_READY),file==='facility-data.js',file);
    assert.ok(await page.locator('#mapLoadNotice button').isVisible());
    await page.unroute(pattern);
  }
  await page.locator('#mapLoadNotice button').click();
  await page.waitForFunction(()=>window.NORDL_MAP_READY===true&&!document.getElementById('mapLoadNotice'));
  console.log('MAP_ROLES_AND_RETRY',width,'ok');
}

async function checkVertiv(page, root) {
  const listing = "grid:XNYS:VRT";
  const url = new URL("/intelligence-map/", root);
  url.searchParams.set("company", listing);
  await page.goto(url.href);
  await page.waitForFunction(() => window.NORDL_MAP_READY === true);
  assert.equal(await page.evaluate(() => state.selected), listing);
  const profile = new URL(await page.locator('#detail a[href*="company-preview"]:not([href*="#"])').evaluate(a => a.href));
  const annual = page.locator('#detail a[href$="#cp-annual"]');
  assert.equal(await annual.evaluate(a=>a.href),profile.href+'#cp-annual');
  assert.ok(await annual.evaluate(a=>a.getBoundingClientRect().height>=44));
  await annual.focus();
  assert.ok(await annual.evaluate(a=>a===document.activeElement));
  assert.equal(profile.origin, "https://stocks.nordl.dev");
  assert.equal(profile.searchParams.get("id"), listing);
  await page.locator("#cnOpen").press("Enter");
  const cards = page.locator("#cnBody .cn-edge");
  assert.equal(await cards.count(), 2);
  assert.equal(new Set(await cards.locator(".cn-source").evaluateAll(links => links.map(a => a.href))).size, 2);
  for (const [key, peer, direction, date, reviewed, host] of [
    ["infineon-vertiv-power", /Infineon/, /incoming/i, "2026-11-04", "2026-11-18", "www.vertiv.com"],
    ["vertiv-to-nvidia-2025-10-13", /NVIDIA/, /outgoing/i, "2025-10-13", "2026-12-16", "developer.nvidia.com"]
  ]) {
    const card = cards.filter({has:page.locator('.cn-link[href*="disclosure='+key+'"]')});
    assert.match(await card.locator("[data-peer]").innerText(), peer);
    assert.match(await card.locator("..").locator("h3").innerText(), direction);
    assert.ok((await card.innerText()).includes("Disclosed "+date));
    assert.ok((await card.innerText()).includes("Reviewed "+reviewed));
    const source = await card.locator(".cn-source").getAttribute("href");
    assert.equal(new URL(source).hostname, host);
    const local = new URL(await card.locator(".cn-link").evaluate(a => a.href));
    assert.equal(local.searchParams.get("company"), listing);
    assert.equal(new URL(await card.locator(".cn-cross").getAttribute("href")).search, local.search);
    local.searchParams.set("company", "graph:vertiv");
    await page.goto(local.href);
    for (const reload of [false, true]) {
      if (reload) await page.reload();
      await page.waitForFunction(() => window.NORDL_MAP_READY === true);
      assert.equal(await page.evaluate(() => state.selected), listing);
      assert.equal(await card.getAttribute("aria-current"), "true");
      assert.equal(await card.locator(".cn-source").getAttribute("href"), source);
      assert.ok(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth + 1));
    }
  }
}


async function checkHistoricalCapital(page){
  const width=page.viewportSize().width;
  const root=page.locator('#cnBody .cn-stakes');
  async function visit(company){
    await page.goto(BASE+'/intelligence-map/?company=graph:'+company);
    await page.waitForFunction(()=>window.NORDL_MAP_READY===true);
    await page.locator('#cnOpen').press('Enter');
    await page.locator('#cnTitle').waitFor();
    assert.ok(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth+1));
  }
  const pattern='**/intelligence-map/activity-data.js*';
  let resume;
  const delayed=new Promise(resolve=>{resume=resolve});
  const pause=async route=>{await delayed;await route.continue()};
  await page.route(pattern,pause);
  try{
    await page.goto(BASE+'/intelligence-map/?company=graph:ericsson&disclosure=investor-to-ericsson-2026-10-16',
      {waitUntil:'domcontentloaded'});
    await page.locator('#cnOpen').press('Enter');
    const focused=root.locator('[data-stake="investor-to-ericsson-2026-10-16"] .cn-evidence');
    await focused.focus();
    assert.equal(await page.evaluate(()=>!!window.NORDL_MAP_READY),false);
    resume();
    await page.waitForFunction(()=>window.NORDL_MAP_READY);
    assert.ok(await focused.evaluate(a=>a===document.activeElement));
  }finally{
    resume();
    await page.unroute(pattern,pause);
  }
  await visit('ericsson');
  assert.equal(await root.locator('time').textContent(),'2026-09-30');
  assert.equal(await root.locator('li').count(),2);
  const holder=root.locator('li').filter({hasText:'Investor AB'});
  assert.equal(await holder.locator('strong').innerText(),'9.9%');
  assert.equal(await root.locator('li').filter({hasText:'Industrivärden'}).locator('strong').innerText(),'2.6%');
  assert.doesNotMatch(await root.innerText(),/12\.5%/);
  assert.match(await holder.innerText(),/Published 2026-10-16/);
  const source=await holder.locator('.cn-report').getAttribute('href');
  const link=holder.locator('.cn-evidence');
  assert.equal(new URL(await link.evaluate(a=>a.href)).searchParams.get('disclosure'),'investor-to-ericsson-2026-10-16');
  await link.press('Enter');
  const active=page.locator('#cnBody .cn-edge[aria-current="true"]');
  await active.waitFor();
  assert.equal(await active.locator('.cn-source').getAttribute('href'),source);
  await page.selectOption('#cnDirection','outgoing');
  assert.equal(await root.count(),0);
  await page.locator('#cnReset').press('Enter');
  assert.equal(await root.locator('li').count(),2);
  await page.selectOption('#cnRole','suppliers');
  assert.equal(await root.count(),0);
  await page.locator('#cnReset').press('Enter');
  await page.keyboard.press('Escape');
  assert.equal(await page.evaluate(()=>document.activeElement.id),'cnOpen');
  await visit('husqvarna');
  assert.deepEqual(await root.locator('time').allTextContents(),['2026-11-23','2026-09-30']);
  assert.match(await root.innerText(),/different dates/);
  await visit('investor');
  assert.ok(await root.locator('li').count()>=13);
  assert.match(await root.innerText(),/Reported investments/);
  await visit('lkab');
  assert.equal(await root.locator('strong').count(),0);
  assert.match(await root.innerText(),/lack a unique dated capital figure/);
  console.log('MAP21 historical capital, source, mixed dates and filters',width,'passed');
}

async function checkDisclosureRoles(page,root) {
  const width=page.viewportSize().width;
  const graph=JSON.parse(fs.readFileSync(path.resolve(__dirname,'../data/company-relationships.json'),'utf8'));
  const names=new Map(graph.entities.map(x=>[x.id,x.name]));
  const active=page.locator('#cnBody .cn-edge[aria-current="true"]');
  async function open(company,key){
    const url=new URL('/intelligence-map/',root);
    url.search=new URLSearchParams({company:'graph:'+company,disclosure:key});
    await page.goto(url.href);
    await page.waitForFunction(()=>window.NORDL_MAP_READY===true);
    assert.equal(await active.count(),1,company+' · '+key+' · '+await page.locator('#cnSummary').textContent());
    return graph.relationships.find(x=>x.id===key);
  }
  for(const [key,company,role] of [
    ['singulus-triumph-liabilities','singulus','Repaying party · Outgoing'],
    ['singulus-triumph-liabilities','triumph','Repayment counterparty · Incoming'],
    ['coreweave-nvidia-residual','nvidia','Conditional customer · Incoming'],
    ['coreweave-nvidia-residual','coreweave','Conditional supplier · Outgoing'],
    ['lkab-to-reetec-2022-11-08','lkab','Historical holder · Outgoing'],
    ['equinor-to-orsted-2024-12-23','orsted','Reported investee · Incoming'],
    ['mowi-to-arctic-fish-2023-02-15','mowi','Investing party · Outgoing'],
    ['infineon-vertiv-power','vertiv','Incoming']
  ]){
    const row=await open(company,key);
    const path=names.get(row.from)+' → '+names.get(row.to);
    const when=row.status==='historical_holding'?(row.eventOn?'As of '+row.eventOn:'As-of date unavailable'):
      row.eventOn?'Event '+row.eventOn:'Event date unavailable';
    assert.equal(await active.locator('.edge-path').textContent(),path);
    assert.ok((await active.locator('.edge-role').textContent()).includes(role),key+' '+role);
    assert.equal(await active.locator('.edge-date').textContent(),when);
    const text=await active.textContent();
    for(const label of ['Disclosed '+row.disclosedOn,'Reviewed '+row.reviewedOn,row.sourceLocator,row.conditions])
      if(label)assert.ok(text.includes(label),key+' missing '+label);
    if(row.status==='historical_holding')assert.match(text,/Current stake unknown/);
    else assert.ok(text.includes(row.status.replaceAll('_',' ')));
    assert.equal(await active.locator('.cn-source').getAttribute('href'),row.sourceUrl);
    assert.ok(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth+1));
    if(company==='singulus'){
      await page.selectOption('#cnRole','finance');
      await page.selectOption('#cnDirection','outgoing');
      for(const selector of ['.lens-story','#detail .edgecard','#briefs .trace-row']){
        const card=page.locator(selector);
        assert.equal(await card.locator('.edge-path').textContent(),path);
        assert.equal(await card.locator('.edge-date').textContent(),when);
        assert.equal(await card.locator('a').getAttribute('href'),row.sourceUrl);
        assert.ok((await card.textContent()).includes('Reviewed '+row.reviewedOn));
      }
      await page.selectOption('#cnDirection','incoming');
      assert.equal(await active.count(),0);
      assert.match(await page.locator('#cnSummary').textContent(),/hidden by filters/);
      await page.locator('#cnReset').press('Enter');
      assert.equal(await active.locator('.edge-path').textContent(),path);
    }
  }
  // Check every retained event independently of the selected endpoint.
  const events=graph.relationships.filter(r=>r.status!=='historical_holding'&&r.eventOn);
  assert.ok(events.length>=7);
  const projected=await page.evaluate(()=>edges.filter(e=>e.eventOn).map(e=>[e.disclosureId,e.eventOn,e.asOf]));
  assert.deepEqual(projected,events.map(e=>[e.id,e.eventOn,null]));
  console.log('MAP20 direction, status, dates and filters',width,'passed');
}

async function checkNetwork(page) {
  const width=page.viewportSize().width;
  async function visit(id){
    await page.goto(BASE+'/intelligence-map/?company='+encodeURIComponent(id));
    await page.waitForFunction(()=>window.NORDL_MAP_READY===true);
    await page.locator('#cnOpen').press('Enter');
    await page.locator('#cnTitle').waitFor();
    assert.ok(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth+1),'network exceeds viewport');
  }
  await visit('listing:XNAS:NVDA');
  assert.match(await page.locator('#cnTitle').innerText(),/NVIDIA/);
  const evidence=page.locator('#cnBody .cn-edge a.cn-source[href^="https://"]');
  assert.ok(await evidence.count()>0);
  const peerCount=new Set(await page.locator('#cnBody [data-peer]').evaluateAll(rows=>rows.map(r=>r.dataset.peer))).size;
  assert.ok((await page.locator('#cnSummary').innerText()).includes(peerCount+' counterparties'));
  assert.equal(await evidence.count(),await page.locator('#detail .edgecard').count());
  if(SHOTS)await page.screenshot({path:path.join(SHOTS,'network-'+width+'.png')});
  const card=page.locator('#cnBody .cn-edge').filter({has:page.locator('[data-peer="graph:micron"]')}).first();
  const source=await card.locator('.cn-source').getAttribute('href');
  const local=new URL(await card.locator('.cn-link').evaluate(a=>a.href));
  const cross=new URL(await card.locator('.cn-cross').getAttribute('href'));
  assert.equal(local.origin,new URL(page.url()).origin);
  assert.equal(cross.origin,'https://nordl.dev');
  assert.equal(cross.pathname,'/intelligence-map/');
  assert.equal(cross.search,local.search);
  assert.equal(local.searchParams.get('company'),await page.evaluate(()=>state.selected));
  assert.ok(local.searchParams.get('disclosure'));
  const current=page.locator('#cnBody article[aria-current="true"]');
  async function follow(url){
    await page.goto(url.href);
    await page.waitForFunction(()=>window.NORDL_MAP_READY===true);
  }
  for(const [k,v] of [['company','NHY.OL'],['disclosure','no-such-disclosure']]){
    const wrong=new URL(local);
    wrong.searchParams.set(k,v);
    await follow(wrong);
    assert.equal(await current.count(),0);
    assert.equal(await page.locator('#cnSummary').innerText(),'Requested disclosure unavailable for this company.');
    await page.locator('#cnOpen').press('Enter');
    await page.evaluate(()=>render());
    assert.equal(await current.count(),0);
    assert.equal(await page.locator('#cnSummary').innerText(),'Requested disclosure unavailable for this company.');
    await page.locator('#cnReturn').press('Enter');
    assert.equal(await page.locator('#cnSummary').innerText(),'Requested disclosure unavailable for this company.');
  }
  await follow(local);
  assert.equal(await current.count(),1);
  assert.equal(await current.locator('.cn-source').getAttribute('href'),source);
  assert.ok(await current.evaluate(n=>document.activeElement===n));
  assert.equal(await page.locator('#cnOpen').getAttribute('aria-expanded'),'true');
  const summary=page.locator('#cnSummary');
  assert.equal(await summary.getAttribute('role'),'status');
  for(const [control,value] of [['cnDirection','outgoing'],['cnRole','customers']]){
    await page.selectOption('#'+control,value);
    assert.equal(await page.evaluate(()=>document.activeElement.id),control);
    await page.evaluate(()=>render());
    assert.equal(await current.count(),0);
    assert.match(await summary.innerText(),/hidden by filters/);
    assert.equal(new URL(page.url()).search,local.search);
    await page.locator('#cnReset').press('Enter');
    assert.equal(await current.count(),1);
    assert.ok(await current.evaluate(n=>document.activeElement===n));
    assert.equal(await current.locator('.cn-source').getAttribute('href'),source);
    assert.equal(await current.locator('.cn-link').evaluate(a=>a.href),local.href);
    assert.equal(await current.locator('.cn-cross').getAttribute('href'),cross.href);
    assert.match(await current.innerText(),/Disclosed 2026-02-25/);
    assert.match(await current.innerText(),/Reviewed 2026-11-17/);
    assert.match(await current.locator('..').locator('h3').innerText(),/incoming/i);
    assert.doesNotMatch(await summary.innerText(),/hidden|unavailable/);
    assert.ok(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth+1));
  }
  await page.keyboard.press('Escape');
  await page.locator('#cnOpen').press('Enter');
  assert.ok(await current.evaluate(n=>document.activeElement===n));
  await page.selectOption('#cnDirection','incoming');
  assert.equal(await page.locator('#edgeDirection').inputValue(),'incoming');
  assert.equal(await page.locator('#cnBody .cn-lane:last-child .cn-edge').count(),0);
  await page.selectOption('#cnRole','suppliers');
  assert.equal(await page.locator('#issuerRole').inputValue(),'suppliers');
  assert.match(await page.locator('#cnBody').innerText(),/conditional commitment/i);
  await page.locator('#cnReset').press('Enter');
  await page.locator('#cnBody [data-peer="graph:micron"]').first().press('Enter');
  assert.match(await page.locator('#cnTitle').innerText(),/Micron/);
  assert.equal(new URL(page.url()).searchParams.get('company'),'graph:micron');
  assert.equal(new URL(page.url()).searchParams.has('disclosure'),false);
  assert.equal(await current.count(),0);
  assert.equal(await page.locator('#detail a[href*="company-preview"]').count(),0);
  assert.equal(await page.evaluate(()=>document.activeElement.id),'cnTitle');
  await page.keyboard.press('Escape');
  assert.equal(await page.locator('#cnBody').isVisible(),false);
  assert.equal(await page.evaluate(()=>state.selected),'graph:micron');
  await visit('NHY.OL');
  assert.match(await page.locator('.cn-group').innerText(),/Hydro Energi AS/);
  assert.match(await page.locator('.cn-group').innerText(),/2025-12-31/);
  await page.locator('#cnReturn').click();
  assert.equal(await page.evaluate(()=>state.selected),'NHY.OL');
  await visit(await page.evaluate(()=>entities.investor.key));
  const history=await page.locator('#cnBody').innerText();
  assert.match(history,/2026-09-30/);
  assert.match(history,/2026-10-16/);
  const url='**/data/company-relationships.json*';
  const doc=await (await page.request.get(BASE+'/data/company-relationships.json')).json();
  for(const blocked of [{status:'rejected'},{status:'unknown'},{requiresReview:true},{eventOn:'2026-02-30'},{eventOn:'2999-01-01'},null]){
    await page.route(url,r=>{
      if(!blocked)return r.abort();
      const json=structuredClone(doc);
      Object.assign(json.relationships[0],blocked,{subject:'Must remain hidden'});
      return r.fulfill({json});
    });
    await visit('listing:XNAS:NVDA');
    assert.match(await page.locator('#cnBody').innerText(),/Updated disclosures unavailable/);
  assert.equal(await page.locator('#cnBody .cn-link,#cnBody .cn-cross').count(),0);
    assert.doesNotMatch(await page.locator('body').textContent(),/Must remain hidden/);
    await page.unroute(url);
  }
  console.log('MAP12_NETWORK',width,'ok');
}

async function checkReviewedPairs(page,root) {
  for (const [company, disclosure, host] of [
    ['SUBC.OL', 'subsea7-equinor-seven-viking-2026', 'www.subsea7.com'],
    ['ASML.AS', 'asml-tsmc-photomasks-2026', 'investor.asml.com'],
    ['AIR.PA', 'mistral-airbus-engineering-2026', 'mistral.ai'],
  ]) {
    const url = new URL('/intelligence-map/', root);
    url.search = new URLSearchParams({company, disclosure});
    await page.goto(url.href);
    await page.waitForFunction(() => window.NORDL_MAP_READY === true);
    const card = page.locator('#cnBody .cn-edge[aria-current="true"]');
    await card.waitFor({state:'attached', timeout:7000});
    assert.equal(await card.count(),1);
    assert.equal(new URL(await card.locator('.cn-source').getAttribute('href')).hostname,host);
    assert.equal(new URL(await card.locator('.cn-link').evaluate(a=>a.href)).searchParams.get('disclosure'),disclosure);
    assert.ok(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth+1));
  }
  console.log('MAP19 reviewed pairs',page.viewportSize().width,'passed');
}

// Activity arrives after map.js, allowing the disclosure rerender to run
// while the user is already in the investor directory.
async function checkEarlyInvestor(page) {
  let resume;
  const delayed=new Promise(resolve=>{ resume=resolve; });
  const pattern='**/intelligence-map/activity-data.js*';
  const pause=async route=>{await delayed; await route.continue();};
  const url=BASE+'/intelligence-map/?company=registry%3AXOSL%3ABBG006FCV2Q6&disclosure=aker-solutions-to-equinor-2026-12-28&investor=INV030';
  const link=page.locator('#investorStatus a'), dialog=page.locator('#iv-overlay');
  await page.route(pattern,pause);
  try {
    await page.goto(url,{waitUntil:'domcontentloaded'});
    await link.scrollIntoViewIfNeeded();
    await link.press('Enter');
    await page.frameLocator('#iv-overlay iframe').locator('#iv-detail-title').filter({hasText:'Norges Bank'}).waitFor();
    assert.equal(await page.evaluate(()=>!!window.NORDL_MAP_READY),false);
    const context=()=>page.evaluate(()=>[location.href,selectedDisclosure,state.selected,state.role,state.family,
      state.sector,$('edgeDirection')?.value||'all',byId.get(state.selected).listing,
      graphEdges(byId.get(state.selected)).find(e=>e.disclosureId===selectedDisclosure)?.url]);
    const before=await context();
    assert.equal(before[1],'aker-solutions-to-equinor-2026-12-28');
    assert.ok(before.at(-1),'selected disclosure must have a source');
    resume();
    await page.waitForFunction(()=>window.NORDL_MAP_READY);
    await dialog.locator('button').press('Escape');
    await dialog.waitFor({state:'detached'});
    assert.ok(await link.evaluate(el=>el===document.activeElement));
    assert.deepEqual(await context(),before);
    // A later explicit focus action wins over the queued close callback.
    await link.press('Enter');
    await dialog.waitFor();
    await page.evaluate(()=>{
      document.querySelector('#iv-overlay').close();
      document.querySelector('#search').focus({preventScroll:true});
    });
    await dialog.waitFor({state:'detached'});
    assert.ok(await page.locator('#search').evaluate(el=>el===document.activeElement));
    // A changed selection never inherits the previous investor's focus.
    await link.press('Enter');
    await dialog.waitFor();
    await page.evaluate(()=>select('listing:XNAS:NVDA'));
    await dialog.locator('button').press('Escape');
    await dialog.waitFor({state:'detached'});
    await link.waitFor();
    assert.doesNotMatch(page.url(),/investor=|disclosure=/);
    assert.ok(await link.evaluate(el=>el!==document.activeElement));
  } finally {
    resume();
    await page.unroute(pattern,pause);
  }
  console.log('PASS early map investor return and focus guards',page.viewportSize().width);
}

// Test-only rehearsal of a separately reviewed, exact next projection.
// Neither the candidate nor its pin is written to a production asset.
async function checkInvestorAppend(browser,width) {
  if(process.env.MAP_OFFLINE!=='1'||new URL(BASE).hostname!=='127.0.0.1')throw Error('loopback only');
  const page=await mapPage(browser,{viewport:{width,height:900}});
  const errors=[];
  page.on('pageerror',e=>errors.push(e.message));
  try {
    page.setDefaultTimeout(60000);
    const data=JSON.parse(fs.readFileSync(path.resolve(__dirname,'../data/investors-public-v1.json'),'utf8'));
    const model=path.resolve(__dirname,'../sw2/investor-model.mjs');
    const {validatePublicSnapshot,filterInvestors}=await import(require('node:url').pathToFileURL(model).href);
    await validatePublicSnapshot(data);
    const moduleText=fs.readFileSync(model,'utf8');
    const digest=()=>require('node:crypto').createHash('sha256')
      .update(JSON.stringify(data.investors.map(r=>[r.id,r.name,r.country]))).digest('hex');
    const prev=data.investors.length===30?'original':JSON.stringify(digest());
    const before='const projection = '+prev+';';
    assert.equal(moduleText.split(before).length,2);
    const investor='INV'+String(data.investors.length+1).padStart(3,'0');
    let name='Fixture Group '+investor;
    while(filterInvestors(data,{query:name}).length)name+='X';
    data.investors.push({id:investor,name,country:'SE'});
    const approved=moduleText.replace(before,'const projection = "'+digest()+'";');
    assert.notEqual(moduleText,approved);
    await page.route('**/data/investors-public-v1.json',r=>r.fulfill({json:data}));
    const directory=BASE+'/investors.html?investor='+investor;
    await page.goto(directory);
    await page.locator('#iv-status').filter({hasText:'unavailable'}).waitFor();
    assert.equal(await page.locator('.iv-pick').count(),0);
    await page.route('**/sw2/investor-model.mjs*',r=>r.fulfill({contentType:'text/javascript',body:approved}));
    await page.reload();
    await page.locator('#iv-detail-title').filter({hasText:name}).waitFor();
    assert.equal(await page.locator('.iv-pick').count(),data.investors.length);
    assert.match(await page.locator('#iv-detail-state').innerText(),/No holdings/);
    await page.locator('#iv-clear').press('Enter');
    assert.equal(await page.evaluate(()=>document.activeElement.dataset.id),investor);
    await page.locator('#iv-search').fill(name);
    assert.equal(await page.locator('.iv-pick').count(),1);
    const id=(await page.request.get(BASE+'/data/company-directory-v1.json').then(r=>r.json())).companies.find(c=>c.listingIds.length>1).listingIds[0];
    await page.goto(BASE+'/company-preview.html?id='+encodeURIComponent(id)+'&investor='+investor+'#cp-investors',{waitUntil:'domcontentloaded'});
    await page.locator('#cp-investor-context a').filter({hasText:name}).waitFor();
    const map=new URL(await page.locator('#cp-investor-map').evaluate(a=>a.href));
    assert.equal(map.origin,new URL(BASE).origin);
    assert.equal(map.searchParams.get('investor'),investor);
    assert.equal(map.searchParams.get('company'),id);
    await page.goto(map.href);
    await page.waitForFunction(()=>window.NORDL_MAP_READY===true);
    const link=page.locator('#investorStatus a');
    await link.filter({hasText:name}).waitFor();
    assert.match(await page.locator('#investorStatus').innerText(),/Holdings unpublished/);
    assert.equal(new URL(await page.locator('#investorCoverage').evaluate(a=>a.href)).searchParams.get('investor'),investor);
    await link.press('Enter');
    await page.frameLocator('#iv-overlay iframe').locator('#iv-detail-title').filter({hasText:name}).waitFor();
    await page.locator('#iv-overlay button').press('Escape');
    await page.locator('#iv-overlay').waitFor({state:'detached'});
    assert.ok(await link.evaluate(el=>el===document.activeElement));
    assert.ok(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth+1));
    assert.deepEqual(errors,[]);
    console.log('PASS INVEST7 reviewed addition and navigation',width);
  } finally {await page.close();}
}

async function checkInvestorContext(page) {
  const pair = await page.request.get(BASE + '/data/company-directory-v1.json').then(r=>r.json())
    .then(d=>d.companies.find(c=>c.listingIds.length>1).listingIds);
  const status=page.locator('#investorStatus'),profile=page.locator('#investorCoverage');
  async function visit(key,suffix) {
    await page.goto(BASE+'/intelligence-map/?company='+encodeURIComponent(key)+suffix);
    await page.waitForFunction(()=>window.NORDL_MAP_READY===true);
  }
  for(const key of pair.slice(0,2)){
    await visit(key,'&investor=INV030');
    await status.locator('a').waitFor();
    assert.match(await status.innerText(),/Holdings unpublished.*Norges Bank/s);
    const target=new URL(await profile.getAttribute('href'));
    assert.equal(target.searchParams.get('id'),key);
    assert.equal(target.searchParams.get('investor'),'INV030');
    assert.equal(target.hash,'#cp-investors');
    assert.equal(await page.locator('#detail .companytitle').count(),1);
    assert.ok(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth+1));
  }
  await visit('listing:XNAS:NVDA','');
  const key=await page.evaluate(()=>graphEdges(byId.get(state.selected)).find(e=>e.disclosureId).disclosureId);
  await visit('listing:XNAS:NVDA','&disclosure='+encodeURIComponent(key)+'&investor=INV030');
  const link=status.locator('a');
  await link.waitFor();
  const before=await page.evaluate(()=>[location.href,selectedDisclosure,state.role,state.selected,edges.length]);
  assert.equal(before[1],key);
  await link.press('Enter');
  const roster=page.frameLocator('#iv-overlay iframe');
  await roster.locator('#iv-detail-title').filter({hasText:'Norges Bank'}).waitFor();
  await page.locator('#iv-overlay button').press('Escape');
  await page.locator('#iv-overlay').waitFor({state:'detached'});
  assert.ok(await link.evaluate(el=>document.activeElement===el));
  assert.deepEqual(await page.evaluate(()=>[location.href,selectedDisclosure,state.role,state.selected,edges.length]),before);
  await visit(pair[0],'&investor=INV030');
  await page.fill('#search','NVDA');
  await page.locator('#results button[data-select="listing:XNAS:NVDA"]').press('Enter');
  await status.locator('a').waitFor();
  assert.doesNotMatch(page.url(),/investor=/);
  assert.doesNotMatch(await profile.getAttribute('href'),/investor=/);
  assert.doesNotMatch(await status.innerText(),/Norges Bank/);
  for(const suffix of ['&investor=INV030&investor=INV001','&investor=INV030&company=other','&investor=INVALID']) {
    await visit(pair[0],suffix);
    await status.locator('a').waitFor();
    assert.match(await status.innerText(),/unavailable/);
    assert.doesNotMatch(await profile.getAttribute('href'),/investor=/);
  }
  const pattern='**/data/investors-public-v1.json';
  await page.route(pattern,r=>r.fulfill({status:503}));
  try {
    await visit(pair[0],'&investor=INV030');
    await status.filter({hasText:'unavailable'}).waitFor();
    assert.equal(await status.locator('a').count(),0);
    assert.ok(await profile.isVisible());
  } finally { await page.unroute(pattern); }
  console.log('PASS map investor context and resets',page.viewportSize().width);
}

async function checkIssuerFocus(page,root) {
  async function visit(id) {
    await page.goto(root+'/intelligence-map/?company='+encodeURIComponent(id));
    await page.waitForFunction(()=>window.NORDL_MAP_READY===true);
  }
  await visit('listing:XNAS:NVDA');
  await page.waitForSelector('#companyLens strong');
  assert.match(await page.locator('#companyLens strong').innerText(),/NVIDIA/i);
  const width=page.viewportSize().width;
  const stats=await page.evaluate(()=>{
    const rows=edges.filter(e=>e.source==='nvidia'||e.target==='nvidia');
    return {links:edges.length,urls:new Set(edges.map(e=>e.url)).size,
      nvidiaLinks:rows.length,nvidiaUrls:new Set(rows.map(e=>e.url)).size};
  });
  assert.equal(await page.locator('#edgeCount').evaluate(n=>n.previousElementSibling.textContent),'Reported links');
  assert.equal(await page.locator('#edgeCount').textContent(),String(stats.links));
  assert.equal(await page.locator('#sourceCoverage').textContent(),stats.links+' reported links · '+stats.urls+' source URLs.');
  assert.equal(await page.locator('#spotCount').textContent(),String(stats.nvidiaLinks));
  assert.equal(await page.locator('#lensSources').textContent(),stats.nvidiaUrls+' source URLs');
  assert.ok(stats.nvidiaLinks>stats.nvidiaUrls,'expected repeated NVIDIA evidence');
  console.log('MAP_LINKS',width,JSON.stringify(stats));
  async function checkCompany(){
    const facts=await page.evaluate(()=>{
      const r=byId.get(state.selected),es=selectedEdges(r),keys=new Set(),counts=[0,0,0];
      for(const e of es){
        keys.add(entities[e.target===r.graph?e.source:e.target].key);
        const [from,to]=[e.source,e.target].map(id=>cityOf(byId.get(entities[id].key)));
        counts[!cities[from]||!cities[to]?2:from===to?1:0]++;
      }
      return {n:es.length,urls:new Set(es.map(e=>e.url)).size,counts,keys:[...keys].sort(),latest:es[0],name:r.name,overflow:document.documentElement.scrollWidth>innerWidth+1};
    });
    assert.ok(!facts.overflow,'company view overflow at '+width);
    assert.deepEqual(await page.locator('#connections button').evaluateAll(bs=>bs.map(b=>b.dataset.select).sort()),facts.keys);
    assert.ok(await page.locator('#connections button').evaluateAll(bs=>bs.every(b=>b.getBoundingClientRect().height>=44)));
    assert.equal(await page.locator('#companyLens strong').textContent(),facts.name);
    assert.equal(await page.locator('#lensSources').textContent(),facts.urls+' source URL'+(facts.urls===1?'':'s'));
    assert.equal(await page.locator('.lens-counts b').textContent().then(s=>parseInt(s,10)),facts.n);
    assert.ok((await page.locator('#networkCount').textContent()).endsWith(facts.n+' reported link'+(facts.n===1?'':'s')));
    if(facts.latest){
      assert.deepEqual((await page.locator('.lens-places').innerText()).match(/\d+/g).map(Number),facts.counts);
      assert.equal(await page.locator('.lens-story time').textContent(),facts.latest.date);
      assert.equal(await page.locator('.lens-story a').getAttribute('href'),facts.latest.url);
      assert.match(facts.latest.url,/^https:\/\//);
    }else assert.equal(await page.locator('.lens-story,.lens-jump').count(),0);
  }
  await checkCompany();
  assert.ok(await page.evaluate(()=>{
    const points=[...document.querySelectorAll('.globe-node-count')].map(e=>e.getBoundingClientRect());
    return points.length>0&&[...document.querySelectorAll('.globe-label rect')].every(e=>{
      const b=e.getBoundingClientRect();
      return points.every(p=>p.left>=b.right||p.right<=b.left||p.top>=b.bottom||p.bottom<=b.top);
    });
  }),'an exchange label covers a listing count');
  assert.equal(await page.evaluate(()=>locationPair({source:'unlikely:missing',target:'nvidia'}).kind),'missing');
  assert.equal(await page.evaluate(()=>cityOf({venue:'XOSL'})),'Oslo');
  if(SHOTS){
    await page.waitForTimeout(900);
    await page.screenshot({path:path.join(SHOTS,'company-'+width+'.png')});
    if(width<=390){
      await page.locator('#companyLens').evaluate(e=>e.scrollIntoView({block:'start'}));
      await page.screenshot({path:path.join(SHOTS,'evidence-'+width+'.png')});
      await page.evaluate(()=>scrollTo(0,0));
    }
  }
  await page.selectOption('#projectionMode','flat');
  assert.ok(await page.locator('#map').isVisible());
  await checkCompany();
  await page.selectOption('#projectionMode','globe');
  await page.locator('#globeCanvas:visible').waitFor();
  await page.locator('.map-options').press('Enter');
  await page.selectOption('#edgeDirection','incoming');
  await checkCompany();

  assert.match(await page.locator('#companyLens').innerText(),/0 outgoing/);
  const links=await page.locator('#detail .edgecard').count();
  assert.ok(links>0);
  assert.equal(await page.locator('#spotCount').textContent(),String(links));
  assert.equal(await page.locator('#companyMarkerMode').inputValue(),'links');
  assert.equal(await page.locator('#v8LedgerRows [data-evidence-id]').count(),links);
  await page.locator('.lens-jump').press('Enter');
  const first=page.locator('#connections button').first();
  const next=await first.getAttribute('data-select');
  if(SHOTS)await page.screenshot({path:path.join(SHOTS,'connections-'+width+'.png')});
  await first.press('Enter');
  assert.equal(await page.evaluate(()=>state.selected),next);
  assert.equal(await page.evaluate(()=>document.activeElement.id),'companyLens');
  await checkCompany();
  await page.selectOption('#flowScope','off');
  await checkCompany();
  const unlisted=await page.evaluate(()=>records.find(r=>r.kind==='unlisted'&&!graphEdges(r).length)?.id);
  assert.ok(unlisted,'an unlisted company without links is needed');
  await visit(unlisted);
  await checkCompany();
  assert.match(await page.locator('#companyLens').innerText(),/Unlisted/);
  assert.equal(await page.locator('#detail .price.empty').textContent(),'No price in this map');
  const unpriced=await page.evaluate(()=>records.find(r=>r.kind==='listed'&&!DATA.prices[r.id])?.id);
  if(unpriced){
    await visit(unpriced);
    assert.equal(await page.locator('#detail .price.empty').textContent(),'No price in this map');
    assert.match(await page.locator('#detail .price.empty + .subnote').textContent(),/coverage varies/);
  }
  await page.fill('#search','NVDA');
  await page.locator('#results button[data-select="listing:XNAS:NVDA"]').press('Enter');
  await checkCompany();
  assert.equal(await page.locator('#spotCount').textContent(),String(stats.nvidiaLinks));
  await page.locator('#examples button').first().press('Enter');
  await checkCompany();
  await visit('missing:never-select-a-default');
  await page.evaluate(()=>history.replaceState(null,'',location.search+'&disclosure=unavailable'));
  assert.match(await page.locator('#companyLens').innerText(),/Company unavailable/);
  assert.equal(await page.locator('#detail .companytitle,#network g,#briefs .brief,#connections button,.lens-story').count(),0);
  const recovered=await page.evaluate(()=>{select(DATA.directory.ids.get('listing:XNAS:NVDA'));return state.selected});
  assert.equal(new URL(page.url()).searchParams.get('company'),recovered);
  assert.equal(new URL(page.url()).searchParams.has('disclosure'),false);
  await page.reload();
  await page.waitForFunction(()=>window.NORDL_MAP_READY===true);
  assert.equal(await page.evaluate(()=>state.selected),recovered);
}
async function checkOperations(page){
  const width=page.viewportSize().width;
  const visit=async id=>{
    await page.goto(BASE+'/intelligence-map/?company='+encodeURIComponent(id));
    await page.waitForFunction(()=>window.NORDL_MAP_READY===true);
  };
  const pick=async id=>page.evaluate(id=>select(DATA.directory.ids.get(id)),id);
  const lens=page.locator('#companyLens'),sites=page.locator('#issuerSites');
  const models=page.locator('#issuerSegments');
  const layout=async()=>{
    assert.ok(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth+1),'width '+width);
    assert.ok(await lens.evaluate(e=>e.scrollWidth<=e.clientWidth+1));
  };
  const segmentURL='**/company-economic-segments-v1.json';
  const siteURL='**/facility-data.js';
  const segments=await (await page.request.get(BASE+'/data/company-economic-segments-v1.json')).json();
  const slow=width===390;
  let resume;
  if(slow){
    const waiting=new Promise(resolve=>{resume=resolve;});
    await page.route(segmentURL,async route=>{await waiting;await route.fulfill({json:segments});});
  }
  await visit('unlisted:lkab');
  await sites.locator('summary').press('Enter');
  if(slow)resume();
  await page.waitForFunction(()=>DATA.segments instanceof Map);
  if(slow){
    assert.ok(await sites.locator('summary').evaluate(e=>e===document.activeElement && e.parentElement.open));
    await page.unroute(segmentURL);
  }
  assert.equal(await page.evaluate(()=>DATA.segments.size),10);
  assert.match(await lens.innerText(),/Unlisted · no exchange location/);
  assert.deepEqual(await sites.locator('article').evaluateAll(nodes=>nodes.map(e=>e.dataset.siteId).sort()),
    ['SWE0016','SWE0017','SWE0018','SWE0019']);
  assert.equal(await sites.locator('[data-site-status=assumed]').count(),3);
  assert.equal(await sites.getByText(/2026-01-20/).count(),4);
  const inactive=sites.locator('[data-site-id=SWE0018]');
  assert.match(await inactive.innerText(),/Mertainen Mine[\s\S]*Inactive/);
  assert.equal(await page.evaluate(()=>Boolean(cities[cityOf(byId.get(state.selected))])),false);
  assert.equal(await page.locator('[data-company-id="unlisted:lkab"]').count(),0);
  assert.doesNotMatch(await sites.innerText(),/50000000/);
  await layout();
  if(SHOTS)await sites.screenshot({path:path.join(SHOTS,'lkab-'+width+'.png')});
  await inactive.locator('button').press('Enter');
  const detail=page.locator('#facilityDetail');
  assert.match(await detail.innerText(),/SWE0018[\s\S]*Coordinates[\s\S]*Unavailable/);
  assert.match(await detail.innerText(),/do not sum/i);
  assert.ok(await detail.evaluate(e=>e===document.activeElement));
  assert.equal(await detail.locator('a[href^="https://lkab.com/"]').count(),2);
  await page.fill('#facilitySearch','Boliden');
  assert.match(await page.locator('#facilityResult').innerText(),/11 matching records · 9 distinct facility IDs/);
  assert.doesNotMatch(await detail.innerText(),/SWE0018/);
  for(const [id,statuses] of [
    ['BOL.ST',['ready']],['NHY.OL',['partial','partial','blocked']],
    ['ref:XHEL:FORTUM',['blocked']],['ref:XOSL:EQNR',['ready','ready','blocked']]
  ]){
    await pick(id);
    assert.equal(await sites.locator('article').count(),0);
    assert.doesNotMatch(await sites.textContent(),/Boliden Mineral|Kevitsa|LKAB/);
    await models.locator('summary').press('Enter');
    assert.deepEqual(await models.locator('[data-model-status]').evaluateAll(nodes=>nodes.map(e=>e.dataset.modelStatus)),statuses);
    assert.match(await models.innerText(),/Industry context only/);
    assert.equal(await models.locator('time').textContent(),segments.generated);
    assert.equal(await models.locator('a').getAttribute('href'),'/data/company-economic-segments-v1.json');
    await layout();
    if(SHOTS&&id==='ref:XOSL:EQNR')await models.screenshot({path:path.join(SHOTS,'equinor-'+width+'.png')});
  }
  await pick('NVDA');
  assert.equal(await lens.locator('.ops article').count(),0);
  assert.match(await models.textContent(),/No verified industry mapping/);
  assert.match(await sites.textContent(),/No verified Nordic operator match/);
  if(width===390){
    const snapshot=await page.evaluate(()=>window.NORDL_FACILITY_DATA);
    const kiruna=snapshot.rows.find(x=>x.id==='SWE0016');
    snapshot.rows.push({...kiruna,operator:'Other operator'});
    snapshot.rows.find(x=>x.id==='SWE0017').reviewRequired=true;
    snapshot.rows.find(x=>x.id==='SWE0018').date='2/31/2026';
    snapshot.rows.find(x=>x.id==='SWE0019').source1='javascript:alert(1)';
    await page.route(siteURL,r=>r.fulfill({contentType:'application/javascript',body:'window.NORDL_FACILITY_DATA='+JSON.stringify(snapshot)}));
    const bad=structuredClone(segments);
    bad.companies['BOL.ST'].segments[0].private=true;
    bad.companies['ref:XHEL:FORTUM'].name='Other issuer';
    bad.companies['NHY.OL'].segments.push({...bad.companies['NHY.OL'].segments[0],status:'ready'});
    await page.route(segmentURL,r=>r.fulfill({json:bad}));
    await visit('unlisted:lkab');
    await page.waitForFunction(()=>DATA.segments instanceof Map);
    assert.equal(await sites.locator('article').count(),0);
    assert.match(await sites.textContent(),/incomplete/);
    for(const id of ['BOL.ST','NHY.OL','ref:XHEL:FORTUM']){
      await pick(id);
      assert.equal(await models.locator('article').count(),0);
    }
    await page.unroute(siteURL);
    await page.unroute(segmentURL);
    for(const generated of ['2026-02-31','2999-01-01',null]){
      await page.route(segmentURL,r=>generated?r.fulfill({json:{...segments,generated}}):r.fulfill({status:503,body:''}));
      await visit('ref:XOSL:EQNR');
      await page.waitForLoadState('networkidle');
      assert.match(await models.textContent(),/unavailable/);
      await page.unroute(segmentURL);
    }
  }
  console.log('MAP6_OPERATIONS',width,'ok');
}
