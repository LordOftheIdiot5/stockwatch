import { annualReports, hasReportedRelease, reportedFigures, coverageRows, evidence, unlistedNews } from "./issuer-v1.js?v=data3404";
import { intelligence, connectionIndex, confirmed, ownershipSourcesReady } from "./company-intelligence.js?v=data3404";
import { arrivals } from "./company-arrivals.js";
import { loadAll, companyIndex, favorites, quoteLink, universe, eodNote, priorClose, closePair, quoteNumber, validSession } from "./common-v2.js?v=2h10";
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
const GROUP = { unlisted: "Unlisted", monitored: "Hourly scan", registry: "Exchange registry", target: "Research target", expansion: "Research expansion" };
async function load(path) { try { const r = await fetch(path, { cache: "no-cache" }); return r.ok ? await r.json() : null; } catch { return null; } }

function newsRows(d) {
  const rows = [], seen = new Set();
  for (const src of [unlistedNews(d), d.news?.items || [], d.newsU?.items || [], d.monthA?.items || [], d.monthB?.items || [], d.prevA?.items || [], d.prevB?.items || []])
    for (const x of src) {
      const key = JSON.stringify([x.ticker,x.url]);
      if (confirmed(x) && x.url && !seen.has(key) && x.identityTier!=="review_candidate" && !x.routine && !x.duplicate && !x.duplicateOf) {
        seen.add(key); rows.push(x);
      }
    }
  return rows.filter((x) => x.identityTier !== "review_candidate" && !x.routine && !x.duplicate && !x.duplicateOf)
    .sort((a, b) => String(b.published).localeCompare(String(a.published)));
}
function displayLink(u) {
  const mic = u.mic || "";
  // NASDAQ-PAUSED: the Nasdaq Nordic collector is paused (no observations), so
  // XSTO/XCSE/XHEL listings link to the combined coverage page instead.
  if (["XOSL", "XPAR", "XAMS", "XBRU", "XMIL", "XDUB", "XLIS"].includes(mic) || ["Oslo", "Paris", "Amsterdam", "Brussels", "Milan", "Irish"].includes(u.venue)) return DISPLAY + "euronext";
  if (u.venue === "London") return DISPLAY + "lseg";
  return DISPLAY + "coverage-expanded";
}
// The preview spark has no dates. A verified pair supports one interval only.
function sessionComparison(u,d) {
  const stamp=Date.parse(d.signals?.generated), counts=new Map();
  const eligible=x=>confirmed(x) && !x.restricted && !x.stale && !x.held && !x.privateOnly &&
    !x.blocked && !x.displayOnly && x.publicDisplay!==false && x.comparisonEligible!==false;
  if(u.ms){
    // Use only the selected end-of-day source's own nested prior, never
    // substitute a scan or combine different provider observations.
    const q=u.ms, prior=priorClose(q);
    const file={"Naver Finance":d.as,"TMX Money":d.ca,"Zagreb Stock Exchange":d.hr,
      NSE:d.ni,EODHD:d.no,Tiingo:d.us,Euronext:d.en,"Cboe Europe":d.cb,Marketstack:d.ms,
      "Share class":d.context}[q.src];
    if(!prior || !eligible(file) || !eligible(q) || !eligible(prior) || !eligible(u.issuer) ||
       q.listingId!==u.id || !u.issuer.listingIds.includes(u.id) || q.isin && u.isin && q.isin!==u.isin ||
       !(Date.parse(q.date)<=Date.parse(file.generated) && Date.parse(file.generated)<=Date.now()) ||
       !q.reference && file.rows?.filter(x=>x.listingId===u.id && x.date===q.date).length!==1 ||
       [q,prior].some(x=>x.sessionComplete===false || x.priceStatus!=null && x.priceStatus!=="reported"
         || x.volume!=null && !(num(x.volume)>0)) ||
       ["listingId","ticker","isin","mic","symbol","shareClass","source","src"].some(k=>prior[k]&&prior[k]!==q[k]) ||
       Date.now()-Date.parse(q.date)>7*864e5 || Date.parse(q.date)-Date.parse(prior.date)>7*864e5)return null;
    const change=(q.close/prior.close-1)*100;
    if(!Number.isFinite(change) || !q.reference && (num(q.changePct)===null || Math.abs(change-q.changePct)>.00501))return null;
    return {prev:prior,peers:null,change};
  }
  if(!u.c || !eligible(d.signals) || !(stamp<=Date.now()))return null;
  for(const row of d.signals.companies)counts.set(row.ticker,(counts.get(row.ticker)||0)+1);
  const pair=p=>{
    const c=p.c, prev=c && closePair(c);
    if(!prev || c.ticker!==p.id || c.listingId && c.listingId!==p.id || counts.get(p.id)!==1 || exitFor(p.issuer,p.id) ||
       !eligible(c) || !eligible(prev) || !eligible(p.issuer) || !eligible(p) || c.comparisonEligible!==true || c.thin!==false ||
       !Number.isFinite(c.volume) || c.volume<=0 ||
       ("volume" in prev && !(Number.isFinite(prev.volume)&&prev.volume>0)) ||
       Date.now()-Date.parse(c.date)>7*864e5 || Date.parse(c.date)-Date.parse(prev.date)>7*864e5 ||
       !p.issuer.listingIds.includes(p.id) || ["isin","mic"].some(k=>p[k]&&c[k]&&p[k]!==c[k]) ||
       !(Date.parse(c.date)<=Date.parse(c.priceObservedAt) && Date.parse(c.priceObservedAt)<=stamp))return null;
    return prev;
  };
  const c=u.c, prev=pair(u);
  if(!prev)return null;
  const matches=new Map();
  for(const p of d.securities){
    const other=p.c, id=p.issuer.id;
    if(!other || id===u.issuer.id || !c.sector || !c.exchange ||
       !["sector","exchange","currency","date"].every(k=>other[k]===c[k]) ||
       pair(p)?.date!==prev.date)continue;
    // Ambiguous issuers contribute neither class to the median.
    matches.set(id,matches.has(id)?null:p);
  }
  const peers=[...matches.values()].filter(Boolean).sort((a,b)=>a.c.changePct-b.c.changePct);
  return {prev,peers,change:c.changePct};
}

function priceComparison(c,comparison) {
  if(!comparison)return '<p class="nk-source">No verified two-close comparison for this listing.</p>';
  const {prev,change}=comparison;
  const point=record=>`<div><time datetime="${record.date}">${day(record.date)}</time>
      <svg viewBox="0 0 100 8" preserveAspectRatio="none" aria-hidden="true">
        <rect width="100" height="8" fill="var(--nk-line)"/>
        <rect width="${100*(record.close/Math.max(c.close,prev.close))}" height="8" fill="currentColor"/>
      </svg><b>${esc(quoteNumber(record.close))}</b></div>`;
  const volume=num(c.rvol)!==null && c.rvol>=0 ? ` · Volume ${nf(c.rvol,2)}× usual`:"";
  return `<p class="cp-move ${change>0?"up":change<0?"down":""}">${pct(change)}${volume}</p>
    <figure class="cp-pair"><figcaption class="nk-source">Two closes · ${esc(c.currency)} · bars start at zero</figcaption>
    ${point(prev)}${point(c)}</figure>`;
}

function peerPanel(c,comparison) {
  if(!comparison?.peers)return "";
  const {prev,peers}=comparison, n=peers.length;
  if(n<3)return '<section class="nk-card cp-relative"><h2>Sector comparison</h2><p class="nk-meaning">Fewer than three eligible peers on the same exchange across both dates.</p></section>';
  const median=(peers[Math.floor((n-1)/2)].c.changePct+peers[Math.floor(n/2)].c.changePct)/2;
  const difference=Math.round((c.changePct-median)*1e3)/1e3;
  const places=Number.isInteger(Math.round(median*1e3)/10)?2:3;
  const scale=Math.max(Math.abs(c.changePct),Math.abs(median))||1;
  const bar=(name,value)=>{
    const size=50*(Math.abs(value)/scale);
    return `<div class="cp-bar"><span>${esc(name)}</span><svg viewBox="0 0 100 12" preserveAspectRatio="none" aria-hidden="true">
      <rect x="${value<0?50-size:50}" y="2" width="${size}" height="8" fill="currentColor"/>
      <path d="M50 0v12" stroke="var(--nk-text)" stroke-width="1" vector-effect="non-scaling-stroke"/>
    </svg><b>${pct(value,places)}</b></div>`;
  };
  return `<section class="nk-card cp-relative"><p class="nk-label">Sector comparison · ${esc(c.exchange)}</p>
    <h2>${difference===0?"In line with the median":nf(Math.abs(difference),places)+" percentage points "+(difference>0?"above":"below")+" the median"}</h2>
    <p class="nk-source">${day(prev.date)} to ${day(c.date)} · ${esc(c.sector)} · ${esc(c.currency)}</p>
    ${bar(c.ticker,c.changePct)}${bar("Peer median",median)}
    <details><summary>View ${n} peers</summary>
      <ul class="cp-peers">${peers.map(p=>`<li><a href="?id=${encodeURIComponent(p.id)}">${esc(p.name)}</a><span>${pct(p.c.changePct)}</span></li>`).join("")}</ul>
      <p class="nk-source">Stockwatch scan · one eligible listing per other company with matching dates, exchange, sector and currency.</p>
    </details></section>`;
}

function issuerDisclosure(x) {
  if(!confirmed(x) || x.type!=="disclosure" || x.identityTier!=="issuer_verified" || x.dateType==="offer deadline" ||
     typeof x.published!=="string" || !validSession(x.published.slice(0,10)) || !(Date.parse(x.published)<=Date.now()))return false;
  const url=safeUrl(x.url);
  try {
    const source=new URL(url);
    return source.protocol==="https:" && !source.username && !source.password;
  }catch{return false;}
}

// ESEF annual figures, exactly as tagged in the filing.
const big = (v, ccy) => {
  const x = Number(v); if (!Number.isFinite(x)) return "–";
  const a = Math.abs(x), s = x < 0 ? "−" : "";
  const [n, u] = a >= 1e9 ? [a / 1e9, " bn"] : a >= 1e6 ? [a / 1e6, " m"] : a >= 1e3 ? [a / 1e3, " k"] : [a, ""];
  return `${s}${n.toLocaleString("en-GB", { maximumFractionDigits: n >= 100 ? 0 : 1 })}${u} ${ccy}`;
};
function reportedCard(report){
  if(!report)return "";
  const rows=report.metrics.map(({label,value,unit})=>{
    const amount=value===null?"Unavailable":value.toLocaleString("en-US",{maximumSignificantDigits:17});
    return `<div><dt>${esc(label)}</dt><dd>${esc(amount)} ${esc(unit)}</dd></div>`;
  }).join("");
  return `<section id="cp-reported" class="nk-card cp-fund" aria-label="Reported figures" style="overflow-wrap:anywhere">
    <p class="nk-label">Reported figures</p>
    <p>${esc(report.period)} · Ended ${esc(report.end)}</p>
    <p class="nk-source">${esc(report.scope)}</p>
    <dl class="cp-fund-grid">${rows}</dl>
    ${report.note?`<p class="nk-source">${esc(report.note)}</p>`:""}
    <p class="nk-source"><a href="${esc(report.url)}" target="_blank" rel="noopener noreferrer">${esc(report.source)} ↗</a>
      · Published ${esc(report.published??"unknown")}</p>
  </section>`;
}

function europeanReport(f) {
  const fields = [
    ["revenue","Revenue"],["revenueFromContracts","Revenue from customer contracts"],
    ["insuranceRevenue","Insurance revenue"],["operatingIncome","Operating profit"],
    ["netIncome","Net profit · total"],["parentNetIncome","Net profit · parent shareholders"],
    ["operatingCashFlow","Operating cash flow"],["ppePurchases","Property and equipment purchases"],
    ["assets","Total assets"],["liabilities","Total liabilities"],["equity","Equity · total"],
    ["parentEquity","Equity · parent shareholders"],["cash","Cash"]
  ];
  const rows = fields.filter(([key])=>f.metrics[key]!==undefined).map(([key,label])=>
    `<div><dt>${label}</dt><dd>${esc(big(f.metrics[key],f.currency))}</dd></div>`).join("");
  const ratios = (f.ratios??[]).map(({label,percent})=>
    `<div><dt>${esc(label)}</dt><dd>${percent.toLocaleString("en-US",{maximumFractionDigits:2})}%</dd></div>`).join("");
  const sources = f.filings.map((src,i)=>`<li>
    <a href="${esc(src.url)}" target="_blank" rel="noopener noreferrer">ESEF filing ${i+1} ↗</a>
    · Published ${esc(src.published??"unknown")} · Available ${esc(src.available)}</li>`).join("");
  return `<div id="cp-annual" class="nk-card cp-fund" style="overflow-wrap:anywhere">
    <div class="cp-fund-top"><p class="nk-label">Annual report · IFRS</p><span class="nk-chip">${esc(f.currency)}</span></div>
    <p>${f.periodStart} to ${f.periodEnd}</p>
    <p class="nk-source">Figures as tagged in the annual report. Consolidation is unverified. Parent amounts refer to shareholders of the parent.</p>
    <dl class="cp-fund-grid">${rows}</dl>
    ${ratios?`<section aria-label="Calculated ratios"><p class="nk-label">Calculated from this annual report</p>
      <dl class="cp-fund-grid">${ratios}</dl></section>`:""}
    <p class="nk-source">LEI ${f.issuerLei} · The listing match uses ISIN, market and FIGI. It has not been manually reviewed.</p>
    <ul class="nk-source">${sources}</ul></div>`;
}
function fundCard(f) {
  if(f?.kind==="esef")return europeanReport(f);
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
  return `<div id="cp-annual" class="nk-card cp-fund"><div class="cp-fund-top"><p class="nk-label">Annual report · year to ${esc(end)}</p><span class="nk-chip">${esc(ccy)}</span></div>
    <dl class="cp-fund-grid">${rows.map(([k, v]) => `<div><dt>${esc(k)}</dt><dd>${esc(big(v, ccy))}</dd></div>`).join("")}${ratios.map(([k, v]) => `<div class="ratio"><dt>${esc(k)}</dt><dd>${esc(v)}</dd></div>`).join("")}</dl>
    <p class="nk-source">As reported in the company's annual report to the SEC (US GAAP), filed ${esc(src.published)}. Net profit and equity are the shareholders' share. <a href="${esc(src.url)}" target="_blank" rel="noopener noreferrer">The filing on SEC EDGAR ↗</a></p></div>`;
}

// A delisting ends a venue relationship, not the issuer's research history.
function validEvents(projection){
  if(projection.listingEventsVersion!==1)return false;
  const dayOK=v=>typeof v==="string"&&/^\d{4}-\d{2}-\d{2}$/.test(v)&&Number.isFinite(Date.parse(v))&&new Date(v).toISOString().slice(0,10)===v;
  const seen=new Set();
  for(const issuer of projection.companies){
    if(issuer.listingEvents===undefined)continue;
    if(!Array.isArray(issuer.listingEvents))return false;
    for(const e of issuer.listingEvents){
      if(e?.status!=="delisted"||!issuer.listingIds.includes(e.listingId)||seen.has(e.listingId)||
         e.mic!=="XOSL"||!e.listingId.startsWith("registry:XOSL:")||
         !dayOK(e.lastTradingDay)||!dayOK(e.effective)||e.lastTradingDay>=e.effective||
         typeof e.source!=="string"||!/^https:\/\/newsweb\.oslobors\.no\/message\/\d+$/.test(e.source))return false;
      seen.add(e.listingId);
    }
  }
  return seen.size>0;
}
const exitFor=(issuer,id)=>issuer.listingEvents?.find(e=>e.listingId===id&&Date.parse(e.effective)<=Date.now());
const endedIssuer=u=>u.issuer.listingIds.length>0&&u.issuer.listingIds.every(id=>exitFor(u.issuer,id));
function shareName(security){
  const symbol=security.c?.ticker||security.symbol||(/^(ref|grid):/.test(security.id)?security.id.split(":").at(-1):!security.id.includes(":")?security.id:"");
  const name=security.name||"";
  const tag=/(?:^|[ -])([ABCR])(?:\.\w+| SHS| SHARES)?$/i.exec(symbol)||/(?:[- ](?:CLASS )?)([ABCR])(?: SHS| SHARES)?$/i.exec(name);
  if(/ — preferred$/i.test(name))return "Preferred · "+(symbol||name);
  if(tag)return "Class "+tag[1].toUpperCase()+(symbol?" · "+symbol:"");
  return symbol||name||security.id;
}
function renderList(all, news, d) {
  const added=arrivals(d);
  let mode=new URLSearchParams(location.search).get("view")==="new"?"new":"all";
  const counts = new Map();
  const cut = Date.now() - 7 * 864e5;
  for (const x of news) if (Date.parse(x.published) >= cut) counts.set(x.ticker, (counts.get(x.ticker) || 0) + 1);
  const unlisted=all.filter(u=>u.kind==="unlisted").length, ended=all.filter(endedIssuer).length;
  const listed=all.length-unlisted-ended;
  $("cp-lede").textContent = nf(all.length)+" companies · "+nf(listed)+" listed · "+nf(unlisted)+" unlisted"+(ended?" · "+nf(ended)+" delisted":"")+". Share classes are grouped under one company. Select a company to compare, save or explore its sources.";
  const connected=all.filter(u=>d.network.get(u.id).length).length;
  const venues = [...new Set(all.map((u) => u.venue).filter(Boolean))].sort(), sectors = [...new Set(all.map((u) => u.sector).filter(Boolean))].sort();
  $("cp-view").innerHTML = `<div class="cp-actions" id="cp-lists">
    <button class="nk-button" data-view="all">All companies · ${all.length}</button>
    <button class="nk-button" data-view="new">New companies · ${added?.size??"—"}</button>
    <button class="nk-button" data-view="saved">My watchlist</button>
    <a href="stocks-v2.html">Stocks &amp; sectors</a>
    </div><p class="nk-source">New companies stay here for 30 days and remain in All companies. Stars save on this browser.</p>
    <form class="nw-filters" id="cp-filters" role="search" aria-label="Filter companies">
      <label class="nw-q"><span class="sw2-sr">Search companies</span><input type="search" id="cp-q" placeholder="Search a company, ticker or ISIN…" autocomplete="off"></label>
      <label><span>Exchange</span><select id="cp-venue"><option value="">All exchanges</option>${venues.map((v) => `<option>${esc(v)}</option>`).join("")}</select></label>
      <label><span>Sector</span><select id="cp-sector"><option value="">All sectors</option>${sectors.map((v) => `<option>${esc(v)}</option>`).join("")}</select></label>
      <label><span>Coverage</span><select id="cp-group"><option value="">All tracked</option><option value="scan">Hourly scan</option><option value="other">Other tracked listings</option><option value="news">With news this week</option><option value="fund">With annual report figures</option>
        <option value="connected">Documented connections · ${connected}</option>
        ${d.completeNetwork?'<option value="open">No documented connection yet · '+(all.length-connected)+'</option>':''}</select></label>
    </form>
    <p class="nw-count" id="cp-count"></p>
    ${!d.completeNetwork?'<p class="nk-source">Some relationship sources are unavailable. Connection totals are partial.</p>':''}
    <div class="cp-table-wrap"><table class="cp-table"><thead><tr><th>Company</th><th>Exchange</th><th>Sector</th><th class="n">Last move</th><th class="n">News 7d</th><th>Coverage</th></tr></thead><tbody id="cp-rows"></tbody></table></div>`;
  const draw = () => {
    const q = norm($("cp-q").value.trim()), v = $("cp-venue").value, s = $("cp-sector").value, g = $("cp-group").value;
    const saved=favorites.get();
    const watched=u=>saved.has(u.id)||u.issuer.listingIds.some(id=>saved.has(id));
    for(const b of $("cp-lists").querySelectorAll("button"))b.setAttribute("aria-pressed",String(mode===b.dataset.view));
    const rows = all.filter((u) => (mode==="all"||(mode==="new"?added?.has(u.id):watched(u))) && (!q || norm(u.name).includes(q) || norm(u.id).includes(q) || norm(u.isin).includes(q) || norm(u.symbol).includes(q) || norm(u.issuer?.aliases.join(" ")).includes(q) || norm(u.issuer?.listingIds.join(" ")).includes(q))
      && (!v || u.venue === v) && (!s || u.sector === s)
      && (!g || (g === "connected" ? d.network.get(u.id).length : g === "open" ? !d.network.get(u.id).length : g === "scan" ? u.c : g === "other" ? !u.c && u.kind!=="unlisted" : g === "fund" ? u.fund||u.reportClass : counts.get(u.id))))
      .sort((a, b) => (mode==="new"?added.get(b.id)-added.get(a.id):0) || a.name.localeCompare(b.name));
    $("cp-count").textContent = mode==="new"&&!added?"Addition dates unavailable. Reload to try again.":`${nf(rows.length)} compan${rows.length === 1 ? "y" : "ies"}`;
    $("cp-rows").innerHTML = rows.map((u) => `<tr><td><button class="cp-star" data-follow="${esc(u.id)}" aria-label="Watch ${esc(u.name)}" aria-pressed="${watched(u)}">${watched(u)?"★":"☆"}</button>
      <a href="?id=${encodeURIComponent(u.id)}">${esc(u.name)}</a>${added?.has(u.id)?`<span class="cp-added">New · ${esc(day(new Date(added.get(u.id)).toISOString()))}</span>`:""}<span>${esc(u.c?.ticker || u.symbol || "")}</span>
      <a class="cp-map-link" href="?id=${encodeURIComponent(u.id)}#intelligence-map" aria-label="Intelligence map for ${esc(u.name)}">Map${d.network.get(u.id).length?' · '+d.network.get(u.id).length+' disclosures':''} ↗</a></td><td>${esc(u.venue || "")}</td><td>${esc(u.sector || "")}</td>`
      + `<td class="n">${endedIssuer(u) ? "Delisted" : u.c && num(u.c.changePct) !== null ? `<b class="${u.c.changePct >= 0 ? "up" : "down"}">${esc(pct(u.c.changePct))}</b>` : u.ms ? `<span class="muted">${u.ms.reference ? "price" : "close"} ${esc(day(u.ms.date))}</span>` : u.kind==="unlisted" ? '<span class="muted">N/A</span>' : '<span class="muted">unavailable</span>' }</td>`
      + `<td class="n">${counts.get(u.id) ? nf(counts.get(u.id)) : '<span class="muted">0</span>'}</td><td><span class="nk-chip">${esc(GROUP[u.group] || "Tracked")}</span>${u.fund ? '<span class="nk-chip cp-fundchip">Annual figures</span>' : u.reportClass ? '<span class="nk-chip cp-fundchip">Report on another class</span>' : ""}</td></tr>`).join("");
  };
  $("cp-lists").onclick=e=>{
    if(!e.target.dataset.view)return;
    mode=e.target.dataset.view;
    $("cp-filters").reset();
    const url=new URL(location.href);url.search="";
    if(mode==="new")url.searchParams.set("view","new");else url.searchParams.delete("view");
    history.replaceState(null,"",url);draw();
  };
  $("cp-rows").onclick=e=>{
    const button=e.target.closest("[data-follow]");if(!button)return;
    const id=button.dataset.follow;
    const row=all.find(u=>u.id===id);
    const saved=favorites.get();
    const keys=(row.issuer.listingIds.length?row.issuer.listingIds:[id]).filter(k=>saved.has(k));
    if(keys.length)keys.forEach(k=>favorites.toggle(k));else favorites.toggle(id);
    draw();
    ($("cp-rows").querySelector('[data-follow="'+CSS.escape(id)+'"]')||$("cp-lists").querySelector('[aria-pressed=true]')).focus({preventScroll:true});
  };
  for (const id of ["cp-q", "cp-venue", "cp-sector", "cp-group"]) $(id).addEventListener("input", draw);
  $("cp-filters").addEventListener("submit", (e) => e.preventDefault());
  const params=new URLSearchParams(location.search);
  $("cp-q").value=params.get("q")||"";
  for(const key of ["venue","sector"])if(params.has(key)){
    const input=$("cp-"+key);
    input.value=params.get(key);
    if(input.selectedIndex===-1)input.selectedIndex=0;
  }
  draw();
}

function investorContext(u) {
  const host = $("cp-investor-context"), map = $("cp-investor-map");
  map.href = "intelligence-map/?company=" + encodeURIComponent(u.id);
  import("./investors-v1.mjs?v=invest4").then(({showInvestorDirectory}) =>
    showInvestorDirectory(host,"id",[u.id],id => { map.href += "&investor=" + id; })
  ).catch(() => { host.textContent = "Holdings unpublished. Investor directory unavailable."; });
}

function renderCompany(u, all, news, d) {
  const unlisted=u.kind==="unlisted", extra=evidence(u,d);
  const related=u.issuer?.listingIds || [u.id];
  const exit=exitFor(u.issuer,u.id);
  const label=exit?"Delisted from Oslo":unlisted?"Unlisted":"Listed";
  const shares=new Map(d.securities.map(x=>[x.id,x]));
  const newsHref=unlisted?"unlisted-v2.html?company="+encodeURIComponent(u.id.slice(9)):"news-preview.html?company="+encodeURIComponent(u.id);
  const actions=`<nav class="cp-actions" aria-label="Company tools">
    <button class="nk-button" id="cp-save" type="button"></button>
    <a class="sw2-more" href="#company-brief">Company brief</a>
    ${u.fund?'<a class="sw2-more" href="#cp-annual">Annual figures</a>':""}
    <a class="sw2-more" href="#intelligence-map">Connections</a> <a class="sw2-more" href="#cp-ownership">Ownership</a>
    <a class="sw2-more" href="#cp-investors">Investors</a>
    <a class="sw2-more" href="workspace-v2.html">My watchlist</a>
    <a class="sw2-more" href="terminal-v2.html?tab=co&amp;c=${encodeURIComponent(u.id)}">Compare</a>
    <a class="sw2-more" href="briefings-v2.html">Briefings</a>
    ${related.length>1 ? "Share classes "+related.map(t=>`<a href="?id=${encodeURIComponent(t)}" ${t===u.id?'aria-current="page"':""}>${esc(shareName(shares.get(t)||{id:t}))}</a>`).join(" ") : ""}
    </nav>`;
  const credit=unlisted&&u.issuer?.country==="JP"&&u.issuer?.members?.length
    ? '<p class="nk-source">Listing status adapted by Nordl from <a href="https://disclosure2dl.edinet-fsa.go.jp/searchdocument/codelist/Edinetcode.zip">Japan FSA EDINET</a> · <a href="https://www.digital.go.jp/en/resources/open_data/public_data_license_v1.0">PDL 1.0</a></p>' : "";
  const periods=Object.entries(extra.periods||{}).reverse();
  const archive=`<div id="cp-history" class="nk-card"><p class="nk-label">Company reference history</p><p class="nk-source">Reviewed and named references${related.length>1?" across share classes":""}. Named mentions may require verification.</p>
    <div class="cp-actions">${periods.map(([m,n])=>`<a class="sw2-more" href="${newsHref}&amp;month=${esc(m)}&amp;issuer=1">${esc(m)} · ${nf(n)}</a>`).join("") || (extra.periods?"No retained references yet.":"History index unavailable.")}</div></div>`;
  const factsList=[...extra.ops,...extra.events.map(r=>({date:r.date,title:r.title||r.type,url:r.sourceUrl}))].filter(r=>safeUrl(r.url));
  const research=`<div class="nk-card"><p class="nk-label">Operations and events</p><ul class="cp-peers">${factsList.map(r=>`<li><a href="${esc(r.url)}" rel="noopener noreferrer" target="_blank">${esc(r.title)} ↗</a><span>${esc(r.date)}</span></li>`).join("") || "<li>No source-linked observations available.</li>"}</ul>
    </div>`;
  document.title = `${u.name} (preview) | Nordl Stockwatch`;
  $("cp-label").innerHTML = `<a href="company-preview.html">Companies</a> · ${esc(u.venue || "")}`;
  $("cp-title").textContent = u.name;
  const seen=new Set(), c=u.c, mine=news.filter(x=>{
    if((x.ticker!==u.id && !related.includes(x.ticker)) || seen.has(x.url))return false;
    seen.add(x.url);return true;
  });
  $("cp-lede").textContent = [label, related.length>1?shareName(u):null, u.sector, u.description].filter(Boolean).join(" · ") || (unlisted?"Unlisted company":"Tracked listing");
  const facts = [["Status", label],["Country",u.issuer?.country],["Exchange", unlisted?null:u.venue], ["Market code (MIC)", u.mic], ["Ticker", c?.ticker || u.symbol], ["ISIN", u.isin], ["FIGI", u.figi], ["Sector", u.sector], ["Coverage", GROUP[u.group] || "Tracked"], ["Currency", c?.currency]]
    .filter(([, v]) => v).map(([k, v]) => `<div><dt>${esc(k)}</dt><dd>${esc(v)}</dd></div>`).join("");
  const comparison=exit || unlisted ? null : sessionComparison(u,d);
  const priceCard = exit ? `<div id="cp-price-detail" class="nk-card cp-price">
      <p class="nk-label">Delisted from Oslo Børs</p>
      <p class="nk-meaning">Trading ended on ${esc(day(exit.lastTradingDay))}. The delisting took effect on ${esc(day(exit.effective))}. Company research and earlier reports remain available.</p>
      <a class="sw2-more" href="${esc(exit.source)}" target="_blank" rel="noopener noreferrer">Oslo Børs delisting notice ↗</a></div>` : unlisted ? '<div id="cp-price-detail" class="nk-card cp-price"><p class="nk-label">Unlisted company</p><p class="nk-meaning">Exchange prices and trading history do not apply. Follow issuer reports and listing developments below.</p></div>' : c
    ? `<div id="cp-price-detail" class="nk-card cp-price"><p class="nk-label">${c.priceStatus === "retained" ? "Retained price" : c.stale || Date.now()-Date.parse(c.date)>7*864e5 ? "Earlier observation" : c.sessionComplete ? "Close" : "Session snapshot"} · ${esc(day(c.date))}</p><p class="nk-value">${esc(quoteNumber(c.close))} <small>${esc(c.currency)}</small></p>
       ${priceComparison(c,comparison)}
       <p class="nk-source">Stockwatch scan · ${esc(c.exchange)} · ${esc(c.ticker)}. <a href="company.html?ticker=${encodeURIComponent(c.ticker)}">Full research page →</a></p></div>`
    : u.ms ? `<div id="cp-price-detail" class="nk-card cp-price"><p class="nk-label">${u.ms.priceStatus === "retained" ? "Retained price" : u.ms.reference ? "Price observation" : "Dated close"} · ${esc(day(u.ms.date))}</p><p class="nk-value">${esc(quoteNumber(u.ms.close))} <small>${esc(u.ms.currency || "")}</small></p>
       ${priceComparison(u.ms,comparison)}
       <p class="nk-source">${esc(eodNote(u.ms))}</p><a class="cp-out" href="${esc(displayLink(u))}" target="_blank" rel="noopener noreferrer">Exchange price display ↗</a></div>`
    : `<div id="cp-price-detail" class="nk-card cp-price"><p class="nk-label">Price</p><p class="nk-meaning">No eligible price is available here. ${quoteLink(u) ? `<a href="${esc(quoteLink(u))}" rel="noopener noreferrer" target="_blank">View ${esc(u.quoteSymbol)} on Yahoo Finance ↗</a>` : ""}</p>
       <a class="nk-button nk-button--ghost" href="${esc(displayLink(u))}" target="_blank" rel="noopener noreferrer">Exchange price display ↗</a>
       ${safeUrl(u.listingSource) ? `<a class="cp-out" href="${esc(u.listingSource)}" target="_blank" rel="noopener noreferrer">Listing on the exchange website ↗</a>` : ""}</div>`;
  const holds=coverageRows(u,mine,extra);
  // CE09: industry exposure to benchmark economics (mapping only; values live on the Energy page).
  const econId=[u.issuer?.id,u.id].find(k=>k&&d.econ?.companies?.[k]), econ=econId&&d.econ.companies[econId];
  const econCard=econ?`<div class="nk-card cp-econ"><p class="nk-label">Industrial economics exposure</p>${econ.segments.length?econ.segments.map(x=>`<p class="nk-source">${esc(x.segment)}</p><p class="nk-meaning">${esc(x.label)}${x.status==="blocked"?" · waiting for data":""}</p>`).join(""):`<p class="nk-meaning">${esc(econ.gaps.join(" ")||"No benchmark model yet.")}</p>`}
    <p class="nk-source">${esc(d.econ.notice)}</p>${econ.segments.some(x=>x.status!=="blocked")?`<a class="sw2-more" href="${esc(d.econ.energy_link.replace("{id}",encodeURIComponent(econId)))}">Benchmark economics on Energy →</a>`:""}</div>`:"";
  const {brief,map,highlight}=intelligence(u,all,d,extra,mine);
  $("cp-view").innerHTML = `<div class="cp-opening">${priceCard}${peerPanel(c,comparison)}${highlight}</div>${actions}<div class="cp-grid">
      <div class="cp-main">
        ${brief}
        ${map}
        <section id="cp-investors" class="nk-card" aria-label="Investor directory" tabindex="-1" style="scroll-margin-top:100px">
          <p class="nk-label">Investor directory</p>
          <p class="nk-source" id="cp-investor-context">Holdings unpublished.</p>
          <a class="sw2-more" id="cp-investor-map">View this company on the map →</a>
        </section>
        ${fundCard(u.fund)}
        ${reportedCard(u.reported)}
        ${u.reportClass?`<div id="cp-annual-status" class="nk-card"><p class="nk-label">Annual report on another share class</p>
          <a class="sw2-more" href="?id=${encodeURIComponent(u.reportClass)}#cp-annual">View report for ${esc(shareName(shares.get(u.reportClass)))} ↗</a></div>`:""}
        ${!u.reportClass&&!u.fund&&location.hash==="#cp-annual"?`<div id="cp-annual-status" class="nk-card">
          <p class="nk-label">Annual figures unavailable</p>
          <p class="nk-source">No eligible annual figures are available here for ${esc(u.name)}. Check the original filings for other disclosures.</p></div>`:""}
        <section id="cp-filings" class="nk-card" aria-label="SEC financial history"><p class="nk-label">US filings · financial history</p></section>
        <section class="cp-news" aria-labelledby="cp-news-h"><div class="sw2-head"><h2 id="cp-news-h">News and filings</h2><a class="sw2-more" href="${newsHref}">All news for ${esc(u.name)} →</a></div>
        <p class="nk-source">Issuer disclosures and named references are separate. Publication dates alone cannot explain a price move.</p>
          <ul class="sw2-news cp-newslist">${mine.slice(0, 15).map((x) => {
            const link = safeUrl(x.url), text = x.english || x.headline, lang = x.english || !x.lang || x.lang === "en" ? "" : x.lang.toUpperCase();
            const direct=issuerDisclosure(x);
            const cat = direct ? "Issuer disclosure" : x.identityTier==="named_reference" ? "Named reference" :
              x.identityTier==="reviewed" ? "Reviewed reference" : "News";
            return `<li><a class="hl" href="${esc(link || "#")}" target="_blank" rel="noopener noreferrer">${esc(text)}</a><span class="meta">${cat ? `<span class="nk-chip">${esc(cat)}</span>` : ""}${lang ? `<span class="lang">${esc(lang)}</span>` : ""}${esc(x.publisher || "")} · ${esc(day(x.published))}</span></li>`;
          }).join("") || `<li class="sw2-empty">No recent eligible news in the loaded sources.</li>`}</ul></section>
        ${archive}${research}
      </div>
      <aside class="cp-side">
        <div class="nk-card"><p class="nk-label">Identity</p><dl class="cp-facts">${facts}</dl>${credit}</div>
        ${econCard}
        <div class="nk-card"><p class="nk-label">Research coverage</p><p class="nk-source">● Available here · ○ Unavailable · N/A Does not apply</p><ul class="cp-holds">${holds.map(([k, ok]) => `<li data-capability="${esc(k)}" class="${ok ? "yes" : "no"}"><span aria-hidden="true">${ok===null ? "N/A" : ok ? "●" : "○"}</span>${esc(k)}<span class="sw2-sr">${ok===null?" — not applicable":ok ? " — yes" : " — unavailable"}</span></li>`).join("")}</ul>
          ${unlisted?"":`<p class="nk-source" id="cp-series">${extra.priceSeries?`${extra.priceSeries.observations} dated prices · ${extra.priceSeries.first} to ${extra.priceSeries.last} · ${esc(extra.priceSeries.currency)} · ${esc(extra.priceSeries.adjustmentBasis.replaceAll("_"," "))} · ${esc(extra.priceSeries.source)}`:"No verified price series for this listing. Previous closes and chart previews are separate comparisons."}</p>`}
          <a class="sw2-more" href="data-products.html">Data products →</a></div>
      </aside>
    </div>`;
  investorContext(u);
  const quote=c||u.ms;
  const briefLink=$("company-brief").querySelector('a[href="#cp-price-detail"]');
  if(briefLink && quote)briefLink.textContent=quoteNumber(quote.close)+" "+quote.currency+" · Price details";
  const update=$("cp-view").querySelector(".cp-spot h2 a");
  const release=update && mine.find(x=>x.url===update.getAttribute("href") && issuerDisclosure(x));
  if(release){
    const note=document.createElement("p");
    note.className="nk-source";
    note.textContent=["Issuer disclosure",release.publisher,comparison && release.published.slice(0,10)>quote.date
      ? "Published after the closing date." : comparison?"Timing alone cannot explain a price move.":""].filter(Boolean).join(" · ");
    update.closest("div").append(note);
  }
  const historyHost=$("cp-filings"), reader=globalThis.NordlFinancialHistory;
  const meta=reader?.resolveIssuer?.(d.secHistory,u.issuer,u.id,d.sec?.companies);
  if(meta)reader.mount(historyHost,meta);
  else historyHost.append("No verified US filing history for this listing. Other reports may be available.");
  const button=$("cp-save");
  const refresh=()=>{
    const saved=favorites.get().has(u.id);
    button.setAttribute("aria-pressed",String(saved));
    button.textContent=saved?"★ Saved to watchlist":"☆ Save to watchlist";
  };
  button.onclick=()=>{favorites.toggle(u.id);refresh()};refresh();
  // The initial fragment resolves before the evidence feeds finish loading.
  const annual = $("cp-annual") || $("cp-annual-status");
  if(annual){
    annual.tabIndex=-1;
    annual.setAttribute("role","region");
    annual.setAttribute("aria-label","Annual report coverage for "+u.name);
    const back=document.createElement("a");
    back.className="sw2-more";
    back.href="intelligence-map/?company="+encodeURIComponent(u.issuer.id);
    back.textContent="Open company on the intelligence map →";
    annual.after(back);
  }
  if(location.hash==="#cp-annual" && annual){
    annual.focus({preventScroll:true});
    annual.scrollIntoView({block:"start",behavior:"instant"});
  }else if(["#intelligence-map","#company-brief","#cp-ownership","#cp-investors"].includes(location.hash)){
    const section=$(location.hash.slice(1));
    section.focus({preventScroll:true});
    section.scrollIntoView({block:"start",behavior:"instant"});
  }
}

async function main() {
  const id = new URLSearchParams(location.search).get("id");
  const now = new Date(), m = now.toISOString().slice(0, 7), pm = new Date(Date.UTC(now.getUTCFullYear(), now.getUTCMonth() - 1, 1)).toISOString().slice(0, 7);
  const want = { cards:"data/unlisted-news-reviewed-n41.json",unlisted:"data/unlisted-news-latest-n41.json", context: "data/context.json", ms: "data/marketstack-closes-v1.json", en: "data/euronext-closes-v1.json", us: "data/us-closes-v1.json", no: "data/nordic-closes-v1.json", as: "data/asia-closes-v1.json", ca: "data/canada-closes-v1.json", hr: "data/croatia-closes-v1.json", ni: "data/india-closes-v1.json", cb: "data/cboe-eod-closes-v1.json", fund: "data/fundamentals-esef-v1.json", sec: "data/fundamentals-sec-v1.json", signals: "data/signals.json", listing: "data/listing-coverage-v1.json", grid: "data/grid-listing-expansion-v1.json", news: "data/news-latest.json", newsU: "data/news-universe/latest.json" };
  want.history="data/company-history-v1.json";
  if(id&&!id.startsWith("unlisted:"))want.priceCoverage="data/history-coverage.json";
  if(hasReportedRelease(id))Object.assign(want,{
    gridResults:"data/grid-financial-evidence-n55c.json",
    extraResults:"data/grid-company-updates-n57d.json",quarterResults:"data/fundamentals.json"
  });
  Object.assign(want,{owners:"data/issuer-investments.json",links:"data/company-relationships.json",
    gridRegistry:"data/grid-evidence-registry-v1.json",subsidiaries:"data/ownership-pilot-v1.json"});
  if(id) Object.assign(want,{secHistory:"data/sec-companyfacts/index.json",econ:"data/company-economic-segments-v1.json",events:"data/events.json",metrics:"data/company-operating-metrics.json",
    contextRules:"data/intelligence-context.json"});
  if (id && !id.startsWith("unlisted:")) Object.assign(want, { monthA: `data/news-store/${m}.json`, monthB: `data/news-universe/${m}.json`, prevA: `data/news-store/${pm}.json`, prevB: `data/news-universe/${pm}.json` });
  const d=await loadAll(want);
  if(!companyIndex(d)||!validEvents(d.issuersV1)){
    $("cp-title").textContent="Company directory is updating";
    $("cp-lede").textContent="Please reload to get a consistent directory and company count.";return;
  }
  // Filter raw parents before the public view models discard their review flags.
  if(d.metrics)d.metrics={...d.metrics,companies:confirmed(d.metrics)?(d.metrics.companies||[]).filter(confirmed).map(company=>({
    ...company,series:company.series.filter(confirmed).map(series=>({...series,observations:series.observations.filter(confirmed)}))
  })):[]};
  if(d.events)d.events={...d.events,items:confirmed(d.events)?(d.events.items||[]).filter(confirmed):[]};
  const all=universe(d,true), news=newsRows(d);
  d.securities=all;
  const issuers=all.filter(u=>u.id===u.issuer.id);
  const graph=confirmed(d.links)&&Array.isArray(d.links?.entities)&&Array.isArray(d.links?.relationships)?
    globalThis.StockwatchRelationships?.graph({...d.links,relationships:d.links.relationships.filter(confirmed)}):null;
  // A stale graph can retain all raw edges but fail the renderer's evidence checks.
  const directory=issuers.map(u=>u.issuer);
  d.completeOwnership=ownershipSourcesReady(d,graph,directory);
  d.completeNetwork=d.completeOwnership&&!!graph?.nodes.size&&graph.edges.length===d.links.relationships.length&&
    d.owners?.schemaVersion===1&&Array.isArray(d.owners.owners)&&d.gridRegistry?.schemaVersion===1&&
    Array.isArray(d.gridRegistry.records)&&Array.isArray(d.gridRegistry.operatingEntities)&&
    d.subsidiaries?.schemaVersion===1&&Array.isArray(d.subsidiaries.links);
  d.network=connectionIndex(directory,d,graph);
  if(id)d.replay={directory,graph,links:d.links,feeds:[d.news,d.newsU,d.monthA,d.monthB,d.prevA,d.prevB]};
  // Replace all preliminary joins, including any claims denied by the evidence checks.
  const reports=annualReports(d);
  for(const u of all){
    u.fund=reports.get(u.id);
    u.reportClass=u.fund?null:u.issuer.listingIds.find(id=>reports.has(id));
  }
  const f = $("cp-fresh"); if (Date.parse(d.signals?.generated)<=Date.now()) { f.dataset.fresh = Date.now() - Date.parse(d.signals.generated) < 3 * 36e5 ? "fresh" : "old"; f.lastElementChild.textContent = "Market scan " + new Date(d.signals.generated).toLocaleString("en-GB", { day: "numeric", month: "short", hour: "2-digit", minute: "2-digit", timeZone: "UTC" }) + " UTC"; }
  const exact = id && all.find(x => x.id === id);
  const u = exact || (id && location.hash!=="#cp-annual" && all.find(x => x.c?.ticker === id));
  if (id && !u) { $("cp-title").textContent = "Company not found"; $("cp-lede").innerHTML = `We do not track “${esc(id)}”. <a href="company-preview.html">See all companies</a>.`; return; }
  if(u&&u.id===id)u.reported=reportedFigures(d,id);
  u ? renderCompany(u, issuers, news, d) : renderList(issuers, news, d);
}
const btn = document.querySelector(".sw2-menu"), drawer = $("sw2-drawer");
drawer.innerHTML = document.querySelector(".sw2-nav").innerHTML;
drawer.querySelectorAll("[id]").forEach(node=>node.removeAttribute("id"));
btn.addEventListener("click", () => { const open = drawer.hidden; drawer.hidden = !open; btn.setAttribute("aria-expanded", String(open)); });
export const profileReady=main();
