// Stockwatch overview v2 (preview). Reads the same public data files as the classic overview.
import { universe, companyIndex, sessionLabel, sessionDate, validSession, selectQuote, eodRows, quoteNumber, priceText, priced, companyUrl } from "./common-v2.js?v=2h10";
const FILES = {
  signals: "data/signals.json", context: "data/context.json", econ: "data/economic-feeds.json",
  health: "data/source-health.json", sec: "data/sec-filings.json", nasdaq: "data/nasdaq-nordic-notices.json",
  catalog: "data/dataset-catalog.json", news: "data/news-latest.json", open: "data/open-data.json",
  listing: "data/listing-coverage-v1.json", grid: "data/grid-listing-expansion-v1.json", newsU: "data/news-universe/latest.json", ms: "data/marketstack-closes-v1.json", en: "data/euronext-closes-v1.json", us: "data/us-closes-v1.json", no: "data/nordic-closes-v1.json", as: "data/asia-closes-v1.json", ca: "data/canada-closes-v1.json", hr: "data/croatia-closes-v1.json", ni: "data/india-closes-v1.json", cb: "data/cboe-eod-closes-v1.json",
  issuersV1: "data/company-directory-v1.json", watch: "watchlist.json", onboard: "data/onboarding-registry.json",
};
const $ = (id) => document.getElementById(id);
const esc = (s) => String(s ?? "").replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
const safeUrl = (u) => (/^https?:\/\//i.test(String(u || "")) ? String(u) : null);
const num = (v) => (typeof v === "number" && Number.isFinite(v) ? v : null);
const nf = (v, d = 0) => (num(v) === null ? "–" : v.toLocaleString("en-GB", { minimumFractionDigits: d, maximumFractionDigits: d }));
const pct = (v, d = 1) => (num(v) === null ? "–" : (v > 0 ? "+" : v < 0 ? "−" : "") + Math.abs(v).toFixed(d) + "%");
const day = (iso) => { const t = Date.parse(iso); return Number.isNaN(t) ? "" : new Date(t).toLocaleDateString("en-GB", { day: "numeric", month: "short", timeZone: "UTC" }); };
const longDay = (iso) => { const t = Date.parse(iso); return Number.isNaN(t) ? "" : new Date(t).toLocaleDateString("en-GB", { weekday: "long", day: "numeric", month: "long", year: "numeric", timeZone: "UTC" }); };
const median = (a) => { const s = [...a].sort((x, y) => x - y); const m = s.length >> 1; return s.length ? (s.length % 2 ? s[m] : (s[m - 1] + s[m]) / 2) : null; };


async function load(path) {
  try { const r = await fetch(path, { cache: "no-cache", signal: AbortSignal.timeout(path.startsWith("https:") ? 3500 : 15000) }); return r.ok ? await r.json() : null; } catch { return null; }
}

// Diverging colour: orange (down) – neutral – blue (up), saturating at ±3%.
function moveColor(p) {
  if (num(p) === null) return "var(--sw2-mid)";
  const k = Math.min(1, Math.abs(p) / 3);
  const pole = p >= 0 ? "var(--sw2-up)" : "var(--sw2-down)";
  return `color-mix(in oklab, ${pole} ${Math.round(18 + k * 82)}%, var(--sw2-mid))`;
}

/* ---------- tooltip ---------- */
const tip = typeof document === "undefined" ? null : $("sw2-tip");
function showTip(html, x, y) {
  tip.innerHTML = html; tip.hidden = false;
  const w = tip.offsetWidth, h = tip.offsetHeight;
  tip.style.left = Math.min(window.innerWidth - w - 8, Math.max(8, x + 14)) + "px";
  tip.style.top = (y + h + 20 > window.innerHeight ? y - h - 12 : y + 16) + "px";
}
const hideTip = () => { tip.hidden = true; };

/* ---------- hero ---------- */
// The scan's own comparison date is the last *closed* session; during a trading day most companies
// already carry today's (delayed) price. Use the newest date that most companies have a price for.
function compared(s) {
  const date = sessionDate(s);
  return date ? s.companies.filter(c => num(c.changePct) !== null && c.date === date && c.priceStatus !== "unavailable") : [];
}
// Compare completed observations only. The broader breadth chart can also
// include intraday or retained readings, so it has its own sample size.
function moveTime(stamp) {
  if (typeof stamp !== "string" || !/^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}(?:Z|\+00:00)$/.test(stamp)) return NaN;
  const time = Date.parse(stamp);
  return Number.isFinite(time) && new Date(time).toISOString().slice(0,19) === stamp.slice(0,19) ? time : NaN;
}
function moveSample(d, rows) {
  const week = 7 * 86400000, now = Date.now(), scan = moveTime(d.signals.generated);
  if (!publicMoveRecord(d.signals) || !publicMoveRecord(d.watch) || !Number.isFinite(scan) || scan > now || now - scan > week) return [];
  const watch = Array.isArray(d.watch?.tickers) ? d.watch.tickers : [];
  function unique(list) {
    const byId = new Map();
    for (const row of list) {
      if (row?.ticker) byId.set(row.ticker, byId.has(row.ticker) ? null : row);
    }
    return byId;
  }
  const watched = unique(watch), scanned = unique(d.signals.companies);
  return rows.filter(c => {
    const w = watched.get(c.ticker);
    const prev = c.previous, observed = moveTime(c.priceObservedAt);
    return publicMoveRecord(w) && scanned.get(c.ticker) === c && publicMoveRecord(c) && publicMoveRecord(prev) &&
      w.name === c.name && w.exchange === c.exchange && w.sector === c.sector &&
      (!w.mic || w.mic === c.mic) && (!w.isin || w.isin === c.isin) &&
      typeof c.ticker === "string" && c.name && c.exchange && c.sessionComplete === true &&
      (!("comparisonEligible" in c) || c.comparisonEligible === true) &&
      (!("sessionComplete" in prev) || prev.sessionComplete === true) &&
      (!("volume" in prev) || (Number.isFinite(prev.volume) && prev.volume > 0)) &&
      (!("priceStatus" in prev) || prev.priceStatus === "reported") &&
      ["ticker","listingId","mic","isin","exchange","shareClass"].every(k => !prev[k] || prev[k] === c[k]) &&
      (!(prev.source || prev.src) || (c.source || c.src) === (prev.source || prev.src)) &&
      (!("volume" in c) || (Number.isFinite(c.volume) && c.volume > 0)) &&
      c.priceStatus === "reported" && c.thin === false && priced(c) && validSession(prev?.date) && prev.date < c.date &&
      observed <= scan && observed >= Date.parse(c.date) && now - Date.parse(c.date) <= week &&
      Date.parse(c.date) - Date.parse(prev.date) <= week &&
      num(prev.close) > 0 && (!prev.currency || prev.currency === c.currency) &&
      Math.abs((c.close / prev.close - 1) * 100 - c.changePct) <= 0.00501;
  }).sort((a,b) => Math.abs(b.changePct) - Math.abs(a.changePct) || a.ticker.localeCompare(b.ticker));
}

// The scan's archive contains third-party mentions too. Match only direct
// NewsWeb issuer codes, on the price date through the scan's Oslo cutoff.
const osloClock = new Intl.DateTimeFormat("sv-SE", { timeZone:"Europe/Oslo", year:"numeric", month:"2-digit",
  day:"2-digit", hour:"2-digit", minute:"2-digit", second:"2-digit", hourCycle:"h23" });
function publicMoveRecord(item) {
  const negative = ["reviewRequired","requiresReview","reviewOnly","candidate","private","privateOnly","restricted",
    "pendingReview","needsReview","blocked","privateLead","pending","unverified","reviewCandidate","requiresApproval"];
  const allowed = ["approved","verified","reviewed","public","published"];
  return item && typeof item === "object" &&
    negative.every(k => !(k in item) || item[k] === false) &&
    ["public","publishable","approved","reviewed"].every(k => !(k in item) || item[k] === true) &&
    (!("review" in item) || [true,"approved","verified","reviewed"].includes(item.review)) &&
    (!("visibility" in item) || item.visibility === "public") &&
    ["status","reviewStatus","publicationStatus","reviewState"].every(k => !(k in item) || allowed.includes(item[k]));
}
function moveDisclosure(movers, items, scannedAt) {
  if (!Array.isArray(items)) return null;
  const byTicker = new Map(movers.map(c => [c.ticker,c]));
  const byMessage = new Map(), disputed = new Set();
  for (const item of items) {
    if (typeof item?.url !== "string") continue;
    const prior = byMessage.get(item.url);
    if (!publicMoveRecord(item) || item.routine || item.duplicate || item.duplicateOf ||
        (prior && ["ticker","name","sourceIssuer","published","headline","identityTier","match",
          "sourceFeed","sourceDomain","publisher","type","relevance"].some(k => prior[k] !== item[k]))) {
      disputed.add(item.url);
    }
    byMessage.set(item.url,item);
  }
  const matches = new Map();
  for (const item of items) {
    const c = byTicker.get(item?.ticker);
    if (!c || item.name !== c.name || item.type !== "disclosure" || item.sourceFeed !== "newsweb" ||
        item.publisher !== "Oslo NewsWeb" || item.sourceDomain !== "newsweb.oslobors.no" ||
        item.identityTier !== "issuer_verified" || item.match !== "issuer_code" || item.relevance !== "strong" ||
        item.sourceIssuer !== c.ticker.slice(0,-3) || !publicMoveRecord(item) ||
        disputed.has(item.url) || item.routine || item.duplicate || item.duplicateOf ||
        typeof item.headline !== "string" || !item.headline.trim() || typeof item.url !== "string" ||
        !/^https:\/\/newsweb\.oslobors\.no\/message\/\d+$/.test(item.url)) continue;
    const time = moveTime(item.published);
    if (!Number.isFinite(time) || time > moveTime(scannedAt) || time > moveTime(c.priceObservedAt)) continue;
    const local = Object.fromEntries(osloClock.formatToParts(time).map(p => [p.type,p.value]));
    const date = [local.year,local.month,local.day].join("-");
    if (date !== c.date || [local.hour,local.minute,local.second].join(":") > "16:25:00") continue;
    if (!matches.has(c) || matches.get(c).published < item.published) matches.set(c,item);
  }
  const row = movers.find(c => matches.has(c));
  return row ? {row, item:matches.get(row)} : null;
}

// Two observed closes, not a continuous price history. Returns share one
// symmetric axis. Volume has its own scale and historical reference.
function moveGraphic(c, peers, group, venue, volume) {
  const panel = $("move-graphic");
  if (!panel) return;
  const bars = [[c.ticker, c.changePct]];
  if (group.length >= 3) bars.push([group === peers ? "Sector median" : "Venue median", median(group.map(p => p.changePct))]);
  if (group === peers && venue.length > peers.length) bars.push(["Venue median", median(venue.map(p => p.changePct))]);
  const limit = Math.max(...bars.map(b => Math.abs(b[1])));
  const pair = [c.previous,c].map(p => `<span><time datetime="${p.date}">${day(p.date)}</time> <b>${quoteNumber(p.close)} ${esc(c.currency)}</b></span>`);
  panel.innerHTML = `<div class="brief-pair"><span>Closes</span>${pair.join('<span aria-hidden="true">→</span>')}</div>
    ${bars.map(([label, value]) => {
      const size = 50 * Math.abs(value / limit);
      return `<div class="brief-row"><span>${esc(label)}</span>
        <i aria-hidden="true"><i class="${value < 0 ? "loss" : "gain"}" style="left:${value < 0 ? 50-size : 50}%;width:${size}%"></i></i>
        <b>${pct(value,2)}</b></div>`;
    }).join("")}
    ${volume ? `<div class="brief-row brief-volume"><span title="Reference mark at the 20-session median">Volume</span>
      <i aria-hidden="true" style="--normal:${100/Math.max(2,c.rvol)}%"><i style="width:${100*(c.rvol/Math.max(2,c.rvol))}%"></i></i>
      <b>${nf(c.rvol,2)}×</b></div>` : ""}`;
}

// A separate, dated map example. Never attribute the lead move to a
// transaction. Follow only reviewed goods/services links between two
// exact, distinct directory issuers. Both endpoints must resolve.
export function atlasExample(d, graph) {
  const ok = x => publicMoveRecord(x) && !Array.isArray(x) &&
    ["duplicate","held","rejected","requiresVerification"].every(k => !(k in x) || x[k] === false) && !("duplicateOf" in x);
  if (!ok(graph) || graph.schemaVersion !== 1 || !validSession(graph.compiledOn) ||
      graph.compiledOn < "2026-11-18" || Date.parse(graph.compiledOn) > Date.now() ||
      !Array.isArray(graph.entities) || !Array.isArray(graph.relationships) ||
      !ok(d.issuersV1) || !ok(d.onboard) || d.onboard.signed !== true) return null;
  const directory = new Map();
  for (const issuer of companyIndex(d) || []) {
    if (issuer.kind === "listed" && ok(issuer)) for (const listing of issuer.listingIds) directory.set(listing,issuer.id);
  }
  function endpoint(id) {
    const rows = graph.entities.filter(x => x?.id === id);
    const e = rows[0];
    if (rows.length !== 1 || !ok(e) || typeof id !== "string" || !/^[a-z0-9-]+$/.test(id) ||
        typeof e.name !== "string" || !e.name.trim() || !directory.has(e.listingId) ||
        ["profileId","memberId"].some(k => e[k] && e[k] !== e.listingId) ||
        graph.entities.some(x => x !== e && x?.listingId === e.listingId)) return null;
    return e;
  }
  let selected;
  for (const row of graph.relationships) {
    if (!row || !["supplies","supply_contract","service_contract"].includes(row.type)) continue;
    const {status, ...permissions} = row;
    if (!ok(permissions) || !["award_announced","project_supply_award","reported_supplier","reported_contract","reported_order","announced_extension"].includes(status) ||
        row.evidenceStatus !== "issuer_disclosed" || row.actualCashFlow !== false ||
        ![row.id,row.subject,row.sourceLocator,row.sourceUrl].every(x => typeof x === "string" && x.trim()) ||
        !/^[-A-Za-z0-9._:]{1,140}$/.test(row.id) || graph.relationships.filter(x => x?.id === row.id).length !== 1 ||
        !validSession(row.disclosedOn) || !validSession(row.reviewedOn) ||
        row.disclosedOn > row.reviewedOn || row.reviewedOn > graph.compiledOn ||
        !/^https:\/\/[^/\\@\s]+\/[^\\\s]+$/.test(row.sourceUrl) || !URL.canParse(row.sourceUrl)) continue;
    const from = endpoint(row.from), to = endpoint(row.to);
    if (!from || !to || directory.get(from.listingId) !== from.listingId || directory.get(to.listingId) !== to.listingId || from.listingId === to.listingId) continue;
    if (!selected || row.disclosedOn > selected.row.disclosedOn) selected = {from, to, row};
  }
  return selected;
}

let atlasVersion = 0;
async function showAtlas(d) {
  const target = $("brief-atlas");
  if (!target) return;
  const version = ++atlasVersion;
  target.replaceChildren();
  try {
    const response = await fetch("data/company-relationships.json", {mode:"same-origin",credentials:"omit",redirect:"error",signal:AbortSignal.timeout(4500)});
    if (!response.ok) return;
    const example = atlasExample(d, await response.json());
    if (!example || version !== atlasVersion) return;
    const {from, to, row} = example;
    const params = new URLSearchParams({company:from.listingId,disclosure:row.id});
    target.innerHTML = `<div><span class="nk-label">Supply spotlight · Disclosed ${esc(row.disclosedOn)}</span>
      <h2>${esc(from.name)} <span>→</span> ${esc(to.name)}</h2>
      <p>${esc(row.subject)} · ${esc(row.status.replaceAll("_"," "))}</p>
      <small>Goods or services at disclosure. No payment or price impact inferred.</small></div>
      <div><a href="intelligence-map/?${esc(params)}">Trace connection →</a>
      <a href="${esc(row.sourceUrl)}" title="${esc(row.sourceLocator)}" target="_blank" rel="noopener noreferrer">Issuer source ↗</a></div>`;
  } catch { /* Optional context must never block the session or the map. */ }
}

function renderMove(d, rows) {
  const byListing = new Map();
  if (d.onboard?.signed === true && Number.isSafeInteger(d.onboard.generation) &&
      /^[0-9a-f]{64}$/i.test(d.onboard.payloadHash)) {
    for (const issuer of companyIndex(d) || []) {
      if (issuer.kind === "listed" && publicMoveRecord(issuer))
        for (const id of issuer.listingIds) byListing.set(id,issuer.id);
    }
  }
  const eligible = moveSample(d,rows).filter(c => byListing.has(c.ticker));
  // Legacy snapshots may lack a comparison flag. Never rank a longer move
  // ahead of a shorter one for the same market, currency and observation date.
  const windowKey = c => JSON.stringify([c.exchange,c.currency,c.date]);
  const latestPrior = new Map();
  for (const c of eligible) {
    const key = windowKey(c);
    if (c.previous.date > (latestPrior.get(key) || "")) latestPrior.set(key,c.previous.date);
  }
  const sample = eligible.filter(c => c.previous.date === latestPrior.get(windowKey(c)));
  const primary = sample.find(c => c.changePct !== 0);
  const title = $("sw2-headline"), lede = $("sw2-lede"), extra = $("move-update"), action = $("move-search");
  if (!primary || !extra || !action) return false;
  const oslo = sample.filter(c => c.exchange === "Oslo" && c.currency === "NOK" && /^[A-Z0-9-]+\.OL$/.test(c.ticker) && c.changePct !== 0);
  function show(c, item) {
    // One independent observation per issuer. If two eligible classes disagree
    // about which represents a company, neither can set the peer median.
    const subject = byListing.get(c.ticker), byIssuer = new Map();
    if (subject) for (const p of sample) {
      const issuer = byListing.get(p.ticker);
      if (!issuer || issuer === subject || p.date !== c.date || p.previous.date !== c.previous.date ||
          p.exchange !== c.exchange || p.currency !== c.currency || (p.mic && c.mic && p.mic !== c.mic)) continue;
      byIssuer.set(issuer, byIssuer.has(issuer) ? null : p);
    }
    const venue = [...byIssuer.values()].filter(Boolean);
    const peers = venue.filter(p => c.sector && !["Original ten", "Unclassified"].includes(c.sector) && p.sector === c.sector);
    const group = peers.length >= 3 ? peers : venue;
    const midpoint = median(group.map(x => x.changePct));
    const gap = c.changePct - midpoint;
    title.innerHTML = `<a href="${companyUrl(c.ticker)}">${esc(c.name)}</a> <span data-trend="${c.changePct > 0 ? "up" : "down"}">${pct(c.changePct,2)}</span>`;
    const set = group === peers ? "sector peers" : "other stocks";
    const direction = gap > 0 ? "above" : "below";
    const difference = Math.abs(gap) < 0.005 ? "Matched" :
      `<b>${nf(Math.abs(gap),2)} percentage points</b> ${direction}`;
    const comparison = group.length >= 3 ?
      `${difference} the median (${pct(midpoint,2)}) of ${group.length} ${set} tracked in ${esc(c.exchange)}.` :
      "Too few matching stocks for a local comparison (" + nf(group.length) + " other issuers).";
    const volume = [c.volume,c.medianVolume,c.rvol].every(x => Number.isFinite(x) && x > 0) &&
      Math.abs(c.volume / c.medianVolume - c.rvol) <= 0.01;
    moveGraphic(c, peers, group, venue, volume);
    const volumeText = volume ? `Volume <b>${nf(c.rvol,2)}×</b> its 20-session median` : "Volume comparison unavailable";
    const market = group === peers ?
      `${esc(c.exchange)} sample (${venue.length} others) <b>${pct(median(venue.map(x => x.changePct)),2)}</b> · ` : "";
    const incomplete = rows.filter(r => r.sessionComplete === false).length;
    const period = esc(c.previous.date) + " to " + esc(c.date);
    lede.innerHTML = comparison + '<span class="move-context">' + market + volumeText +
      '</span><span class="move-context">' + 'Completed sessions · ' + period +
      (incomplete ? " · " + nf(incomplete) + (incomplete === 1 ? " incomplete reading excluded" : " incomplete readings excluded") : "") +
      (item ? '' : ' · No verified explanation') + '</span>';
    extra.innerHTML = item ? `<a href="${esc(item.url)}" target="_blank" rel="noopener noreferrer">${esc(item.headline)} ↗</a>
      <small>Oslo NewsWeb · ${day(item.published)} ${esc(item.published.slice(11,16))} UTC · Cause unconfirmed</small>` : "";
  }
  const recent = publicMoveRecord(d.news) && Array.isArray(d.news.items) ? d.news.items : [];
  let match = moveDisclosure(oslo,recent,d.signals.generated);
  const initial = match?.row === primary ? match.item : null;
  show(primary, initial);
  let showingUpdate = false;
  const label = () => showingUpdate ? "Back to largest move" : "Find a move with an Oslo issuer update";
  const month = primary.date.slice(0,7);
  action.disabled = false;
  action.hidden = !oslo.length || match?.row === primary;
  action.textContent = label();
  async function search() {
    if (action.disabled) return;
    if (!match) {
      action.disabled = true;
      action.textContent = "Checking Oslo disclosures…";
      const archive = await load("data/news-store/" + month + ".json");
      if (action.onclick !== search) return;
      action.disabled = false;
      const valid = publicMoveRecord(archive) && archive.month === month && Array.isArray(archive.items);
      if (valid) match = moveDisclosure(oslo,recent.concat(archive.items),d.signals.generated);
      if (!match) {
        extra.textContent = valid ? "No match in the Oslo archive for that date through 16:25 Oslo time." : "Oslo archive unavailable.";
        action.textContent = valid ? label() : "Retry Oslo search";
        action.hidden = valid;
        return;
      }
    }
    showingUpdate = !showingUpdate;
    if (showingUpdate) show(match.row,match.item);
    else show(primary);
    action.textContent = label();
  }
  action.onclick = search;
  return true;
}

// Count only admitted registry listing IDs, never a coverage-service denominator or scan-only symbol.
function registryIds(d) {
  const parts = [d.listing?.records, d.grid?.records];
  if (!parts.every(Array.isArray)) return null;
  const ids = new Set();
  for (const records of parts) for (const r of records) {
    if (typeof r?.id !== "string" || !r.id || r.id !== r.id.trim()) return null;
    ids.add(r.id);
  }
  return ids;
}
function trackedCompanies(snapshot) {
  const c = snapshot?.companyCoverage;
  if (snapshot?.schema !== 1 || c?.schema !== 1 || !Number.isSafeInteger(snapshot.generation) ||
      c.generation !== snapshot.generation || ![c.listed,c.unlisted,c.total].every(n => Number.isSafeInteger(n) && n > 0) ||
      c.listed + c.unlisted !== c.total) return null;
  return c.total;
}
function overviewKpis(d, rows, s) {
  const total = trackedCompanies(d.onboard);
  const h = d.health || {}, nq = h.newsQuality || {};
  const filings = d.sec || d.nasdaq ? (d.sec?.items?.length || 0) + (d.nasdaq?.items?.length || 0) : null;
  const series = d.econ || d.open ? (d.econ?.series?.length || 0) + (d.open?.series?.length || 0) : null;
  const unusual = rows.some(c => num(c.excessSigma ?? c.sigma) !== null) ? rows.filter((c) => Math.abs(c.excessSigma ?? c.sigma ?? 0) >= 2).length : null;
  const alerts = s ? s.alertsTotal ?? s.alerts?.length ?? null : null;
  const stored = nq.total ?? d.news?.totalStored ?? null;
  const day2 = { freshHours: 26, oldHours: 80 };
  const filingFeed = [d.sec, d.nasdaq].filter((x) => x?.generated).sort((a, b) => String(b.generated).localeCompare(String(a.generated)))[0];
  const kpis = [
    ["Companies tracked", nf(total), total === null ? "Company directory unavailable" : "Listed and unlisted companies worldwide",
      kpiSpec("Companies tracked", total, "SW-LISTING-IDENTITY", "Stockwatch company directory", d.onboard, day2,
        "Includes reviewed unlisted profiles. Linked share classes count once per company.",
        ["Listing registry and unlisted profiles", "Reviewed company links", "This card"])],
    ["Unusual moves", nf(unusual), sessionDate(s) ? "2σ or more · " + day(sessionDate(s)) : "No comparable session",
      kpiSpec("Unusual moves", unusual, "SW-SCAN-YAHOO", "Hourly price scan (end-of-session prices)", s, day2, "Companies whose latest move is at least 2σ from their own normal day.", SCAN_LINEAGE)],
    ["Signals", nf(alerts), "price and news alerts",
      kpiSpec("Signals", alerts, "SW-SCAN-YAHOO", "Hourly price scan plus company news", s, day2, "Price and news alerts raised by the hourly scan.", SCAN_LINEAGE)],
    ["News stored", nf(stored), `${nf(nq.issuerLinked ?? null)} linked to the issuer`,
      kpiSpec("News stored", stored, "SW-NEWS", "Company news and disclosure metadata (Oslo NewsWeb, MFN, news feeds)", d.news, { freshHours: 3, oldHours: 26 },
        "Headlines and disclosures stored as metadata with outbound links; article text is not republished.", ["Publisher feeds and exchange disclosure services", "Issuer matching, duplicate and routine filtering", "news-latest.json", "This card"])],
    ["Filings & notices", nf(filings), "SEC EDGAR + Nasdaq Nordic",
      kpiSpec("Filings & notices", filings, "SW-SEC", "SEC EDGAR and Nasdaq Nordic company notices", filingFeed, { freshHours: 26, oldHours: 72 },
        "SEC filings index items plus Nasdaq Nordic company notices.", ["SEC EDGAR filings index; Nasdaq Nordic notices", "Stockwatch collectors", "sec-filings.json and nasdaq-nordic-notices.json", "This card"])],
    ["Economic series", nf(series), "EIA, FRED, World Bank and more",
      kpiSpec("Economic series", series, "SW-OFFICIAL-MACRO", "Official statistics (EIA, FRED, ECB, Eurostat, World Bank and more)", d.econ, { freshHours: 26, oldHours: 72 },
        "Number of official economic series in the published feeds; attribution per series.", ["Official statistics APIs", "Stockwatch open-data job (weekdays) with dated archive", "economic-feeds.json and open-data.json", "This card"])],
  ];
  $("sw2-kpis").innerHTML = kpis.map(([l, v, m]) => `<div class="sw2-kpi"><p class="nk-label">${esc(l)}</p><p class="nk-value">${v}</p><p class="nk-source">${esc(m)}</p></div>`).join("");
  [...$("sw2-kpis").children].forEach((node, i) => kitFoot(node, kpis[i][3]));
}
/* Kit v2.1 card contract: freshness chip + Data button (source, terms, register permissions, archive, lineage). */
const KIT_SOURCES = "kit/v2/sources.json";
const SCAN_LINEAGE = ["Exchange closing prices via the hourly price scan", "Per-company change, sigma and volume ratio", "signals.json", "This card"];
function kitFoot(node, spec) {
  if (!node || !spec || !window.NordlCards) return;
  const f = document.createElement("div");
  f.className = "sw2-kpi-foot";
  const chip = node.id === "sw2-breadth" ? document.createElement("span") :
    spec.observedAt ? window.NordlCards.freshChip(spec) : document.createElement("span");
  if (node.id === "sw2-breadth") {
    chip.className = "nk-source";
    chip.textContent = "Price date · " + longDay(spec.observedAt);
  }
  f.append(chip, window.NordlCards.dataButton(spec, { sourcesUrl: KIT_SOURCES }));
  node.append(f);
}
function kpiSpec(label, value, sourceId, source, feed, fresh, note, lineage) {
  return { label, value: typeof value === "number" ? value : NaN, unit: "", digits: 0, observedAt: feed?.generated, collectedAt: feed?.generated, fresh,
    data: { sourceId, source, sourceUrl: "https://stocks.nordl.dev/", note, lineage } };
}
function renderSession(rows, session) {
  const board = $("session-board");
  if (!rows.length) {
    board.innerHTML = '<p class="sw2-empty">No comparable session prices. <a href="health-v2.html">Check data health →</a></p>';
    return;
  }
  const ranked = [...rows].sort((a, b) => b.changePct - a.changePct);
  function side(title, dir, list) {
    return `<div class="session-side" data-side="${dir}"><h2>${title}</h2>` +
      (list.slice(0, 3).map(c => `<a data-move href="${companyUrl(c.ticker)}">
        <span>${esc(c.name || c.ticker)}<small>${esc(c.ticker)}${c.priceStatus === "retained" && !priced(c) ? " · retained" : ""}</small><small class="session-pair">${esc(priceText(c))}</small></span>
        <b>${esc(pct(c.changePct, 2))}</b></a>`).join("") || '<p class="nk-source">None in this scan</p>') + "</div>";
  }
  board.innerHTML = `<div class="session-title"><span class="nk-label">Largest changes · ${esc(day(session))}</span><a href="stocks-v2.html">All stocks →</a></div>` +
    side("Gainers", "up", ranked.filter(c => c.changePct > 0)) +
    side("Decliners", "down", ranked.filter(c => c.changePct < 0).reverse());
}

// The issuer directory, quote inventory and breadth sample count different things.
// Share the screener's validated joins with the read-only CLI audit.
const endOfDay = ["ms","en","us","no","as","ca","hr","ni","cb"];
export const priceFiles = Object.fromEntries(
  ["issuersV1","onboard","watch","listing","grid","signals","context",...endOfDay].map(k => [k, FILES[k]])
);

export function priceScope(d) {
  if (d.onboard?.signed !== true || !/^[0-9a-f]{64}$/i.test(d.onboard.payloadHash) ||
      !Number.isSafeInteger(d.onboard.generation) || !Array.isArray(d.watch?.tickers)) return null;
  const directory = companyIndex(d);
  const scanned = d.signals?.companies;
  if (!directory || !Array.isArray(scanned) || !scanned.length ||
      !Array.isArray(d.listing?.records) || !Array.isArray(d.grid?.records) ||
      !Array.isArray(d.context?.shareClasses) || endOfDay.some(k => !Array.isArray(d[k]?.rows)) ||
      !Array.isArray(d.cb.retained)) return null;
  const listed = directory.filter(r => r.kind === "listed");
  const ids = new Set(listed.flatMap(row => row.listingIds));
  const baseline = [...d.listing.records, ...d.grid.records].map(r => r.id);
  if (!baseline.length || baseline.length !== d.onboard.baseline?.count) return null;
  const expected = [...baseline, ...d.watch.tickers.filter(r => r.onboarding).map(r => r.ticker)];
  const exact = rows => new Set(rows).size === rows.length && rows.every(id => ids.has(id));
  const watchIds = new Set(d.watch.tickers.map(r => r.ticker));
  const scanIds = scanned.map(r => r.ticker);
  if (ids.size !== expected.length || !exact(expected) || !exact(scanIds) ||
      watchIds.size !== d.watch.tickers.length || watchIds.size !== scanIds.length ||
      !scanIds.every(id => watchIds.has(id))) return null;
  const scanTime = moveTime(d.signals.generated);
  if (!Number.isFinite(scanTime) || scanTime > Date.now() || d.listing.generated !== d.signals.generated) return null;
  const watch = new Map(d.watch.tickers.map(w => [w.ticker,w]));
  if (scanned.some(c => validSession(c.date) && c.date > d.signals.generated.slice(0,10))) return null;
  if (scanned.some(c => ["isin","mic"].some(k => watch.get(c.ticker)[k] && watch.get(c.ticker)[k] !== c[k]))) return null;
  const quotes = universe(d);
  if (quotes.length !== ids.size || !exact(quotes.map(r => r.id))) return null;
  const noScannerPrice = new Set(scanned.filter(c => !priced(c)).map(c => c.ticker));
  let scanSelected = 0, otherSelected = 0, scanRetained = 0, filledElsewhere = 0;
  const issuers = new Set(), missing = [], sources = new Map(), dates = new Map();
  let retained = 0;
  for (const row of quotes) {
    const quote = row.c || row.ms;
    if (!priced(quote)) {
      missing.push({id: row.id, company: row.issuer.id, name: row.name});
      continue;
    }
    if (row.c) {
      scanSelected++;
      if (quote.priceStatus === "retained") scanRetained++;
    } else {
      otherSelected++;
      if (noScannerPrice.has(row.id)) filledElsewhere++;
    }
    issuers.add(row.issuer.id);
    const source = row.c ? "Scan" : quote.src || "Other end-of-day";
    sources.set(source, (sources.get(source) || 0) + 1);
    dates.set(quote.date, (dates.get(quote.date) || 0) + 1);
    if (quote.priceStatus === "retained") retained++;
  }
  const session = sessionDate(d.signals);
  const changes = compared(d.signals);
  const otherDates = new Map();
  let noChangeData = 0;
  for (const c of scanned) {
    if (!validSession(c.date) || num(c.changePct) === null || c.priceStatus === "unavailable") noChangeData++;
    else if (c.date !== session) otherDates.set(c.date, (otherDates.get(c.date) || 0) + 1);
  }
  return {
    generation: d.issuersV1.generation, scannedAt: d.signals.generated,
    baseline: d.listing.records.length, gridAdded: d.grid.records.length, onboarded: expected.length - baseline.length,
    scanSelected, otherSelected, scanRetained, filledElsewhere,
    scanMissing: noScannerPrice.size,
    completedReported: changes.filter(c => priced(c) && c.priceStatus === "reported" && c.sessionComplete === true).length,
    incomplete: changes.filter(c => c.sessionComplete === false).length,
    companies: directory.length, listed: listed.length, unlisted: directory.length - listed.length,
    pricedCompanies: issuers.size, listings: quotes.length, dated: quotes.length - missing.length, retained,
    sources: Object.fromEntries(sources), dates: Object.fromEntries(dates), missing,
    noPricedClass: listed.filter(c => !issuers.has(c.id)).map(c => c.id),
    session, scanned: scanned.length, comparable: changes.length, noChangeData,
    otherDates: Object.fromEntries([...otherDates].sort(([a],[b]) => b.localeCompare(a))),
    up: changes.filter(c => c.changePct > 0).length,
    down: changes.filter(c => c.changePct < 0).length,
    flat: changes.filter(c => c.changePct === 0).length
  };
}

function coverageNote(d) {
  let a;
  try { a = priceScope(d); } catch { /* The scan can still stand alone during a partial refresh. */ }
  if (!a) return '<p class="nk-source">Full price coverage unavailable · <a href="health-v2.html">Data health →</a></p>';
  const outside = Object.entries(a.otherDates).map(([date,n]) => nf(n) + " on " + longDay(date));
  if (a.noChangeData) outside.push(nf(a.noChangeData) + " without a comparable change");
  const cells = [
    ["Companies tracked", nf(a.companies), nf(a.listed) + " listed and " + nf(a.unlisted) + " unlisted"],
    ["Listed companies with a price", nf(a.pricedCompanies) + " of " + nf(a.listed), "At least one priced share class per company"],
    ["Listings with dated prices", nf(a.dated) + " of " + nf(a.listings), nf(a.retained) + " retained from previous readings · " + nf(a.missing.length) + " without a price"],
    ["Changes in the headline", nf(a.comparable) + " of " + nf(a.scanned), a.session ? "Scanned listings · " + longDay(a.session) : "No comparable session"]
  ];
  const timestamp = new Date(moveTime(a.scannedAt)).toISOString().replace("T"," ").replace(".000Z"," UTC");
  const older = Date.now() - moveTime(a.scannedAt) > 86400000 ? " · over 24 hours old" : "";
  return `<section id="price-scope" aria-label="Price coverage">
    <div class="sw2-coverage">${cells.map(([label,value,note]) => `<div class="sw2-kpi"><p class="nk-label">${esc(label)}</p><p class="nk-value">${esc(value)}</p><p class="nk-source">${esc(note)}</p></div>`).join("")}</div>
    <p class="nk-source">Scan ${esc(timestamp + older)} · ${nf(a.scanned)} listings checked, ${nf(a.scanMissing)} without a scanner price. Other sources cover ${nf(a.filledElsewhere)} of those gaps. The directory covers ${nf(a.baseline)} baseline listings, ${nf(a.gridAdded)} grid additions and ${nf(a.onboarded)} onboarded listings.</p>
    <p class="nk-source">Selected prices · ${nf(a.scanSelected)} from the scan (${nf(a.scanRetained)} retained) and ${nf(a.otherSelected)} from other sources (${nf(a.retained - a.scanRetained)} retained). Each listing counts once. Dates vary and a dated price can be stale.</p>
    <p class="nk-source">Of the ${nf(a.comparable)} headline changes, ${nf(a.completedReported)} have reported prices marked session complete and ${nf(a.incomplete)} are marked incomplete. ${a.comparable > a.incomplete + a.completedReported ? nf(a.comparable - a.incomplete - a.completedReported) + " other changes lack a confirmed reported session. " : ""}These flags do not certify exchange closes.</p>
    <p class="nk-source">The headline uses the latest reported date with at least 30% of dated scan changes, or the reference session if none qualifies.${outside.length ? " Outside that sample — " + esc(outside.join(", ")) + "." : ""} <a href="stocks-v2.html">View listings and dates →</a></p></section>`;
}

function renderHero(d) {
  $("move-graphic")?.replaceChildren();
  showAtlas(d);
  const s = Array.isArray(d.signals?.companies) ? d.signals : null;
  const rows = s ? compared(s) : [];
  const session = sessionDate(s);
  if ($("move-search")) {
    $("move-search").onclick = null;
    $("move-search").hidden = true;
    $("move-update").textContent = "";
  }
  overviewKpis(d, rows, s);
  renderSession(rows, session);
  const fresh = $("sw2-fresh");
  const stamp = Date.parse(s?.generated);
  if (!rows.length) {
    $("sw2-date").textContent = "Session unavailable";
    $("sw2-headline").textContent = "No comparable prices for this session";
    $("sw2-lede").textContent = "Check the latest company releases and market data below.";
    $("sw2-breadth").replaceChildren();
    fresh.dataset.fresh = "old";
    fresh.lastElementChild.textContent = "Price scan unavailable";
    return;
  }
  const up = rows.filter(c => c.changePct > 0).length, down = rows.filter(c => c.changePct < 0).length;
  const flat = rows.length - up - down;
  const w = n => (n / rows.length * 100).toFixed(2);

  const retained = rows.filter(c => c.priceStatus === "retained").length;
  const sameDay = session === new Date().toISOString().slice(0,10);
  const label = validSession(s.marketComparisonDate) ? sessionLabel(s, session) : "Price scan · " + longDay(session);
  $("sw2-date").textContent = sameDay ? label : "Last available · " + longDay(session);
  if (!renderMove(d, rows)) {
    $("sw2-headline").textContent = "Market breadth";
    $("sw2-lede").textContent = "Median change " + pct(median(rows.map(c => c.changePct)), 2) +
      " across " + nf(rows.length) + " readings. No completed move shown.";
  }
  $("sw2-breadth").innerHTML = `<span class="nk-label">Market breadth · ${nf(rows.length)} comparable changes</span><div class="sw2-bar" role="img" aria-label="${up} up, ${flat} unchanged, ${down} down"><i class="up" style="width:${w(up)}%"></i><i class="flat" style="width:${w(flat)}%"></i><i class="down" style="width:${w(down)}%"></i></div>`
    + `<div class="sw2-bar-l"><span><b>${up}</b> up</span><span><b>${flat}</b> unchanged</span><span><b>${down}</b> down</span></div>`
    + `<p class="nk-source">${retained ? rows.length+" of "+s.companies.length+" scanned · "+nf(retained)+" retained reading"+(retained === 1 ? "" : "s")+" · " : ""}<a href="#data">How we count →</a></p>`;
  kitFoot($("sw2-breadth"), { label: "Breadth", value: up, unit: "up of " + rows.length, digits: 0, observedAt: session, collectedAt: s.generated, fresh: { freshHours: 26, oldHours: 80 },
    data: { sourceId: "SW-SCAN-YAHOO", source: "Hourly price scan (end-of-session prices)", sourceUrl: "https://stocks.nordl.dev/",
      note: `${up} up, ${flat} unchanged, ${down} down; ${sessionLabel(s, session)}.`, lineage: SCAN_LINEAGE } });

  fresh.dataset.fresh = Date.now() >= stamp && Date.now() - stamp < 3 * 36e5 ? "fresh" : "old";
  fresh.lastElementChild.textContent = Number.isFinite(stamp) && stamp <= Date.now() ? "Scan " + new Date(stamp).toLocaleString("en-GB", { day: "numeric", month: "short", hour: "2-digit", minute: "2-digit", timeZone: "UTC" }) + " UTC" : "Scan time unknown";
}

function isBusinessReport(x) {
  return x.type === "news" && x.identityTier === "named_reference" &&
    NEWS_TYPES.some(([key]) => key !== "all" && key !== "disclosure" && key === x.category);
}
function latestCard(label, target, text, time, source, outlet = "session-latest") {
  let href;
  try { href = new URL(target).href; } catch { return; }
  if (!safeUrl(href) || Array.from(document.querySelector(".session-wire").querySelectorAll("a")).some(a => a.href === href)) return;
  const a = document.createElement("a");
  a.href = target;
  if (safeUrl(target)) { a.target="_blank"; a.rel="noopener noreferrer"; }
  const meta = document.createElement("small");
  meta.textContent = [label+" ↗", source, day(time)].filter(Boolean).join(" · ");
  const title = document.createElement("span");
  title.textContent = text;
  a.append(meta, title);
  $(outlet).append(a);
}

/* ---------- news: the hourly scan's archive plus every other tracked listing ---------- */
const NEWS_TYPES = [["all", "All"], ["Earnings / results", "Results"], ["Dividends", "Dividends"], ["M&A", "M&A"], ["Contracts", "Contracts"], ["Guidance", "Guidance"], ["Management", "Management"], ["Capital & ownership", "Capital"], ["disclosure", "Filings"]];
function allNews(d) {
  const rows = [];
  for (const x of d.news?.items || []) rows.push({ ...x, scope: "scan" });
  for (const x of d.newsU?.items || []) rows.push({ ...x, scope: "universe" });
  const seen = new Set();
  return rows.filter(x => safeUrl(x.url) && (x.english || x.headline) && Date.parse(x.published) <= Date.now())
    .filter(x => x.identityTier !== "review_candidate" && !x.routine && !x.duplicate && !x.duplicateOf)
    .sort((a,b) => Date.parse(b.published) - Date.parse(a.published))
    .filter(x => !seen.has(x.url) && seen.add(x.url));
}
function newsCounts(d) {
  const cut = Date.now() - 24 * 36e5, m = new Map();
  for (const x of allNews(d)) if (Date.parse(x.published) >= cut) m.set(x.ticker, (m.get(x.ticker) || 0) + 1);
  return m;
}
const ago = (iso) => { const h = (Date.now() - Date.parse(iso)) / 36e5; return h < 1 ? Math.max(1, Math.round(h * 60)) + " min ago" : h < 24 ? Math.round(h) + " h ago" : day(iso); };
function renderNewsToday(d) {
  const all = allNews(d), box = $("sw2-news-list"), chips = $("sw2-news-types");
  const day1 = all.filter((x) => Date.parse(x.published) >= Date.now() - 24 * 36e5);
  const pool = day1.length >= 8 ? day1 : all.filter((x) => Date.parse(x.published) >= Date.now() - 72 * 36e5);
  document.querySelectorAll("[data-news-badge]").forEach((b) => { b.textContent = day1.length ? nf(day1.length) : ""; b.title = "Headlines and disclosures in the last 24 hours"; });
  const companies = new Set(pool.map((x) => x.ticker)).size;
  $("sw2-news-note").textContent = `${nf(pool.length)} headlines and disclosures about ${nf(companies)} companies in the last ${day1.length >= 8 ? "24 hours" : "3 days"}, newest first. Weak name matches, routine notices and duplicates are hidden.`;
  const reports = pool.filter(x => x.type !== "disclosure");
  const selected = reports.filter(isBusinessReport);
  const candidates = selected.length ? selected : reports;
  const latest = candidates.find(x => x.english || x.lang === "en") || candidates[0];
  if (latest) latestCard("Reported mention", latest.url, latest.english || latest.headline, latest.published, latest.publisher);
  if (!Array.isArray(d.news?.items) && !Array.isArray(d.newsU?.items)) {
    $("sw2-news-note").textContent = "News feeds unavailable. Check data health for coverage.";
    return;
  }
  let type = "all";
  const draw = () => {
    const rows = pool.filter((x) => type === "all" || (type === "disclosure" ? x.type === "disclosure" : x.category === type)).slice(0, 12);
    box.innerHTML = rows.map((x) => {
      const u = safeUrl(x.url), text = x.english || x.headline, lang = x.english || !x.lang || x.lang === "en" ? "" : x.lang.toUpperCase();
      const cat = x.type === "disclosure" ? "Filing" : x.category && x.category !== "General" ? x.category.replace(" / results", "") : "";
      const company = "company-preview.html?id=" + encodeURIComponent(x.ticker);
      return `<li><a class="co" href="${company}">${esc(titleCase(x.name || x.ticker))}</a><a class="hl" href="${esc(u)}" target="_blank" rel="noopener noreferrer">${esc(text)}</a>`
        + `<span class="meta">${cat ? `<span class="nk-chip">${esc(cat)}</span>` : ""}${lang ? `<span class="lang">${esc(lang)}</span>` : ""}${esc(x.publisher || "")} · ${esc(ago(x.published))}</span></li>`;
    }).join("") || '<li class="sw2-empty">No news of this type in this period.</li>';
  };
  chips.innerHTML = NEWS_TYPES.map(([k, l]) => { const n = k === "all" ? pool.length : pool.filter((x) => (k === "disclosure" ? x.type === "disclosure" : x.category === k)).length; return n || k === "all" ? `<button type="button" data-k="${esc(k)}" aria-pressed="${k === "all"}">${esc(l)} <span>${n}</span></button>` : ""; }).join("");
  chips.addEventListener("click", (e) => { const b = e.target.closest("button"); if (!b) return; type = b.dataset.k; chips.querySelectorAll("button").forEach((x) => x.setAttribute("aria-pressed", String(x === b))); draw(); });
  draw();
}

/* ---------- live Europe map: all tracked companies, pan, zoom, search ---------- */
// Same projection as brand/world-equalearth-sw2.svg (scripts/build_world_map_sw2.py, Natural Earth 1:50m, Equal Earth).
const PROJ = { lon0: 10.0, scale: 2104.2275, x0: -5695.3652, y0: -2749.6217, w: 11391, h: 4982 };
function project(lon, lat) {
  const A1 = 1.340264, A2 = -0.081106, A3 = 0.000893, A4 = 0.003796, M = Math.sqrt(3) / 2;
  const l = ((((lon - PROJ.lon0 + 180) % 360) + 360) % 360 - 180) * Math.PI / 180;
  const th = Math.asin(M * Math.sin(lat * Math.PI / 180)), t2 = th * th, t6 = t2 * t2 * t2;
  const x = 2 * l * Math.cos(th) / (Math.sqrt(3) * (A1 + 3 * A2 * t2 + t6 * (7 * A3 + 9 * A4 * t2)));
  const y = th * (A1 + A2 * t2 + t6 * (A3 + A4 * t2));
  return [x * PROJ.scale - PROJ.x0, -y * PROJ.scale - PROJ.y0];
}
// Exchange city and label side. Oslo, Stockholm and Helsinki are nudged apart a little so their large clusters do not overlap.
const VENUES = {
  Oslo: { city: "Oslo", at: [9.2, 60.5], side: [-1, 0] }, Stockholm: { city: "Stockholm", at: [19.2, 59.1], side: [1, 0.15] },
  Copenhagen: { city: "Copenhagen", at: [11.4, 55.6], side: [1, 0.7] }, Helsinki: { city: "Helsinki", at: [27.8, 62.2], side: [1, 0.35] },
  XETRA: { city: "Frankfurt · XETRA", at: [8.68, 50.11], side: [1, 0.2] }, Paris: { city: "Paris", at: [2.35, 48.86], side: [-1, 0.3] },
  Milan: { city: "Milan", at: [9.19, 45.46], side: [1, 0.5] }, Vienna: { city: "Vienna", at: [16.37, 48.21], side: [1, 0] },
  Brussels: { city: "Brussels", at: [4.35, 50.85], side: [-1, 0] }, Amsterdam: { city: "Amsterdam", at: [4.9, 52.37], side: [-1, -0.4] },
  MCE: { city: "Madrid", at: [-3.7, 40.42], side: [1, 0.3] }, Irish: { city: "Dublin", at: [-6.26, 53.35], side: [-1, -0.5] },
  London: { city: "London", at: [-0.1, 51.5], side: [-1, 0.6] }, "SIX Swiss": { city: "Zurich · SIX", at: [8.54, 47.37], side: [-1, 0.4] },
  Zagreb: { city: "Zagreb", at: [15.98, 45.81], side: [1, 0.6] }, Istanbul: { city: "Istanbul", at: [28.98, 41.01], side: [-1, 0.6] },
  "New York": { city: "New York", at: [-74.0, 40.7], side: [-1, 0.4] }, Toronto: { city: "Toronto", at: [-79.4, 43.7], side: [-1, -0.6] },
  Seoul: { city: "Seoul", at: [127.0, 37.6], side: [-1, -0.6] }, Tokyo: { city: "Tokyo", at: [139.7, 35.7], side: [1, 0] },
  Shanghai: { city: "Shanghai", at: [121.5, 31.2], side: [-1, 0.4] }, HKSE: { city: "Hong Kong", at: [114.2, 22.3], side: [1, 0.8] },
  Mumbai: { city: "Mumbai", at: [72.9, 19.1], side: [-1, 0.3] },
};
// Research-expansion listings carry a market identifier code instead of a venue name.
const MIC_VENUE = { XETR: "XETRA", XSWX: "SIX Swiss", XZAG: "Zagreb", XIST: "Istanbul", XNYS: "New York", XNAS: "New York", XKRX: "Seoul", XTKS: "Tokyo", XSHG: "Shanghai", XNSE: "Mumbai", XTSE: "Toronto", XOSL: "Oslo", XSTO: "Stockholm", XCSE: "Copenhagen", XHEL: "Helsinki" };
const AWAY = new Set(["New York", "Toronto", "Seoul", "Tokyo", "Shanghai", "HKSE", "Mumbai", "Other"]);
const SPACING = 12, DOT = 5, GOLDEN = Math.PI * (3 - Math.sqrt(5));

// Registry names arrive in capitals ("AASEN SPAREBANK"); show them in title case.
const titleCase = (s) => (s && s === s.toUpperCase() && /[A-Z]{4}/.test(s)
  ? s.toLowerCase().replace(/(^|[\s\-/(])(\p{L})/gu, (m, a, b) => a + b.toUpperCase()).replace(/\b(Asa|Ab|Oyj|Plc|Se|Sa|Nv|Ag)\b/g, (m) => m.toUpperCase())
  : s);
function buildUniverse(d) {
  const sig = new Map((d.signals?.companies || []).map((c) => [c.ticker, c]));
  const out = [], seen = new Set();
  for (const r of d.listing?.records || []) {
    if (seen.has(r.id)) continue; seen.add(r.id);
    out.push({ id: r.id, mic: r.mic, isin: r.isin, name: titleCase(r.name || r.id), venue: r.venue, sector: r.sector, news: r.newsRecords || 0, c: sig.get(r.id) || null });
  }
  for (const r of d.grid?.records || []) {
    if (seen.has(r.id)) continue; seen.add(r.id);
    out.push({ id: r.id, mic: r.mic, isin: r.isin, name: r.name || r.id, venue: MIC_VENUE[r.mic] || r.market || r.mic, sector: r.sector, news: r.newsRecords || 0, c: sig.get(r.id) || null, symbol: r.symbol });
  }
  for (const x of d.watch?.tickers || []) {
    if (!x?.onboarding || typeof x.ticker !== "string" || seen.has(x.ticker)) continue; seen.add(x.ticker);
    out.push({ id: x.ticker, mic:x.mic, isin:x.isin, name: x.name || x.ticker, venue: x.exchange || MIC_VENUE[x.mic] || x.mic, sector: x.sector, news: 0, c: sig.get(x.ticker) || null });
  }
  const revisions=new Map((d.onboard?.listingRevision?.rows||[]).map(r=>[r.id,r]));
  for(const u of out) if(revisions.has(u.id))Object.assign(u,revisions.get(u.id));
  const ms = new Map(eodRows(d).map((r) => [r.listingId, r]));
  for (const u of out) selectQuote(u, ms.get(u.id));
  // Scan-only symbols are fallback context when the complete registry is unavailable.
  // They must never silently increase the admitted listing count or map universe.
  if (registryIds(d) === null) for (const [t, c] of sig) if (!seen.has(t)) out.push({ id: t, name: c.name, venue: c.exchange, sector: c.sector, news: 0, c });
  return out;
}

function renderMap(d) {
  const stage = $("sw2-map-stage"), uni = buildUniverse(d), newsToday = newsCounts(d);
  if (!uni.length) { $("sw2-map").hidden = true; return; }
  const date = sessionDate(d.signals);
  $("sw2-n-all").textContent = nf(uni.length);
  $("sw2-n-all").parentElement.title = registryIds(d) === null ? "Partial available map records; complete registry unavailable" : "Unique admitted registry listings";
  $("sw2-n-watch").textContent = nf(uni.filter((u) => u.c).length);
  const reduced = matchMedia("(prefers-reduced-motion: reduce)").matches;
  let mode = "all", points = [], groups = [];
  const svg = document.createElementNS("http://www.w3.org/2000/svg", "svg");
  svg.setAttribute("class", "sw2-map-svg");
  svg.setAttribute("role", "img");
  stage.appendChild(svg);

  const move = u => date && u.c?.date === date && u.c.priceStatus !== "unavailable" ? num(u.c.changePct) : null;
  const sigOf = (u) => Math.abs(u.c?.excessSigma ?? u.c?.sigma ?? 0);

  function layout() {
    const list = mode === "all" ? uni : uni.filter((u) => u.c);
    const by = new Map();
    for (const u of list) { const key = VENUES[u.venue] ? u.venue : "Other"; if (!by.has(key)) by.set(key, []); by.get(key).push(u); }
    groups = [...by].map(([key, items]) => {
      const v = VENUES[key] || { city: "Other exchanges", side: [-1, 0] };
      const at = VENUES[key] ? project(...v.at) : project(-30, 30);
      const moves = items.map(move).filter((p) => p !== null);
      items.sort((a, b) => (b.c ? 1 : 0) - (a.c ? 1 : 0) || sigOf(b) - sigOf(a) || a.name.localeCompare(b.name));
      return { key, v, at, items, med: median(moves), scanned: moves.length, R: SPACING * 0.62 * Math.sqrt(items.length) + DOT + 6 };
    }).sort((a, b) => b.items.length - a.items.length);
    points = [];
    let halos = "", pulses = "", dots = "", names = "", labels = "", rings = "";
    groups.forEach((g, gi) => {
      halos += `<circle class="halo" cx="${g.at[0].toFixed(1)}" cy="${g.at[1].toFixed(1)}" r="${(g.R + 12).toFixed(1)}" style="--hd:${(gi * 0.3).toFixed(2)}s"/>`;
      g.items.forEach((u, i) => {
        const rr = SPACING * 0.62 * Math.sqrt(i + 0.5), a = i * GOLDEN;
        const x = g.at[0] + rr * Math.cos(a), y = g.at[1] + rr * Math.sin(a), p = move(u);
        const idx = points.push({ x, y, u, g }) - 1;
        const delay = reduced ? 0 : (0.2 + gi * 0.06 + i * 0.004).toFixed(3);
        const cls = u.c ? (p === null ? "dot stale" : "dot") : u.ms ? "dot trk msd" : "dot trk";
        if (newsToday.get(u.id)) rings += `<circle class="newsring" cx="${x.toFixed(1)}" cy="${y.toFixed(1)}" r="${DOT}"/>`;
        dots += `<circle class="${cls}" data-i="${idx}" cx="${x.toFixed(1)}" cy="${y.toFixed(1)}" r="${DOT}" style="${u.c ? `fill:${moveColor(p)};` : ""}--d:${delay}s"/>`;
        if (p !== null && sigOf(u) >= 2) pulses += `<circle class="pulse" cx="${x.toFixed(1)}" cy="${y.toFixed(1)}" r="${DOT}" style="stroke:${p >= 0 ? "var(--sw2-up)" : "var(--sw2-down)"};--d:${(Number(delay) + 0.6).toFixed(2)}s"/>`;
        names += `<text x="${(x + DOT + 1.5).toFixed(1)}" y="${y.toFixed(1)}" data-i="${idx}">${esc(shortName(u))}</text>`;
      });
      labels += `<g class="lab${g.items.length < 8 ? " minor" : ""}${AWAY.has(g.key) ? " away" : ""}" data-g="${gi}" style="--d:${reduced ? 0 : (0.5 + gi * 0.06).toFixed(2)}s"><text class="city"></text><text class="stat"></text></g>`;
    });
    svg.innerHTML = `<defs><radialGradient id="sw2-glow"><stop offset="0" stop-color="#6ca8ff" stop-opacity=".2"/><stop offset="1" stop-color="#6ca8ff" stop-opacity="0"/></radialGradient>`
      + `<linearGradient id="sw2-sweep" x1="0" x2="1"><stop offset="0" stop-color="#6ca8ff" stop-opacity="0"/><stop offset=".5" stop-color="#6ca8ff" stop-opacity=".07"/><stop offset="1" stop-color="#6ca8ff" stop-opacity="0"/></linearGradient></defs>`
      + `<image href="brand/world-equalearth-sw2.svg" x="0" y="0" width="${PROJ.w}" height="${PROJ.h}"/>`
      + `<rect class="sweep" x="-3000" y="0" width="3000" height="${PROJ.h}" fill="url(#sw2-sweep)"/>`
      + `<g class="halos">${halos}</g><g class="pulses">${pulses}</g><g class="rings">${rings}</g><g class="dots">${dots}</g><g class="names">${names}</g><g class="labels">${labels}</g>`
      + `<g class="eu-lab"><text class="city"></text><text class="stat"></text></g>`
      + `<circle class="focus" r="${DOT + 4}" visibility="hidden"/>`;
    svg.setAttribute("aria-label", `World map of ${list.length} tracked companies at ${groups.length} exchanges; companies in the hourly scan are coloured by their last daily move`);
    renderExchanges();
    applyView();
  }

  function shortName(u) { const n = titleCase(u.name).replace(/\s+(ASA|AB|A\/S|Oyj|plc|SE|SA|S\.A\.|N\.V\.|AG|Group|Holding|Holdings)\b\.?/gi, "").trim(); return n.length > 22 ? n.slice(0, 21) + "…" : n; }

  /* view: a viewBox that always matches the stage's shape, so the map fills the panel */
  let vb = null;
  const FULL = { x: 0, y: 0, w: PROJ.w, h: PROJ.h };
  const stageSize = () => { const r = stage.getBoundingClientRect(); return [Math.max(1, r.width), Math.max(1, r.height)]; };
  function homeView() {
    // Frame Ireland and Iberia to Finland and Istanbul, Trondheim to the Mediterranean.
    const pts = [[-16, 53], [-11, 39], [33, 63], [31, 40], [10, 64.5], [5, 37]].map((p) => project(...p));
    const xs = pts.map((p) => p[0]), ys = pts.map((p) => p[1]);
    return fit({ x: Math.min(...xs), y: Math.min(...ys), w: Math.max(...xs) - Math.min(...xs), h: Math.max(...ys) - Math.min(...ys) });
  }
  function fit(box) {
    const [sw, sh] = stageSize(), aspect = sw / sh;
    let w = box.w, h = box.h;
    if (w / h < aspect) w = h * aspect; else h = w / aspect;
    return clamp({ x: box.x + box.w / 2 - w / 2, y: box.y + box.h / 2 - h / 2, w, h });
  }
  function clamp(v) {
    const [sw, sh] = stageSize(), aspect = sw / sh;
    const maxW = Math.max(FULL.w, FULL.h * aspect) * 1.05;
    let w = Math.min(maxW, Math.max(70, v.w)), h = w / aspect;
    const cx = Math.min(FULL.w, Math.max(0, v.x + v.w / 2)), cy = Math.min(FULL.h, Math.max(0, v.y + v.h / 2));
    return { x: cx - w / 2, y: cy - h / 2, w, h };
  }
  function applyView() {
    if (!vb) vb = homeView();
    vb = clamp(vb);
    svg.setAttribute("viewBox", `${vb.x.toFixed(2)} ${vb.y.toFixed(2)} ${vb.w.toFixed(2)} ${vb.h.toFixed(2)}`);
    const [sw] = stageSize(), upp = vb.w / sw; // map units per screen pixel
    const r = Math.max(DOT * 0.6, Math.min(SPACING * 0.5, 4.2 * upp * Math.pow(PROJ.w / vb.w, 0.35)));
    svg.querySelectorAll(".dot,.pulse").forEach((n) => n.setAttribute("r", (n.classList.contains("trk") && !n.classList.contains("msd") ? r * 0.55 : r).toFixed(2)));
    svg.querySelectorAll(".newsring").forEach((n) => { n.setAttribute("r", (r + 2.2 * upp).toFixed(2)); n.setAttribute("stroke-width", (1.3 * upp).toFixed(2)); });
    svg.querySelector(".focus").setAttribute("r", (r + 3.5 * upp).toFixed(2));
    svg.querySelector(".focus").setAttribute("stroke-width", (2.2 * upp).toFixed(2));
    const names = svg.querySelector(".names");
    names.setAttribute("font-size", (11.5 * upp).toFixed(2));
    names.setAttribute("stroke-width", (3 * upp).toFixed(2));
    svg.classList.toggle("named", SPACING / upp >= 34);
    svg.classList.toggle("near", SPACING / upp >= 11);
    svg.classList.toggle("far", vb.w > 3200);
    const eu = svg.querySelector(".eu-lab"), [ex, ey] = project(12, 64.5), inEu = groups.filter((g) => !AWAY.has(g.key));
    const [ec, es] = eu.children;
    for (const [n, dy, fs] of [[ec, -26, 15], [es, -10, 12]]) { n.setAttribute("x", ex.toFixed(1)); n.setAttribute("y", (ey + dy * upp).toFixed(1)); n.setAttribute("text-anchor", "middle"); n.setAttribute("font-size", (fs * upp).toFixed(2)); n.setAttribute("stroke-width", (4 * upp).toFixed(2)); }
    ec.textContent = "Europe";
    es.textContent = `${inEu.reduce((n, g) => n + g.items.length, 0)} tracked · ${inEu.length} exchanges`;
    names.querySelectorAll("text").forEach((t) => { const p = points[t.dataset.i]; t.setAttribute("x", (p.x + r + 2 * upp).toFixed(1)); t.setAttribute("y", (p.y + 4 * upp).toFixed(1)); });
    svg.querySelectorAll(".lab").forEach((lab) => {
      const g = groups[lab.dataset.g], [sx, sy] = g.v.side, off = g.R + 10 * upp;
      const x = g.at[0] + sx * off, y = g.at[1] + sy * off, anchor = sx < 0 ? "end" : sx > 0 ? "start" : "middle";
      const [city, stat] = lab.children;
      city.setAttribute("x", x.toFixed(1)); city.setAttribute("y", (y - (sy > 0 ? -16 : 4) * upp).toFixed(1)); city.setAttribute("text-anchor", anchor);
      city.setAttribute("font-size", (15 * upp).toFixed(2)); city.setAttribute("stroke-width", (4 * upp).toFixed(2));
      stat.setAttribute("x", x.toFixed(1)); stat.setAttribute("y", (y + (sy > 0 ? 32 : 14) * upp).toFixed(1)); stat.setAttribute("text-anchor", anchor);
      stat.setAttribute("font-size", (12 * upp).toFixed(2)); stat.setAttribute("stroke-width", (4 * upp).toFixed(2));
      city.textContent = g.v.city;
      stat.textContent = `${g.items.length} tracked` + (g.med !== null ? ` · ${pct(g.med)}` : "");
    });
  }
  let anim = 0;
  function flyTo(target, ms = 650) {
    cancelAnimationFrame(anim);
    const from = { ...vb }, to = clamp(target), t0 = performance.now();
    if (reduced) { vb = to; return applyView(); }
    const step = (t) => {
      const k = Math.min(1, (t - t0) / ms), e = k < 0.5 ? 4 * k * k * k : 1 - Math.pow(-2 * k + 2, 3) / 2;
      vb = { x: from.x + (to.x - from.x) * e, y: from.y + (to.y - from.y) * e, w: from.w + (to.w - from.w) * e, h: from.h + (to.h - from.h) * e };
      applyView();
      if (k < 1) anim = requestAnimationFrame(step);
    };
    anim = requestAnimationFrame(step);
  }
  function zoomAt(f, mx, my) {
    const w = vb.w / f, h = vb.h / f;
    vb = clamp({ x: mx - (mx - vb.x) / f, y: my - (my - vb.y) / f, w, h });
    applyView();
  }
  const toMap = (cx, cy) => { const r = stage.getBoundingClientRect(); return [vb.x + (cx - r.left) / r.width * vb.w, vb.y + (cy - r.top) / r.height * vb.h]; };
  const toScreen = (x, y) => { const r = stage.getBoundingClientRect(); return [r.left + (x - vb.x) / vb.w * r.width, r.top + (y - vb.y) / vb.h * r.height]; };
  function nearest(cx, cy) {
    const [x, y] = toMap(cx, cy), [sw] = stageSize(), lim = (16 * vb.w / sw) ** 2;
    let best = null, bd = lim;
    for (const p of points) { const dd = (p.x - x) ** 2 + (p.y - y) ** 2; if (dd < bd) { bd = dd; best = p; } }
    return best;
  }
  const focus = () => svg.querySelector(".focus");
  function highlight(p, cx, cy) {
    if (!p) { focus().setAttribute("visibility", "hidden"); svg.style.cursor = "grab"; return hideTip(); }
    focus().setAttribute("cx", p.x); focus().setAttribute("cy", p.y); focus().setAttribute("visibility", "visible"); svg.style.cursor = "pointer";
    showTip(tipFor(p.u), cx, cy);
  }
  function tipFor(u) {
    const c = u.c;
    if (c) return `<strong>${esc(c.name)}</strong>${esc(c.ticker)} · ${esc(c.exchange)} · ${esc(c.sector)}<br><span class="m">${esc(priceText(c))} · ${esc(pct(c.changePct, 2))}</span>`
      + (num(c.excessSigma ?? c.sigma) !== null ? `<br>${esc(Math.abs(c.excessSigma ?? c.sigma).toFixed(1))}σ move · volume ${esc(nf(c.rvol, 1))}× usual` : "")
      + (c.date !== date ? `<br>Last price ${esc(day(c.date))}` : "") + newsLine(u) + "<br><em>Click to open the company</em>";
    const msLine = u.ms ? `<br><span class="m">${esc(priceText(u.ms))}</span>` + (u.ms.previous ? `<br>${esc(pct((u.ms.close / u.ms.previous.close - 1) * 100))} since ${esc(day(u.ms.previous.date))}` : "") : "";
    return `<strong>${esc(u.name)}</strong>${esc(u.venue || "")}${u.sector ? " · " + esc(u.sector) : ""}${msLine || "<br>No comparable price in the hourly scan."}`
      + newsLine(u) + (u.news ? `<br>${esc(nf(u.news))} news items stored` : "") + "<br><em>Click to open the company</em>";
  }
  const newsLine = (u) => { const n = newsToday.get(u.id); return n ? `<br><b>${n} news item${n > 1 ? "s" : ""} in the last 24 hours</b>` : ""; };
  const open = (u) => { location.href = "company-preview.html?id=" + encodeURIComponent(u.id); };

  /* pointer: drag to pan, pinch to zoom, click to open */
  const ptrs = new Map();
  let dragFrom = null, moved = 0, pinch = null;
  stage.addEventListener("pointerdown", (e) => {
    stage.setPointerCapture(e.pointerId); ptrs.set(e.pointerId, [e.clientX, e.clientY]);
    cancelAnimationFrame(anim); moved = 0;
    if (ptrs.size === 1) dragFrom = { cx: e.clientX, cy: e.clientY, vb: { ...vb } };
    if (ptrs.size === 2) { const [a, b] = [...ptrs.values()]; pinch = { d: Math.hypot(a[0] - b[0], a[1] - b[1]), vb: { ...vb }, mid: toMap((a[0] + b[0]) / 2, (a[1] + b[1]) / 2) }; dragFrom = null; }
    stage.classList.add("grabbing");
  });
  stage.addEventListener("pointermove", (e) => {
    if (!ptrs.has(e.pointerId)) { highlight(nearest(e.clientX, e.clientY), e.clientX, e.clientY); return; }
    ptrs.set(e.pointerId, [e.clientX, e.clientY]);
    if (pinch && ptrs.size === 2) {
      const [a, b] = [...ptrs.values()], f = Math.hypot(a[0] - b[0], a[1] - b[1]) / pinch.d;
      const w = pinch.vb.w / f, h = pinch.vb.h / f, [mx, my] = pinch.mid;
      vb = clamp({ x: mx - (mx - pinch.vb.x) / f, y: my - (my - pinch.vb.y) / f, w, h }); moved = 99; hideTip(); applyView(); return;
    }
    if (dragFrom) {
      const [sw] = stageSize(), k = dragFrom.vb.w / sw, dx = e.clientX - dragFrom.cx, dy = e.clientY - dragFrom.cy;
      moved = Math.max(moved, Math.hypot(dx, dy));
      if (moved > 4) { vb = clamp({ ...dragFrom.vb, x: dragFrom.vb.x - dx * k, y: dragFrom.vb.y - dy * k }); hideTip(); focus().setAttribute("visibility", "hidden"); applyView(); }
    }
  });
  const end = (e) => {
    const wasClick = ptrs.size === 1 && moved <= 4 && e.type === "pointerup";
    ptrs.delete(e.pointerId); if (ptrs.size < 2) pinch = null; if (!ptrs.size) { dragFrom = null; stage.classList.remove("grabbing"); }
    if (wasClick) { const p = nearest(e.clientX, e.clientY); if (p) { if (e.pointerType === "touch" && tip.hidden) highlight(p, e.clientX, e.clientY); else open(p.u); } }
  };
  stage.addEventListener("pointerup", end); stage.addEventListener("pointercancel", end);
  stage.addEventListener("pointerleave", () => { if (!ptrs.size) highlight(null); });
  stage.addEventListener("wheel", (e) => { e.preventDefault(); const [mx, my] = toMap(e.clientX, e.clientY); zoomAt(Math.exp(-e.deltaY * 0.0016), mx, my); hideTip(); }, { passive: false });
  stage.addEventListener("dblclick", (e) => { const [mx, my] = toMap(e.clientX, e.clientY); flyTo({ x: mx - vb.w / 4, y: my - vb.h / 4, w: vb.w / 2, h: vb.h / 2 }); });
  document.querySelector(".sw2-zoom").addEventListener("click", (e) => {
    const b = e.target.closest("button"); if (!b) return;
    if (b.dataset.zoom === "reset") return flyTo(homeView());
    if (b.dataset.zoom === "world") return flyTo(fit({ x: 0, y: PROJ.h * 0.08, w: PROJ.w, h: PROJ.h * 0.7 }), 900);
    const f = b.dataset.zoom === "in" ? 1.8 : 1 / 1.8, cx = vb.x + vb.w / 2, cy = vb.y + vb.h / 2;
    flyTo({ x: cx - vb.w / f / 2, y: cy - vb.h / f / 2, w: vb.w / f, h: vb.h / f }, 350);
  });
  addEventListener("resize", () => { if (vb) applyView(); });

  /* replay: the last 30 trading sessions of the hourly-scan companies, from their stored closes */
  const play = $("sw2-play"), panel = $("sw2-replay"), range = $("sw2-replay-range"), label = $("sw2-replay-label"), toggle = $("sw2-replay-toggle");
  const scanPts = () => points.filter((p) => p.u.c && Array.isArray(p.u.c.spark) && p.u.c.spark.length >= 3);
  let timer = 0, sessions = 0;
  const sessionLabel = (i) => {
    // spark holds the last closes in order; the newest is the company's latest session date.
    const back = sessions - 1 - i;
    if (back === 0) return day(date);
    let d = new Date(date + "T12:00:00Z"), n = back;
    while (n > 0) { d = new Date(d.getTime() - 864e5); if (d.getUTCDay() % 6) n--; }
    return "≈ " + d.toLocaleDateString("en-GB", { day: "numeric", month: "short", timeZone: "UTC" });
  };
  function paint(i) {
    let up = 0, down = 0, flat = 0;
    svg.querySelectorAll(".replay-ring").forEach((n) => n.remove());
    for (const p of scanPts()) {
      const sp = p.u.c.spark, k = sp.length - sessions + i;
      const node = svg.querySelector(`.dot[data-i="${points.indexOf(p)}"]`);
      if (!node || k < 1) continue;
      const chg = (sp[k] / sp[k - 1] - 1) * 100;
      node.style.fill = moveColor(chg);
      if (chg > 0.05) up++; else if (chg < -0.05) down++; else flat++;
      if (Math.abs(chg) >= 4) {
        const ring = document.createElementNS("http://www.w3.org/2000/svg", "circle");
        ring.setAttribute("class", "replay-ring"); ring.setAttribute("cx", p.x); ring.setAttribute("cy", p.y); ring.setAttribute("r", node.getAttribute("r"));
        ring.style.stroke = chg > 0 ? "var(--sw2-up)" : "var(--sw2-down)";
        svg.querySelector(".pulses").appendChild(ring);
      }
    }
    const total = up + down + flat || 1;
    label.innerHTML = `<b>${esc(sessionLabel(i))}</b> · session ${i} of ${sessions - 1} · <span class="u">${up} up</span> · <span class="d">${down} down</span>`;
    const bars = panel.querySelectorAll(".sw2-replay-bar i");
    bars[0].style.width = (up / total * 100) + "%"; bars[1].style.width = (flat / total * 100) + "%"; bars[2].style.width = (down / total * 100) + "%";
    range.value = String(i);
  }
  function stop() { clearInterval(timer); timer = 0; toggle.textContent = "▶"; toggle.setAttribute("aria-label", "Play"); }
  function start() {
    stop(); toggle.textContent = "❚❚"; toggle.setAttribute("aria-label", "Pause");
    timer = setInterval(() => { const i = Number(range.value) + 1; if (i > sessions - 1) { stop(); return; } paint(i); }, reduced ? 900 : 380);
  }
  function close() {
    stop(); panel.hidden = true; play.setAttribute("aria-pressed", "false"); play.textContent = "▶ Last 30 sessions";
    svg.classList.remove("replaying"); svg.querySelectorAll(".replay-ring").forEach((n) => n.remove());
    for (const p of scanPts()) { const node = svg.querySelector(`.dot[data-i="${points.indexOf(p)}"]`); if (node) node.style.fill = moveColor(p.u.c.date === date ? p.u.c.changePct : null); }
  }
  play.addEventListener("click", () => {
    if (!panel.hidden) return close();
    sessions = Math.max(0, ...scanPts().map((p) => p.u.c.spark.length));
    if (sessions < 3) return;
    range.max = String(sessions - 1);
    panel.hidden = false; play.setAttribute("aria-pressed", "true"); play.textContent = "■ Stop replay";
    svg.classList.add("replaying");
    paint(1); start();
  });
  toggle.addEventListener("click", () => (timer ? stop() : (Number(range.value) >= sessions - 1 && paint(1), start())));
  range.addEventListener("input", () => { stop(); paint(Number(range.value)); });
  document.querySelector(".sw2-seg").addEventListener("click", () => { if (!panel.hidden) close(); });

  /* exchanges: zoom to one; hovering lights it up */
  function renderExchanges() {
    $("sw2-exlist").innerHTML = groups.map((g, gi) => `<li><button type="button" data-g="${gi}"><span class="nk-dot" style="background:${g.scanned ? moveColor(g.med) : "transparent"};border:1px solid var(--nk-line-2)"></span><b>${esc(g.v.city.split(" · ")[0])}</b><span>${g.items.length}</span>${g.med !== null ? `<span class="m">${esc(pct(g.med))}</span>` : ""}</button></li>`).join("");
  }
  const lightUp = (gi) => { svg.classList.toggle("dim", gi !== null); svg.querySelectorAll(".dot").forEach((n) => n.classList.toggle("lit", gi !== null && points[n.dataset.i].g === groups[gi])); };
  $("sw2-exlist").addEventListener("pointerover", (e) => { const b = e.target.closest("button"); lightUp(b ? Number(b.dataset.g) : null); });
  $("sw2-exlist").addEventListener("pointerleave", () => lightUp(null));
  $("sw2-exlist").addEventListener("click", (e) => {
    const b = e.target.closest("button"); if (!b) return; const g = groups[b.dataset.g];
    flyTo(fit({ x: g.at[0] - g.R - 70, y: g.at[1] - g.R - 50, w: 2 * g.R + 140, h: 2 * g.R + 100 }));
  });

  /* all / hourly scan */
  document.querySelector(".sw2-seg").addEventListener("click", (e) => {
    const b = e.target.closest("button"); if (!b || b.dataset.mode === mode) return;
    mode = b.dataset.mode;
    document.querySelectorAll(".sw2-seg button").forEach((x) => x.setAttribute("aria-pressed", String(x === b)));
    layout();
  });

  /* search: fly to a company */
  const input = $("sw2-search"), results = $("sw2-results");
  let hits = [], sel = -1;
  const norm = (s) => String(s || "").toLowerCase().normalize("NFD").replace(/[̀-ͯ]/g, "");
  function drawHits() {
    results.innerHTML = hits.map((p, i) => `<li role="option" id="sw2-hit-${i}" aria-selected="${i === sel}" data-i="${i}"><b>${esc(p.u.name)}</b><span>${esc(p.u.c ? p.u.c.ticker : p.u.venue || "")}</span></li>`).join("")
      || '<li class="none">No tracked company matches</li>';
    results.hidden = !input.value.trim(); input.setAttribute("aria-expanded", String(!results.hidden));
    input.setAttribute("aria-activedescendant", sel >= 0 ? "sw2-hit-" + sel : "");
  }
  function choose(p) {
    results.hidden = true; input.setAttribute("aria-expanded", "false"); input.value = p.u.name;
    const [sw] = stageSize(), w = Math.max(70, SPACING * sw / 60);
    flyTo({ x: p.x - w / 2, y: p.y - w / 2, w, h: w });
    setTimeout(() => { const [sx, sy] = toScreen(p.x, p.y); highlight(p, sx, sy); }, reduced ? 0 : 700);
  }
  input.addEventListener("input", () => {
    const q = norm(input.value.trim()); sel = -1;
    hits = q ? points.filter((p) => norm(p.u.name).includes(q) || norm(p.u.id).includes(q) || norm(p.u.symbol).includes(q))
      .sort((a, b) => (norm(a.u.name).startsWith(q) ? 0 : 1) - (norm(b.u.name).startsWith(q) ? 0 : 1) || (b.u.c ? 1 : 0) - (a.u.c ? 1 : 0)).slice(0, 8) : [];
    drawHits();
  });
  input.addEventListener("keydown", (e) => {
    if (e.key === "ArrowDown" || e.key === "ArrowUp") { e.preventDefault(); if (hits.length) { sel = (sel + (e.key === "ArrowDown" ? 1 : -1) + hits.length) % hits.length; drawHits(); } }
    else if (e.key === "Enter" && hits.length) { e.preventDefault(); choose(hits[Math.max(0, sel)]); }
    else if (e.key === "Escape") { results.hidden = true; input.setAttribute("aria-expanded", "false"); }
  });
  results.addEventListener("pointerdown", (e) => { const li = e.target.closest("li[data-i]"); if (li) { e.preventDefault(); choose(hits[li.dataset.i]); } });
  input.addEventListener("blur", () => setTimeout(() => { results.hidden = true; input.setAttribute("aria-expanded", "false"); }, 120));

  layout();
}

/* ---------- heatmap ---------- */
function renderHeat(d) {
  const s = d.signals, box = $("sw2-heat");
  if (!s?.companies?.length) { box.innerHTML = '<p class="sw2-empty">Prices are not available right now.</p>'; return; }
  const date = sessionDate(s);
  const comparable = c => date && c.date === date && num(c.changePct) !== null && c.priceStatus !== "unavailable";
  const missing = c => "No comparable change" +
    (validSession(c.date) && num(c.close) !== null ? " · last price " + longDay(c.date) : " · price unavailable");
  const by = new Map();
  for (const c of s.companies) { if (!by.has(c.sector)) by.set(c.sector, []); by.get(c.sector).push(c); }
  const groups = [...by].map(([sector, list]) => {
    const live = list.filter(comparable);
    return { sector, list: list.sort((a, b) => (b.changePct ?? -99) - (a.changePct ?? -99)), med: median(live.map((c) => c.changePct)) };
  }).sort((a, b) => b.list.length - a.list.length);
  box.innerHTML = groups.map((g) => `<div class="sw2-sector${g.list.length >= 12 ? " sw2-sector--wide" : ""}"><div class="sw2-sector-head"><h3>${esc(g.sector)}</h3><span>${esc(pct(g.med))} · ${g.list.length}</span></div><div class="sw2-tiles">`
    + g.list.map((c) => {
      const stale = !comparable(c);
      return `<a class="sw2-tile" href="${companyUrl(c.ticker)}" data-t="${esc(c.ticker)}"${stale ? " data-stale" : ""} style="background-color:${moveColor(stale ? null : c.changePct)}" aria-label="${esc(c.name)} ${esc(stale ? missing(c) : pct(c.changePct, 2))}"><b>${esc(c.ticker.split(".")[0])}</b><span>${stale ? "–" : esc(pct(c.changePct))}</span></a>`;
    }).join("") + "</div></div>").join("");
  const byT = new Map(s.companies.map((c) => [c.ticker, c]));
  const tipFor = (c) => !comparable(c) ? `<strong>${esc(c.name)}</strong>${esc(missing(c))}` :
    `<strong>${esc(c.name)}</strong>${esc(c.ticker)} · ${esc(c.exchange)}<br><span class="m">${esc(priceText(c))} · ${esc(pct(c.changePct, 2))}</span>`
    + (num(c.excessSigma ?? c.sigma) !== null ? `<br>${esc(Math.abs(c.excessSigma ?? c.sigma).toFixed(1))}σ move · volume ${esc(nf(c.rvol, 1))}× usual` : "")
    + (c.priceStatus === "retained" ? "<br>Retained reading" : "");
  box.addEventListener("pointermove", (e) => { const a = e.target.closest(".sw2-tile"); if (!a) return hideTip(); showTip(tipFor(byT.get(a.dataset.t)), e.clientX, e.clientY); });
  box.addEventListener("pointerleave", hideTip);
  box.addEventListener("focusin", (e) => { const a = e.target.closest(".sw2-tile"); if (!a) return; const r = a.getBoundingClientRect(); showTip(tipFor(byT.get(a.dataset.t)), r.left, r.bottom); });
  box.addEventListener("focusout", hideTip);
  const rows = [...s.companies].sort((a, b) => (b.changePct ?? -99) - (a.changePct ?? -99));
  $("sw2-heat-table").innerHTML = `<div class="sw2-table-wrap"><table><thead><tr><th>Company</th><th>Sector</th><th>Exchange</th><th class="n">Latest and previous close</th><th class="n">Change</th><th class="n">σ</th><th>Date</th></tr></thead><tbody>`
    + rows.map((c) => `<tr><td><a href="${companyUrl(c.ticker)}">${esc(c.name)}</a></td><td>${esc(c.sector)}</td><td>${esc(c.exchange)}</td><td class="n">${esc(priceText(c))}</td><td class="n">${esc(pct(c.changePct, 2))}</td><td class="n">${esc(nf(c.excessSigma ?? c.sigma, 1))}</td><td>${esc(c.date)}</td></tr>`).join("")
    + "</tbody></table></div>";
}

/* ---------- movers ---------- */
function reasonFor(c, alerts) {
  const visible = x => x.identityTier !== "review_candidate" && !x.routine && !x.duplicate && !x.duplicateOf && Date.parse(x.published) <= Date.now();
  const st = (c.stories || []).find(visible) || alerts.find(a => a.kind === "news" && a.ticker === c.ticker && visible(a));
  if (st) {
    const text = st.english || st.headline;
    const u = safeUrl(st.url);
    const lang = st.english || !st.lang || st.lang === "en" ? "" : ` (${st.lang})`;
    return `<p class="why">${u ? `<a href="${esc(u)}" target="_blank" rel="noopener noreferrer">${esc(text)}</a>` : esc(text)}${esc(lang)} <span class="meta">· ${esc(st.publisher || "")} · ${esc(day(st.published))}</span></p>`;
  }
  return `<p class="why none">No company news found yet${num(c.rvol) !== null ? ` · volume ${esc(c.rvol.toFixed(1))}× usual` : ""}.</p>`;
}
function renderMovers(d) {
  const s = d.signals, box = $("sw2-movers");
  if (!s) { box.innerHTML = '<li class="sw2-empty">Not available right now.</li>'; return; }
  const rows = compared(s).filter(c => num(c.excessSigma ?? c.sigma) !== null && (!c.thin || Math.abs(c.excessSigma ?? c.sigma) >= 3))
    .sort((a, b) => Math.abs(b.excessSigma ?? b.sigma ?? 0) - Math.abs(a.excessSigma ?? a.sigma ?? 0)).slice(0, 8);
  box.innerHTML = rows.map((c) => {
    const dir = c.changePct >= 0 ? "up" : "down", sig = c.excessSigma ?? c.sigma;
    return `<li class="sw2-mover"><span class="sw2-arrow" data-dir="${dir}" aria-label="${dir}">${dir === "up" ? "▲" : "▼"}</span>`
      + `<div><a class="name" href="${companyUrl(c.ticker)}">${esc(c.name)}</a><div class="meta">${esc(c.ticker)} · ${esc(c.sector)}</div><div class="meta">${esc(priceText(c))}</div></div>`
      + `<div class="num">${esc(pct(c.changePct, 2))}<small>${esc(nf(Math.abs(sig ?? 0), 1))}σ</small></div>${reasonFor(c, s.alerts || [])}</li>`;
  }).join("") || '<li class="sw2-empty">No ranked moves for this session.</li>';
}

/* ---------- filings ---------- */
function renderFilings(d) {
  const items = [];
  for (const f of d.sec?.items || []) items.push({ t: f.published, title: `${f.name}: ${f.headline}`, url: f.url, src: "SEC EDGAR", chip: f.form, ticker: f.ticker });
  for (const f of d.nasdaq?.items || []) items.push({ t: f.published, title: f.title, url: f.url, src: "Nasdaq Nordic", chip: f.category === "Nordic exchange notices" ? "Exchange notice" : "Company release" });
  for (const f of allNews(d)) if (f.type === "disclosure" && f.identityTier === "issuer_verified") items.push({ t: f.published, title: `${f.name}: ${f.english || f.headline}`, url: f.url, src: f.publisher, chip: "Disclosure", ticker: f.ticker });
  const seen = new Set();
  const list = items.filter(x => safeUrl(x.url) && x.title && Date.parse(x.t) <= Date.now())
    .sort((a,b) => Date.parse(b.t) - Date.parse(a.t))
    .filter(x => !seen.has(x.url) && seen.add(x.url)).slice(0, 9);
  const shown = new Set(Array.from($("session-latest").querySelectorAll("a"), a => a.href));
  const distinct = list.filter(x => !shown.has(x.url));
  const release = distinct.find(x => x.chip !== "Exchange notice") || distinct[0];
  if (release) latestCard("Filing or notice", release.url, release.title, release.t, release.src);
  // Reuse the reviewed sources above. Never create an additional network request.
  const mentions = allNews(d).filter(x => isBusinessReport(x) && Date.parse(x.published) >= Date.now() - 72 * 36e5);
  const companies = new Set(mentions.filter(x => shown.has(x.url)).map(x => x.ticker));
  const wire = $("wire-more");
  wire.replaceChildren();
  for (const x of mentions) {
    if (!x.ticker || companies.has(x.ticker)) continue;
    companies.add(x.ticker);
    latestCard("Reported mention", x.url, x.english || x.headline, x.published, x.publisher, "wire-more");
    if (wire.childElementCount >= 4) break;
  }
  for (const row of distinct) {
    if (row === release) continue;
    latestCard(row.chip || "Filing", row.url, row.title, row.t, row.src, "wire-more");
    if (wire.childElementCount >= 7) break;
  }
  $("sw2-filings").innerHTML = list.map((x) => `<li><a href="${esc(x.url)}" target="_blank" rel="noopener noreferrer">${esc(x.title)}</a><span class="meta">${x.chip ? `<span class="nk-chip">${esc(x.chip)}</span>` : ""}${esc(x.src)} · ${esc(day(x.t))}${x.ticker ? ` · <a href="${companyUrl(x.ticker)}">${esc(x.ticker)}</a>` : ""}</span></li>`).join("")
    || '<li class="sw2-empty">No filings available right now.</li>';
}

/* ---------- macro small multiples ---------- */
const MACRO = ["eia:RBRTE", "fred:DGS10", "fred:DFF", "fred:UNRATE", "fred:CPIAUCSL", "fred:INDPRO", "fred:PCU483111483111", "fred:WPU1017"];
function fmtVal(v, unit) {
  if (/percent/i.test(unit)) return nf(v, 2) + "%";
  return nf(v, Math.abs(v) >= 1000 ? 0 : 2);
}
function chartCard(sr) {
  const h = (sr.history || []).filter((p) => num(p.value) !== null);
  if (h.length < 2) return "";
  const W = 300, H = 84, pad = 4;
  const vs = h.map((p) => p.value), lo = Math.min(...vs), hi = Math.max(...vs), span = hi - lo || 1;
  const x = (i) => pad + (i / (h.length - 1)) * (W - 2 * pad), y = (v) => H - pad - ((v - lo) / span) * (H - 2 * pad);
  const line = h.map((p, i) => `${i ? "L" : "M"}${x(i).toFixed(1)},${y(p.value).toFixed(1)}`).join("");
  const first = h[0], last = h[h.length - 1];
  const ch = /percent/i.test(sr.unit) ? `${last.value - first.value >= 0 ? "+" : "−"}${Math.abs(last.value - first.value).toFixed(2)} pts` : pct(((last.value - first.value) / Math.abs(first.value)) * 100);
  return `<div class="nk-card sw2-chart" data-key="${esc(sr.key)}"><h3>${esc(sr.label)}</h3>`
    + `<p class="nk-value">${esc(fmtVal(last.value, sr.unit))}</p><p class="sw2-delta">${esc(ch)} since ${esc(first.date.slice(0, 7))}</p>`
    + `<svg viewBox="0 0 ${W} ${H}" preserveAspectRatio="none" role="img" aria-label="${esc(sr.label)} from ${esc(first.date)} to ${esc(last.date)}, ${esc(lo.toFixed(2))} to ${esc(hi.toFixed(2))}">`
    + `<path class="area" d="${line}L${x(h.length - 1).toFixed(1)},${H}L${x(0).toFixed(1)},${H}Z"/><path class="line" d="${line}"/>`
    + `<line class="cross" x1="0" x2="0" y1="0" y2="${H}" visibility="hidden"/><circle class="dot" r="4" visibility="hidden"/><rect class="hit" x="0" y="0" width="${W}" height="${H}"/></svg>`
    + `<p class="nk-source">${esc(/percent/i.test(sr.unit) ? "" : sr.unit + " · ")}${esc(sr.provider === "eia" ? "U.S. EIA" : "FRED")} · latest ${esc(last.date)}</p></div>`;
}
function renderMacro(d) {
  const box = $("sw2-macro"), all = d.econ?.series || [];
  const pick = MACRO.map((k) => all.find((s) => s.key === k)).filter(Boolean);
  box.innerHTML = pick.map(chartCard).join("") || '<p class="sw2-empty">Economic series are not available right now.</p>';
  const byKey = new Map(pick.map((s) => [s.key, s]));
  box.addEventListener("pointermove", (e) => {
    const card = e.target.closest(".sw2-chart"); const svg = card?.querySelector("svg");
    if (!svg || !svg.contains(e.target)) { hideTip(); box.querySelectorAll(".cross,.dot").forEach((n) => n.setAttribute("visibility", "hidden")); return; }
    const sr = byKey.get(card.dataset.key), h = sr.history.filter((p) => num(p.value) !== null);
    const r = svg.getBoundingClientRect(), f = Math.min(1, Math.max(0, (e.clientX - r.left) / r.width));
    const i = Math.round(f * (h.length - 1)), W = 300, H = 84, pad = 4;
    const vs = h.map((p) => p.value), lo = Math.min(...vs), span = Math.max(...vs) - lo || 1;
    const px = pad + (i / (h.length - 1)) * (W - 2 * pad), py = H - pad - ((h[i].value - lo) / span) * (H - 2 * pad);
    const cross = svg.querySelector(".cross"), dot = svg.querySelector(".dot");
    cross.setAttribute("x1", px); cross.setAttribute("x2", px); cross.setAttribute("visibility", "visible");
    dot.setAttribute("cx", px); dot.setAttribute("cy", py); dot.setAttribute("visibility", "visible");
    showTip(`<strong>${esc(sr.label)}</strong>${esc(h[i].date)}<br><span class="m">${esc(fmtVal(h[i].value, sr.unit))} ${esc(/percent/i.test(sr.unit) ? "" : sr.unit)}</span>`, e.clientX, e.clientY);
  });
  box.addEventListener("pointerleave", () => { hideTip(); box.querySelectorAll(".cross,.dot").forEach((n) => n.setAttribute("visibility", "hidden")); });
}

/* ---------- commodities ---------- */
function renderComm(d) {
  const c = d.context, box = $("sw2-comm");
  const rows = [...(c?.commodities || []), ...(c?.freight || [])].filter((x) => num(x.last) !== null);
  box.innerHTML = rows.map((x) => {
    const p = num(x.yearPosition);
    return `<div class="sw2-comm"><h3>${esc(x.name)}</h3><div class="px">${esc(nf(x.last, x.last >= 1000 ? 0 : 2))}<small>${esc(x.unit || "")}</small></div>`
      + `<div class="chg">${esc(pct(x.changePct, 2))} · ${esc(day(x.date) || "Date unknown")}${x.observationStatus === "retained" ? " · retained" : ""} · ${esc(pct(x.monthPct))} 1m</div>`
      + (p !== null ? `<div class="sw2-range" role="img" aria-label="At ${p}% of its one-year range"><i style="left:${Math.min(100, Math.max(0, p))}%"></i></div><div class="sw2-range-l"><span>${esc(nf(x.yearLow, x.yearLow >= 1000 ? 0 : 2))}</span><span>1-year range</span><span>${esc(nf(x.yearHigh, x.yearHigh >= 1000 ? 0 : 2))}</span></div>` : "")
      + (x.proxy ? `<span class="sw2-proxy">ETF proxy · ${esc(x.ticker)}</span>` : "") + "</div>";
  }).join("") || '<p class="sw2-empty">Commodity prices are not available right now.</p>';
}

/* ---------- data and coverage ---------- */
function renderData(d) {
  const h = d.health || {}, nq = h.newsQuality || {}, pf = h.priceFreshness || {};
  const scope = $("sw2-price-coverage");
  if (scope) scope.innerHTML = coverageNote(d);
  else $("sw2-coverage").insertAdjacentHTML("beforebegin", coverageNote(d));
  const cov = [
    ["Coverage audit · " + (day(pf.comparisonDate) || "Date unknown"), `${nf(pf.equities?.comparable)}<small> / ${nf(pf.total)}</small>`, "Strict completed-session check · " + (pf.status === "coverage_ok" ? "coverage OK" : "see data health")],
    ["Articles in the archive", nf(nq.total), `${nf(nq.issuerLinked)} issuer-confirmed · ${nf(nq.duplicates)} duplicates removed`],
    ["SEC filings tracked", nf(d.sec?.items?.length), `${nf(d.sec?.issuers ? Object.keys(d.sec.issuers).length : null)} US issuers`],
    ["Exchange notices", nf(d.nasdaq?.items?.length), "Nasdaq Nordic RSS"],
  ];
  $("sw2-coverage").innerHTML = cov.map(([l, v, m]) => `<div class="sw2-kpi"><p class="nk-label">${esc(l)}</p><p class="nk-value">${v}</p><p class="nk-source">${esc(m)}</p></div>`).join("");
  const ds = [...(d.catalog?.datasets || [])].sort((a, b) => (b.records || 0) - (a.records || 0));
  $("sw2-datasets").innerHTML = ds.map((x) => `<div class="sw2-ds" title="${esc(x.license || "")}"><span>${esc(x.name)}</span><b>${esc(nf(x.records))}</b></div>`).join("");
}

/* ---------- mobile drawer ---------- */
function setupDrawer() {
  const btn = document.querySelector(".sw2-menu"), drawer = $("sw2-drawer");
  drawer.innerHTML = document.querySelector(".sw2-nav").innerHTML;
  drawer.querySelectorAll("[id]").forEach(node => node.removeAttribute("id"));
  document.addEventListener("click", event => {
    if (!drawer.hidden && !drawer.contains(event.target) && !btn.contains(event.target)) {
      drawer.hidden = true;
      btn.setAttribute("aria-expanded", "false");
    }
  });
  btn.addEventListener("click", () => { const open = drawer.hidden; drawer.hidden = !open; btn.setAttribute("aria-expanded", String(open)); });
  drawer.addEventListener("click", (e) => { if (e.target.closest("a")) { drawer.hidden = true; btn.setAttribute("aria-expanded", "false"); } });
}

async function snapshot() {
  const keys = Object.keys(FILES);
  const vals = await Promise.all(keys.map((k) => load(FILES[k])));
  return Object.fromEntries(keys.map((k, i) => [k, vals[i]]));
}

// Published files can arrive at different times during a Pages deployment.
// Do not swap a complete set of counters for a partial or older one.
function consistentUpdate(current, next) {
  const scope = priceScope(next);
  if (!scope || trackedCompanies(next.onboard) !== scope.companies ||
      scope.generation < current.onboard?.generation ||
      (scope.generation === current.onboard?.generation && current.onboard.payloadHash &&
       next.onboard.payloadHash !== current.onboard.payloadHash) ||
      Date.parse(next.health?.latestScan) !== Date.parse(scope.scannedAt) ||
      !Number.isSafeInteger(next.health?.newsQuality?.total) ||
      ![next.sec?.items, next.nasdaq?.items, next.econ?.series, next.open?.series,
        next.news?.items, next.catalog?.datasets].every(Array.isArray) ||
      !next.catalog.datasets.every(item => item && typeof item.name === "string" &&
        (item.license == null || typeof item.license === "string") &&
        (item.records == null || Number.isFinite(item.records)))) return false;
  return Object.keys(FILES).every(k => !current[k] || (next[k] &&
    (!Number.isFinite(Date.parse(current[k].generated)) ||
     Date.parse(next[k].generated) >= Date.parse(current[k].generated))));
}

function refreshCounters(current) {
  let busy = false;
  const status = $("sw2-refresh");
  async function refresh() {
    if (busy || document.hidden) return;
    busy = true;
    try {
      const next = await snapshot();
      if (document.hidden) return;
      if (!consistentUpdate(current, next)) throw new Error("Incomplete overview");
      const focus = document.activeElement;
      const buttons = () => Array.from($("sw2-kpis").querySelectorAll("button"));
      const index = buttons().indexOf(focus);
      // Keep the map, search, filters and their event handlers mounted.
      if (next.signals.generated !== current.signals?.generated) {
        renderHero(next);
        renderMovers(next);
      } else {
        overviewKpis(next, compared(next.signals), next.signals);
      }
      renderData(next);
      current = next;
      if (index >= 0) buttons()[index]?.focus({ preventScroll: true });
      if (status) status.hidden = true;
    } catch {
      if (status) status.hidden = false;
    } finally {
      busy = false;
    }
  }
  // A tab can alternate between hidden and visible many times in seconds.
  let lastReturn = -Infinity, pending;
  function onReturn() {
    clearTimeout(pending);
    if (document.hidden || busy) return;
    const wait = 30000 - (performance.now() - lastReturn);
    if (wait > 0) {
      pending = setTimeout(onReturn, wait);
      return;
    }
    lastReturn = performance.now();
    refresh();
  }
  document.addEventListener("visibilitychange", onReturn);
  window.addEventListener("pageshow", event => { if (event.persisted) onReturn(); });
  window.setInterval(refresh, 5 * 60 * 1000);
}

async function main() {
  setupDrawer();
  const d = await snapshot();
  for (const [fn, f] of [["hero", renderHero], ["map", renderMap], ["news", renderNewsToday], ["heat", renderHeat], ["movers", renderMovers], ["filings", renderFilings], ["macro", renderMacro], ["comm", renderComm], ["data", renderData]]) {
    try { f(d); } catch (err) { console.error("Stockwatch overview section failed:", fn, err); }
  }
  if ($("sw2-price-coverage")) refreshCounters(d);
  const target = document.getElementById(location.hash.slice(1));
  if (target && target.matches(".sw2-section, .sw2-map") && document.activeElement === document.body) target.scrollIntoView({behavior:"instant"});
}
if (typeof document !== "undefined") main();
