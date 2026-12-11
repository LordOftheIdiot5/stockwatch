import {favorites} from './common-v2.js';
import {companyEvidence,evidenceSection,bindEvidence} from './company-commercial-v1.js';
import {scopes,marketOnly} from './research-capabilities-v1.js';
// Stockwatch company pages (preview): one page for every tracked listing, and an all-companies list.
//   company-preview.html            -> searchable list of all tracked listings
//   company-preview.html?id=<id>    -> one company: identity, price where we may show it, news, data we hold
const $ = (id) => document.getElementById(id);
const esc = (s) => String(s ?? "").replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
const safeUrl = (u) => (/^https?:\/\//i.test(String(u || "")) ? String(u) : null);
const num = (v) => (typeof v === "number" && Number.isFinite(v) ? v : null);
const nf = (v, d = 0) => (num(v) === null ? "–" : v.toLocaleString("en-GB", { minimumFractionDigits: d, maximumFractionDigits: d }));
const pct = (v, d = 2) => (num(v) === null ? "–" : (v > 0 ? "+" : v < 0 ? "−" : "") + Math.abs(v).toFixed(d) + "%");
const norm = (s) => String(s || "").toLowerCase().normalize("NFD").replace(/[̀-ͯ]/g, "");
const titleCase = (s) => (s && s === s.toUpperCase() && /[A-Z]{4}/.test(s)
  ? s.toLowerCase().replace(/(^|[\s\-/(])(\p{L})/gu, (m, a, b) => a + b.toUpperCase()).replace(/\b(Asa|Ab|Oyj|Plc|Se|Sa|Nv|Ag)\b/g, (m) => m.toUpperCase())
  : s);
const day = (iso) => { const t = Date.parse(iso); return Number.isNaN(t) ? "" : new Date(t).toLocaleDateString("en-GB", { day: "numeric", month: "short", year: "numeric", timeZone: "UTC" }); };
const MIC_VENUE = { XETR: "XETRA", XSWX: "SIX Swiss", XZAG: "Zagreb", XIST: "Istanbul", XNYS: "New York", XNAS: "New York", XKRX: "Seoul", XTKS: "Tokyo", XSHG: "Shanghai", XNSE: "Mumbai", XTSE: "Toronto" };
const DISPLAY = "https://stockwatch-nasdaq-display.gauchovidar.workers.dev/";
const GROUP = { monitored: "Hourly scan", registry: "Exchange registry", target: "Research target", expansion: "Research expansion" };
async function load(path) { try { const r = await fetch(path, { cache: "no-cache" }); return r.ok ? await r.json() : null; } catch { return null; } }

function universe(d) {
  const sig = new Map((d.signals?.companies || []).map((c) => [c.ticker, c]));
  const out = new Map();
  for (const r of d.listing?.records || []) out.set(r.id, { ...r, name: titleCase(r.name || r.id), group: r.group, c: sig.get(r.id) || null });
  for (const r of d.grid?.records || []) if (!out.has(r.id)) out.set(r.id, { ...r, name: titleCase(r.name), venue: MIC_VENUE[r.mic] || r.market, group: "expansion", c: null });
  for (const [t, c] of sig) if (!out.has(t)) out.set(t, { id: t, name: c.name, venue: c.exchange, sector: c.sector, group: "monitored", c });
  return [...out.values()];
}
function newsRows(d) {
  const rows = [], seen = new Set();
  for (const src of [d.news?.items || [], d.newsU?.items || [], d.monthA?.items || [], d.monthB?.items || [], d.prevA?.items || [], d.prevB?.items || []])
    for (const x of src) if (x.url && !seen.has(x.url)) { seen.add(x.url); rows.push(x); }
  return rows.filter((x) => x.identityTier !== "review_candidate" && !x.routine && !x.duplicate && !x.duplicateOf)
    .sort((a, b) => String(b.published).localeCompare(String(a.published)));
}
function displayLink(u) {
  const mic = u.mic || "";
  if (["XSTO", "XCSE", "XHEL"].includes(mic) || ["Stockholm", "Copenhagen", "Helsinki"].includes(u.venue)) return DISPLAY + ({ Stockholm: "XSTO", Copenhagen: "XCSE", Helsinki: "XHEL" }[u.venue] || mic);
  if (["XOSL", "XPAR", "XAMS", "XBRU", "XMIL", "XDUB", "XLIS"].includes(mic) || ["Oslo", "Paris", "Amsterdam", "Brussels", "Milan", "Irish"].includes(u.venue)) return DISPLAY + "euronext";
  if (u.venue === "London") return DISPLAY + "lseg";
  return DISPLAY + "coverage-expanded";
}
function spark(values) {
  const v = (values || []).filter((x) => num(x) !== null);
  if (v.length < 2) return "";
  const W = 320, H = 70, lo = Math.min(...v), hi = Math.max(...v), span = hi - lo || 1;
  const d = v.map((y, i) => `${i ? "L" : "M"}${(i / (v.length - 1) * W).toFixed(1)},${(H - 4 - (y - lo) / span * (H - 8)).toFixed(1)}`).join("");
  return `<svg class="cp-spark" viewBox="0 0 ${W} ${H}" preserveAspectRatio="none" role="img" aria-label="Last ${v.length} closes, from ${lo} to ${hi}"><path d="${d}L${W},${H}L0,${H}Z" class="a"/><path d="${d}" class="l"/></svg>`;
}

// ESEF annual figures, exactly as tagged in the filing.
const big = (v, ccy) => {
  const x = Number(v); if (!Number.isFinite(x)) return "–";
  const a = Math.abs(x), s = x < 0 ? "−" : "";
  const [n, u] = a >= 1e9 ? [a / 1e9, " bn"] : a >= 1e6 ? [a / 1e6, " m"] : a >= 1e3 ? [a / 1e3, " k"] : [a, ""];
  return `${s}${n.toLocaleString("en-GB", { maximumFractionDigits: n >= 100 ? 0 : 1 })}${u} ${ccy}`;
};
function fundCard(f) {
  if (!f) return "";
  const m = f.metrics, ccy = f.currency, end = new Date(f.periodEnd + "T00:00:00Z").toLocaleDateString("en-GB", { day: "numeric", month: "short", year: "numeric", timeZone: "UTC" });
  const net = m.parentNetIncome ?? m.netIncome, eq = m.parentEquity ?? m.equity;
  // Revenue as the company tagged it: the general element first, then the IFRS 15 and IFRS 17 ones.
  const [revLabel, rev] = m.revenue !== undefined ? ["Revenue", m.revenue] : m.revenueFromContracts !== undefined ? ["Revenue from customers", m.revenueFromContracts]
    : m.insuranceRevenue !== undefined ? ["Insurance revenue", m.insuranceRevenue] : ["Revenue", undefined];
  const rows = [[revLabel, rev], ["Operating profit", m.operatingIncome], [m.parentNetIncome ? "Net profit to shareholders" : "Net profit", net],
    ["Operating cash flow", m.operatingCashFlow], ["Total assets", m.assets], [m.parentEquity ? "Equity to shareholders" : "Equity", eq], ["Cash", m.cash]].filter(([, v]) => v !== undefined);
  const ratios = [];
  if (rev && Number(rev) > 0 && net !== undefined) ratios.push(["Net margin", (Number(net) / Number(rev) * 100).toFixed(1) + "%"]);
  if (m.assets && eq) ratios.push(["Equity ratio", (Number(eq) / Number(m.assets) * 100).toFixed(1) + "%"]);
  const src = f.filings[0];
  return `<div class="nk-card cp-fund"><div class="cp-fund-top"><p class="nk-label">Annual report · year to ${esc(end)}</p><span class="nk-chip">${esc(ccy)}</span></div>
    <dl class="cp-fund-grid">${rows.map(([k, v]) => `<div><dt>${esc(k)}</dt><dd>${esc(big(v, ccy))}</dd></div>`).join("")}${ratios.map(([k, v]) => `<div class="ratio"><dt>${esc(k)}</dt><dd>${esc(v)}</dd></div>`).join("")}</dl>
    <p class="nk-source">${f.kind === "sec"
      ? `As reported in the company's annual report to the SEC (US GAAP)${src?.published ? `, filed ${esc(src.published)}` : ""}. Net profit and equity are the shareholders' share. <a href="${esc(safeUrl(src?.url) || "#")}" target="_blank" rel="noopener noreferrer">The filing on SEC EDGAR ↗</a>`
      : `As tagged in the company's ESEF annual report (IFRS)${src?.published ? `, published ${esc(src.published)}` : ""}. Whether these are group totals is not independently verified. <a href="${esc(safeUrl(src?.url) || "#")}" target="_blank" rel="noopener noreferrer">The filing on filings.xbrl.org ↗</a>`}</p></div>`;
}

function renderList(all, news) {
  const counts = new Map();
  const cut = Date.now() - 7 * 864e5;
  for (const x of news) if (Date.parse(x.published) >= cut) counts.set(x.ticker, (counts.get(x.ticker) || 0) + 1);
  $("cp-lede").textContent = `${nf(all.length)} listed companies across ${nf(new Set(all.map((u) => u.venue)).size)} exchanges. ${nf(all.filter((u) => u.c).length)} are in the hourly scan with prices and signals; for the rest we keep identity, sector and news, and link to the exchange's own price display.`;
  const venues = [...new Set(all.map((u) => u.venue).filter(Boolean))].sort(), sectors = [...new Set(all.map((u) => u.sector).filter(Boolean))].sort();
  $("cp-view").innerHTML = `<form class="nw-filters" id="cp-filters" role="search" aria-label="Filter companies">
      <label class="nw-q"><span class="sw2-sr">Search companies</span><input type="search" id="cp-q" placeholder="Search a company, ticker or ISIN…" autocomplete="off"></label>
      <label><span>Exchange</span><select id="cp-venue"><option value="">All exchanges</option>${venues.map((v) => `<option>${esc(v)}</option>`).join("")}</select></label>
      <label><span>Sector</span><select id="cp-sector"><option value="">All sectors</option>${sectors.map((v) => `<option>${esc(v)}</option>`).join("")}</select></label>
      <label><span>Coverage</span><select id="cp-group"><option value="">All tracked</option><option value="scan">Hourly scan</option><option value="other">Other tracked listings</option><option value="news">With news this week</option><option value="fund">With annual report figures</option></select></label>
    </form>
    <p class="nw-count" id="cp-count"></p>
    <div class="cp-table-wrap"><table class="cp-table"><thead><tr><th>Company</th><th>Exchange</th><th>Sector</th><th class="n">Last move</th><th class="n">News 7d</th><th>Coverage</th></tr></thead><tbody id="cp-rows"></tbody></table></div>`;
  const draw = () => {
    const q = norm($("cp-q").value.trim()), v = $("cp-venue").value, s = $("cp-sector").value, g = $("cp-group").value;
    const rows = all.filter((u) => (!q || norm(u.name).includes(q) || norm(u.id).includes(q) || norm(u.isin).includes(q) || norm(u.symbol).includes(q))
      && (!v || u.venue === v) && (!s || u.sector === s)
      && (!g || (g === "scan" ? u.c : g === "other" ? !u.c : g === "fund" ? u.fund : counts.get(u.id))))
      .sort((a, b) => (counts.get(b.id) || 0) - (counts.get(a.id) || 0) || a.name.localeCompare(b.name));
    $("cp-count").textContent = `${nf(rows.length)} compan${rows.length === 1 ? "y" : "ies"}`;
    $("cp-rows").innerHTML = rows.slice(0, 600).map((u) => `<tr><td><a href="?id=${encodeURIComponent(u.id)}">${esc(u.name)}</a><span>${esc(u.c?.ticker || u.symbol || "")}</span></td><td>${esc(u.venue || "")}</td><td>${esc(u.sector || "")}</td>`
      + `<td class="n">${u.c && num(u.c.changePct) !== null ? `<b class="${u.c.changePct >= 0 ? "up" : "down"}">${esc(pct(u.c.changePct))}</b>` : u.ms ? `<span class="muted">close ${esc(day(u.ms.date))}</span>` : '<span class="muted">exchange display</span>'}</td>`
      + `<td class="n">${counts.get(u.id) ? nf(counts.get(u.id)) : '<span class="muted">0</span>'}</td><td><span class="nk-chip">${esc(GROUP[u.group] || "Tracked")}</span>${u.fund ? '<span class="nk-chip cp-fundchip">Annual figures</span>' : ""}</td></tr>`).join("");
  };
  for (const id of ["cp-q", "cp-venue", "cp-sector", "cp-group"]) $(id).addEventListener("input", draw);
  $("cp-filters").addEventListener("submit", (e) => e.preventDefault());
  const q = new URLSearchParams(location.search).get("q"); if (q) $("cp-q").value = q;
  draw();
}


// Derive visible tools from the exact loaded listing and retained public evidence.
// Coverage metadata is not a successful provider receipt. No private status is consumed here.
function localWatch(u,unlisted=false){
  if(unlisted)return '<p class="nk-source">Account following and coverage requests require authenticated customer permissions. This operating entity has no local listed-company watchlist action.</p>';
  return '<div class="cp-watch-action"><button type="button" id="cp-watch-local" class="nk-button nk-button--ghost" aria-pressed="false">Save to browser watchlist</button><p id="cp-watch-status" role="status" class="nk-source">Saved only in this browser. This is not an account follow, coverage request or company admission.</p></div>';
}
function bindLocalWatch(u){
 const b=$("cp-watch-local");if(!b)return;
 const draw=()=>{const saved=favorites.get().has(u.id);b.setAttribute("aria-pressed",String(saved));b.textContent=saved?"Remove from browser watchlist":"Save to browser watchlist";return saved;};
 draw();
 b.addEventListener("click",()=>{const prior=favorites.get().has(u.id);favorites.toggle(u.id);const saved=draw();$("cp-watch-status").textContent=saved===prior?"Browser storage did not save the change.":saved?"Saved in this browser only. No account or collector change.":"Removed from this browser watchlist only.";});
}
function researchCapabilities(u, mine=[], unlisted=false) {
  const c=u.c, validClose=x=>x&&num(x.close)!==null&&num(x.close)>0&&Boolean(day(x.date));
  const price=validClose(c)||validClose(u.ms);
  const history=validClose(c)&&Array.isArray(c.spark)&&c.spark.filter(x=>num(x)!==null).length>=2;
  const isVerifiedId=Boolean(u.id);
  const source=(flag, label="Coverage recorded — source review required")=>flag?label:"No approved observation loaded";
  const rows=[
    ["identity","Company identity",isVerifiedId?"Registry identity loaded":"Unavailable"],
    ["price","Dated price",unlisted?"Not applicable":price?"Dated price loaded":u.priceDate?"Coverage date recorded — price not loaded":"Unavailable"],
    ["historical_prices","Price history",unlisted?"Not applicable":history?"Retained price series loaded":source(u.licensedHistory,"History entitlement recorded — data not loaded")],
    ["news","News and filings",mine.length?"Retained news loaded":source(Number(u.newsRecords)>0)],
    ["financials","Financial statements",u.fund?"Retained financial report loaded":source(u.fundamentalsAvailable)],
    ["sector","Sector and category",u.sector?"Registry classification loaded":"Unclassified"],
    ["description","Business description",u.description?"Registry description loaded":"Not reported"],
    ["operating","Operating metrics",source(u.operatingMetricsAvailable)],
    ["issuer_identity","Canonical issuer linkage",u.entityId?"Canonical issuer reference recorded":"Independent linkage required"],
    ["corporate_actions","Corporate actions",unlisted?"Not applicable":"No approved observation loaded"],
    ["earnings_dividends","Earnings and dividends",unlisted?"Not applicable":"No approved observation loaded"],
    ["contracts_capacity","Contracts and capacity",u.commercial?.length?u.commercial.length+" issuer-disclosed relationship records loaded":"No verified company-specific observation loaded"],
    ["briefing","Research briefing","Review and publication approval required"]
  ];
  if(rows.length!==Object.keys(scopes).length||rows.some(([id])=>!Object.hasOwn(scopes,id)))throw Error("Capability contract drift");
  for(const r of rows)if(unlisted&&marketOnly.includes(r[0]))r[2]="Not applicable";
  const tools=[];
  if(u.commercial?.length)tools.push(["Issuer-disclosed relationships","#cp-commercial"]);
  tools.push(["Browser-local watchlist","workspace-v2.html"]);
  if(!unlisted&&validClose(c))tools.push(["Existing full research page","company.html?ticker="+encodeURIComponent(c.ticker||u.id)]);
  if(!unlisted&&mine.length)tools.push(["Retained news and filings","news-preview.html?company="+encodeURIComponent(u.id)]);
  if(unlisted)tools.push(["Unlisted company research","unlisted-v2.html?q="+encodeURIComponent(u.name)]);
  const sectorPage=({"Pharma & medtech":"medicine-v2.html","Healthcare services":"medicine-v2.html","Construction":"road-rail-v2.html","Aviation":"aviation-v2.html","Aviation & air freight":"aviation-v2.html"})[u.sector];
  if(sectorPage)tools.push(["Related sector research",sectorPage]);
  return `<section class="nk-card cp-research-capabilities" aria-labelledby="cp-research-h"><h2 id="cp-research-h">Research tools &amp; availability</h2><p class="nk-source">Available records and tools are derived from the loaded registry and retained evidence. Coverage, entitlement and review are not live refresh receipts.</p>${localWatch(u,unlisted)}${tools.length?`<div class="cp-tool-links">${tools.map(([label,url])=>`<a class="nk-button nk-button--ghost" href="${esc(url)}">${esc(label)} ↗</a>`).join("")}</div>`:""}<dl class="cp-capability-list">${rows.map(([id,label,status])=>`<div data-capability="${id}"><dt>${esc(label)}</dt><dd>${esc(status)}</dd></div>`).join("")}</dl></section>`;
}

function renderCompany(u, all, news) {
  document.title = `${u.name} (preview) | Nordl Stockwatch`;
  $("cp-label").innerHTML = `<a href="company-preview.html">Companies</a> · ${esc(u.venue || "")}`;
  $("cp-title").textContent = u.name;
  const c = u.c, mine = news.filter((x) => x.ticker === u.id);
  $("cp-lede").textContent = [u.sector, u.description].filter(Boolean).join(" · ") || "Tracked listing";
  const facts = [["Exchange", u.venue], ["Market code (MIC)", u.mic], ["Ticker", c?.ticker || u.symbol], ["ISIN", u.isin], ["FIGI", u.figi], ["Sector", u.sector], ["Coverage", GROUP[u.group] || "Tracked"], ["Currency", c?.currency]]
    .filter(([, v]) => v).map(([k, v]) => `<div><dt>${esc(k)}</dt><dd>${esc(v)}</dd></div>`).join("");
  const priceCard = c
    ? `<div class="nk-card cp-price"><p class="nk-label">Last close · ${esc(day(c.date))}</p><p class="nk-value">${esc(nf(c.close, 2))} <small>${esc(c.currency)}</small></p>
       <p class="cp-move ${c.changePct >= 0 ? "up" : "down"}">${esc(pct(c.changePct))}${num(c.excessSigma ?? c.sigma) !== null ? ` · ${esc(Math.abs(c.excessSigma ?? c.sigma).toFixed(1))}σ move` : ""}${num(c.rvol) !== null ? ` · volume ${esc(nf(c.rvol, 1))}× usual` : ""}</p>
       ${spark(c.spark)}<p class="nk-source">Last 30 closes from the hourly scan. <a href="company.html?ticker=${encodeURIComponent(c.ticker)}">Full research page →</a></p></div>`
    : u.ms ? `<div class="nk-card cp-price"><p class="nk-label">Last close · ${esc(day(u.ms.date))}</p><p class="nk-value">${esc(nf(u.ms.close, 2))} <small>${esc(u.ms.currency || "")}</small></p>${u.ms.previous ? `<p class="cp-move ${u.ms.close >= u.ms.previous.close ? "up" : "down"}">${esc(pct((u.ms.close / u.ms.previous.close - 1) * 100))} since ${esc(day(u.ms.previous.date))}</p>` : ""}<p class="nk-source">End-of-day close from Marketstack. This listing is refreshed about every 3–4 weeks (free plan), so the close can be weeks old. Not a live quote.</p><a class="cp-out" href="${esc(displayLink(u))}" target="_blank" rel="noopener noreferrer">Exchange price display ↗</a></div>`
    : u.priceStatus==="missing" ? `<div class="nk-card cp-price"><p class="nk-label">Price</p><p class="nk-meaning">No dated market price available. Historical backfill requires approved sources; no value inferred.</p></div>` : `<div class="nk-card cp-price"><p class="nk-label">Price</p><p class="nk-meaning">This listing is not in the hourly scan. Its delayed price is shown on the exchange's own display, which we may link to but not republish.</p>
       <a class="nk-button nk-button--ghost" href="${esc(displayLink(u))}" target="_blank" rel="noopener noreferrer">Exchange price display ↗</a>
       ${safeUrl(u.listingSource) ? `<a class="cp-out" href="${esc(u.listingSource)}" target="_blank" rel="noopener noreferrer">Listing on the exchange website ↗</a>` : ""}</div>`;
  const holds = [["Identity (exchange, ISIN, FIGI)", !!(u.isin || u.figi || u.mic)], ["Sector", !!u.sector], ["Daily price and signals", !!c], ["End-of-day close (Marketstack)", !!u.ms],
    ["News archive", mine.length > 0 || (u.newsRecords || 0) > 0], ["Annual report figures (ESEF or SEC)", !!(u.fund || u.fundamentalsAvailable)], ["Operating metrics", !!u.operatingMetricsAvailable]];
  const peers = all.filter((x) => x.id !== u.id && x.sector && x.sector === u.sector).sort((a, b) => (b.c ? 1 : 0) - (a.c ? 1 : 0) || a.name.localeCompare(b.name)).slice(0, 12);
  $("cp-view").innerHTML = `<div class="cp-grid">
      <div class="cp-main">
        ${priceCard}
        ${fundCard(u.fund)}
        ${researchCapabilities(u,mine)}
        ${evidenceSection(u.commercial||[])}
        <section class="cp-news" aria-labelledby="cp-news-h"><div class="sw2-head"><h2 id="cp-news-h">News and filings</h2><a class="sw2-more" href="news-preview.html?company=${encodeURIComponent(u.id)}">All news for ${esc(u.name)} →</a></div>
          <ul class="sw2-news cp-newslist">${mine.slice(0, 15).map((x) => {
            const link = safeUrl(x.url), text = x.english || x.headline, lang = x.english || !x.lang || x.lang === "en" ? "" : x.lang.toUpperCase();
            const cat = x.type === "disclosure" ? "Filing" : x.category && x.category !== "General" ? x.category.replace(" / results", "") : "";
            return `<li><a class="hl" href="${esc(link || "#")}" target="_blank" rel="noopener noreferrer">${esc(text)}</a><span class="meta">${cat ? `<span class="nk-chip">${esc(cat)}</span>` : ""}${lang ? `<span class="lang">${esc(lang)}</span>` : ""}${esc(x.publisher || "")} · ${esc(day(x.published))}</span></li>`;
          }).join("") || `<li class="sw2-empty">No news stored yet. ${c ? "" : "Listings outside the hourly scan are searched in rotation, about twice a day on weekdays."}</li>`}</ul></section>
      </div>
      <aside class="cp-side">
        <div class="nk-card"><p class="nk-label">Identity</p><dl class="cp-facts">${facts}</dl></div>
        <div class="nk-card"><p class="nk-label">Data we hold</p><ul class="cp-holds">${holds.map(([k, ok]) => `<li class="${ok ? "yes" : "no"}"><span aria-hidden="true">${ok ? "●" : "○"}</span>${esc(k)}<span class="sw2-sr">${ok ? " — yes" : " — not yet"}</span></li>`).join("")}</ul>
          <a class="sw2-more" href="data-products.html">Data products →</a></div>
        ${peers.length ? `<div class="nk-card"><p class="nk-label">Same sector</p><ul class="cp-peers">${peers.map((p) => `<li><a href="?id=${encodeURIComponent(p.id)}">${esc(p.name)}</a><span>${esc(p.venue || "")}</span></li>`).join("")}</ul></div>` : ""}
      </aside>
    </div>`;
  bindEvidence($("cp-commercial"),u.commercial||[]);
  bindLocalWatch(u);
}

async function main() {
  const id = new URLSearchParams(location.search).get("id");
  const now = new Date(), m = now.toISOString().slice(0, 7), pm = new Date(Date.UTC(now.getUTCFullYear(), now.getUTCMonth() - 1, 1)).toISOString().slice(0, 7);
  const want = { relationships: "data/company-relationships.json", unlisted: "data/company-registry-unlisted-v1.json", ms: "data/marketstack-closes-v1.json", fund: "data/fundamentals-esef-v1.json", sec: "data/fundamentals-sec-v1.json", signals: "data/signals.json", listing: "data/listing-coverage-v1.json", grid: "data/grid-listing-expansion-v1.json", news: "data/news-latest.json", newsU: "data/news-universe/latest.json" };
  if (id) Object.assign(want, { monthA: `data/news-store/${m}.json`, monthB: `data/news-universe/${m}.json`, prevA: `data/news-store/${pm}.json`, prevB: `data/news-universe/${pm}.json` });
  const keys = Object.keys(want), vals = await Promise.all(keys.map((k) => load(want[k])));
  const d = Object.fromEntries(keys.map((k, i) => [k, vals[i]]));
  const all = universe(d), news = newsRows(d);
  for(const u of all)u.commercial=companyEvidence(d.relationships,u.id);
  for (const r of d.ms?.rows || []) { const u = all.find((x) => x.id === r.listingId && !x.c); if (u) u.ms = r; }
  for (const f of d.sec?.companies || []) for (const id of f.listingIds) { const u = all.find((x) => x.id === id); if (u) u.fund = { ...f, kind: "sec" }; }
  for (const f of d.fund?.companies || []) for (const id of f.listingIds) { const u = all.find((x) => x.id === id); if (u && !u.fund) u.fund = f; }
  const f = $("cp-fresh"); if (d.signals?.generated) { f.dataset.fresh = "fresh"; f.lastElementChild.textContent = "Updated " + new Date(d.signals.generated).toLocaleString("en-GB", { day: "numeric", month: "short", hour: "2-digit", minute: "2-digit", timeZone: "UTC" }) + " UTC"; }
  const unlisted = id && d.unlisted?.records?.find(r=>r.id===id&&r.kind==="unlisted");
  if(unlisted){$("cp-title").textContent=unlisted.name;$("cp-lede").textContent=(unlisted.sector||"Unclassified")+" · unlisted operating entity";$("cp-view").innerHTML=`<section class="nk-card"><h2>Company research</h2><p>Standalone market price, price history, corporate actions and earnings/dividend calendar are not applicable to an unlisted entity.</p><p>Financial filings, news, operating metrics and contract evidence require independently authorized source coverage. No data inferred.</p><a href="unlisted-v2.html?q=${encodeURIComponent(unlisted.name)}">Unlisted company research ↗</a></section>${researchCapabilities({...unlisted,commercial:companyEvidence(d.relationships,unlisted.id)},[],true)}${evidenceSection(companyEvidence(d.relationships,unlisted.id))}`;bindEvidence($("cp-commercial"),companyEvidence(d.relationships,unlisted.id));return;}
  const u = id && all.find((x) => x.id === id || x.c?.ticker === id);
  if (id && !u) { $("cp-title").textContent = "Company not found"; $("cp-lede").innerHTML = `We do not track “${esc(id)}”. <a href="company-preview.html">See all companies</a>.`; return; }
  u ? renderCompany(u, all, news) : renderList(all, news);
}
const btn = document.querySelector(".sw2-menu"), drawer = $("sw2-drawer");
drawer.innerHTML = document.querySelector(".sw2-nav").innerHTML;
btn.addEventListener("click", () => { const open = drawer.hidden; drawer.hidden = !open; btn.setAttribute("aria-expanded", String(open)); });
main();
