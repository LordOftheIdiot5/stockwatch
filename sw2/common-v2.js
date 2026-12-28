// Shared helpers for the new Stockwatch pages (workspace, stocks, and the pages that follow).
export const $ = (id) => document.getElementById(id);
export const esc = (s) => String(s ?? "").replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
export const safeUrl = (u) => (/^https?:\/\//i.test(String(u || "")) ? String(u) : null);
export const num = (v) => (typeof v === "number" && Number.isFinite(v) ? v : null);
export const nf = (v, d = 0) => (num(v) === null ? "–" : v.toLocaleString("en-GB", { minimumFractionDigits: d, maximumFractionDigits: d }));
export const pct = (v, d = 1) => (num(v) === null ? "–" : (v > 0 ? "+" : v < 0 ? "−" : "") + Math.abs(v).toFixed(d) + "%");
export const day = (iso) => { const t = Date.parse(iso); return Number.isNaN(t) ? "" : new Date(t).toLocaleDateString("en-GB", { day: "numeric", month: "short", timeZone: "UTC" }); };
export const longDay = (iso) => { const t = Date.parse(iso); return Number.isNaN(t) ? "" : new Date(t).toLocaleDateString("en-GB", { weekday: "long", day: "numeric", month: "long", year: "numeric", timeZone: "UTC" }); };
export const median = (a) => { const s = [...a].sort((x, y) => x - y); const m = s.length >> 1; return s.length ? (s.length % 2 ? s[m] : (s[m - 1] + s[m]) / 2) : null; };
export const norm = (s) => String(s || "").toLowerCase().normalize("NFD").replace(/[̀-ͯ]/g, "");
export const titleCase = (s) => (s && s === s.toUpperCase() && /[A-Z]{4}/.test(s)
  ? s.toLowerCase().replace(/(^|[\s\-/(])(\p{L})/gu, (m, a, b) => a + b.toUpperCase()).replace(/\b(Asa|Ab|Oyj|Plc|Se|Sa|Nv|Ag)\b/g, (m) => m.toUpperCase())
  : s);
export const companyUrl = (id) => "company-preview.html?id=" + encodeURIComponent(id);

export async function load(path) {
  try { const r = await fetch(path, { cache: "no-cache" }); return r.ok ? await r.json() : null; } catch { return null; }
}
export async function loadAll(map) {
  if (map.listing) map = { issuersV1: "data/company-directory-v1.json", onboard: "data/onboarding-registry.json", ...map };
  const keys = Object.keys(map), vals = await Promise.all(keys.map((k) => load(map[k])));
  return Object.fromEntries(keys.map((k, i) => [k, vals[i]]));
}

/** Orange (down) – neutral – blue (up), saturating at ±3%; the same scale as the front page. */
export function moveColor(p) {
  if (num(p) === null) return "var(--sw2-mid)";
  const k = Math.min(1, Math.abs(p) / 3);
  return `color-mix(in oklab, ${p >= 0 ? "var(--sw2-up)" : "var(--sw2-down)"} ${Math.round(18 + k * 82)}%, var(--sw2-mid))`;
}

/** The newest date most companies have a price for (the scan's own comparison date is the last closed session). */
export function validSession(date) {
  return typeof date === "string" && /^\d{4}-\d{2}-\d{2}$/.test(date) &&
    Number.isFinite(Date.parse(date)) && new Date(date).toISOString().slice(0,10) === date &&
    date <= new Date().toISOString().slice(0,10);
}
export function priced(r) {
  return !!r && r.priceStatus !== "unavailable" && validSession(r.date) &&
    Number.isFinite(r.close) && r.close > 0 && /^[A-Za-z]{3}$/.test(r.currency || "");
}
export function priorClose(r) {
  const p = r?.previous;
  return priced(r) && validSession(p?.date) && p.date < r.date && Number.isFinite(p.close) && p.close > 0 &&
    (!p.currency || p.currency === r.currency) ? p : null;
}
// Only compare completed, reported closes on the same listing. Published
// changes are rounded to two decimal places. A stale percentage must not
// survive a newer quote or be compared against a different price source.
export function closePair(r) {
  const prior = priorClose(r);
  if (!prior || r.sessionComplete !== true || r.priceStatus !== "reported" || num(r.changePct) === null ||
      !r.ticker || prior.sessionComplete === false || (prior.priceStatus != null && prior.priceStatus !== "reported")) return null;
  if (["ticker", "listingId", "isin", "mic", "exchange", "shareClass"].some(key => prior[key] && prior[key] !== r[key])) return null;
  const source = r.source || r.src, previousSource = prior.source || prior.src;
  if (source && previousSource && source !== previousSource) return null;
  const change = 100 * (r.close / prior.close - 1);
  return Math.abs(change - r.changePct) <= 0.005001 ? prior : null;
}

export function comparisonSample(signals) {
  const scan = Array.isArray(signals?.companies) ? signals.companies : [];
  const dates = new Map(), tickers = new Set(), duplicates = new Set();
  for (const r of scan) {
    if (tickers.has(r?.ticker)) duplicates.add(r?.ticker);
    tickers.add(r?.ticker);
  }
  for (const r of scan) {
    const prior = closePair(r);
    if (!prior || duplicates.has(r.ticker)) continue;
    const key = r.date + "/" + prior.date;
    if (!dates.has(key)) dates.set(key, []);
    dates.get(key).push(r);
  }
  // Prefer the latest common interval with substantial scan coverage.
  const rows = [...dates].sort(([a],[b]) => b.localeCompare(a))
    .find(([,group]) => group.length >= scan.length * 0.3)?.[1] || [];
  const eligible = new Set(rows);
  return { rows, date: rows[0]?.date || null, previous: rows[0]?.previous.date || null,
    total: scan.length, includes: r => eligible.has(r) };
}

// Keep the cursor in the input, including when a touch or pointer selects a hit.
export function bindPicker(input, list, find, add, empty) {
  let hits = [], position = -1;
  input.setAttribute("role", "combobox");
  input.setAttribute("aria-controls", list.id);
  input.setAttribute("aria-autocomplete", "list");
  list.setAttribute("role", "listbox");
  function close() {
    position = -1;
    list.hidden = true;
    input.setAttribute("aria-expanded", "false");
    input.removeAttribute("aria-activedescendant");
  }
  function search() {
    close();
    const q = norm(input.value.trim());
    if (!q) return;
    hits = find(q);
    list.innerHTML = hits.map((u, i) => `<li role="option" aria-selected="false" id="${list.id}-${i}" data-i="${i}"><b>${esc(u.name)}</b><span>${esc(u.venue)}</span></li>`).join("") ||
      `<li class="none" role="presentation">${esc(empty)}</li>`;
    list.hidden = false;
    input.setAttribute("aria-expanded", "true");
  }
  function select(index) {
    if (list.hidden || !hits[index]) return;
    add(hits[index]);
    input.value = "";
    close();
  }
  input.addEventListener("input", search);
  input.addEventListener("blur", close);
  input.addEventListener("keydown", e => {
    if (e.isComposing) return;
    if (e.key === "Escape" && !list.hidden) { e.preventDefault(); close(); return; }
    if (e.key === "Enter" && !list.hidden) { e.preventDefault(); select(Math.max(0, position)); return; }
    if (e.key !== "ArrowDown" && e.key !== "ArrowUp") return;
    if (list.hidden) search();
    if (list.hidden || !hits.length) return;
    e.preventDefault();
    position = e.key === "ArrowDown" ? (position + 1) % hits.length : (position <= 0 ? hits.length - 1 : position - 1);
    [...list.children].forEach((li,i) => {
      li.setAttribute("aria-selected", String(i === position));
      li.style.outline = i === position ? "2px solid currentColor" : "";
      li.style.outlineOffset = "-2px";
    });
    input.setAttribute("aria-activedescendant", list.children[position].id);
    list.children[position].scrollIntoView({ block: "nearest" });
  });
  list.addEventListener("mousedown", e => e.preventDefault());
  list.addEventListener("click", e => {
    const item = e.target.closest("li[data-i]");
    if (item) select(Number(item.dataset.i));
  });
  close();
}

// Some scan prices are binary32 values expanded to JavaScript doubles.
// Use the shortest decimal that converts back to the identical source value.
function displayPrice(n) {
  if (Math.fround(n) === n) {
    for (let digits = 1; digits <= 9; digits++) {
      const candidate = Number(n.toPrecision(digits));
      if (Math.fround(candidate) === n) return candidate;
    }
  }
  return n;
}
export const quoteNumber = n => displayPrice(n).toLocaleString("en-GB", {maximumSignificantDigits: 9});
export function priceText(r) {
  if (!priced(r)) return "Price unavailable";
  const prev = priorClose(r);
  const status = r.priceStatus === "retained" ? (r.src ? "Retained · " + r.src : "Retained") : r.src || (r.sessionComplete ? "Close" : "Latest");
  return status + " · " + day(r.date) + " · " + quoteNumber(r.close) + " " + r.currency +
    (prev ? " · Prev close " + quoteNumber(prev.close) + " (" + day(prev.date) + ")" : " · Prev close unavailable");
}

// Keep each observation and its own comparison together. Never splice two venues.
export function selectQuote(u, eod) {
  if (!priced(u.c)) u.c = null;
  if (priced(eod) && (!eod.inventoryIsin || eod.inventoryIsin === u.isin) && u.id === eod.listingId && (!u.mic || !eod.mic || u.mic === eod.mic) &&
      (!u.c || (u.c.currency === eod.currency && u.c.date < eod.date))) {
    u.c = null;
    u.ms = eod;
  }
}

export function sessionDate(s) {
  const count = new Map();
  for (const c of s?.companies || []) if (validSession(c.date) && c.priceStatus !== "unavailable" && num(c.changePct) !== null) count.set(c.date, (count.get(c.date) || 0) + 1);
  const total = [...count.values()].reduce((a, b) => a + b, 0);
  const major = [...count].sort((a, b) => b[0].localeCompare(a[0])).find(([, n]) => n >= total * 0.3);
  return major ? major[0] : validSession(s?.marketComparisonDate) ? s.marketComparisonDate : null;
}

/**
 * The one session label every top area shows (F2): which session, whether it has closed,
 * the source and the scan time. A session newer than the scan's last completed session
 * (marketComparisonDate) is still trading; prices then are the latest delayed ones.
 */
export function sessionLabel(s, date = sessionDate(s)) {
  const closed = s?.marketComparisonDate || "";
  const t = Date.parse(s?.generated);
  const at = Number.isNaN(t) ? "time unknown"
    : new Date(t).toLocaleString("en-GB", { day: "numeric", month: "short", hour: "2-digit", minute: "2-digit", timeZone: "UTC" }) + " UTC";
  const src = " · hourly price scan, " + at;
  if (date && closed && date > closed) return "Session snapshot · " + longDay(date) + src;
  if (!date) return "Session unavailable" + src;
  const partial = s?.companies?.some(c => c.date===date && c.sessionComplete===false);
  return (partial || !closed ? "Session snapshot · " : "Market close · ") + longDay(date) + src;
}

const MIC_VENUE = { XETR: "XETRA", XSWX: "SIX Swiss", XZAG: "Zagreb", XIST: "Istanbul", XNYS: "New York", XNAS: "New York", XKRX: "Seoul", XTKS: "Tokyo", XSHG: "Shanghai", XNSE: "Mumbai", XTSE: "Toronto" };
/** End-of-day closes for listings the hourly scan does not price, newest per listing, with their source:
 * Cboe Europe (CEUX order-book close; End of Day Data, Cboe named) and Marketstack (free plan). */
// The spread feed already contains individual observations for these exact
// listings. Never derive a close from a ratio, another class or another venue.
const pairListings = [
  ["ATCO", "ST", "XSTO", "SEK"], ["ERIC", "ST", "XSTO", "SEK"],
  ["SKF", "ST", "XSTO", "SEK"], ["MAERSK", "CO", "XCSE", "DKK"]
];
export function pairReferences(context) {
  const rows = [];
  if (!Array.isArray(context?.shareClasses)) return rows;
  for (const [base, suffix, mic, currency] of pairListings) {
    const matches = context.shareClasses.filter(p => p?.a === base+"-A."+suffix && p.b === base+"-B."+suffix);
    if (matches.length !== 1) continue;
    const p = matches[0], date = p.priceDate;
    const retained = p.observationStatus === "retained";
    if (p.currency !== currency || !validSession(date) || (!retained && (p.observationStatus !== "reported" ||
        p.latestPairEligible !== true || p.aLatestDate !== date || p.bLatestDate !== date))) continue;
    for (const side of ["a","b"]) {
      const r = {listingId:"ref:"+mic+":"+base+" "+side.toUpperCase(), mic, date, currency,
        close:p[side+"Price"], src:"Share class", priceStatus:retained ? "retained" : "reported", reference:true};
      if (!priced(r)) continue;
      const move = p[side+"DailyMove"];
      if (move?.date === date && move.method === "individual_daily_closes") {
        r.previous = priorClose({...r, previous:{date:move.previousDate,close:move.previousClose}});
      }
      rows.push(r);
    }
  }
  return rows;
}
export function quoteLink(u) {
  const sym = u?.quoteSymbol;
  return typeof sym === "string" && /^[A-Z0-9-]{1,32}\.(OL|ST|CO|AS|HE)$/.test(sym)
    ? "https://finance.yahoo.com/quote/" + encodeURIComponent(sym) + "/" : null;
}

export function eodRows(d) {
  const by = new Map();
  for (const [doc, src] of [[d.ms, "Marketstack"], [d.en, "Euronext"], [d.us, "Tiingo"], [d.no, "EODHD"], [d.as, "Naver Finance"], [d.ca, "TMX Money"], [d.hr, "Zagreb Stock Exchange"], [d.ni, "NSE"], [d.cb, "Cboe Europe"]]) for (const r of doc?.rows || []) {
    if (!priced(r) || typeof r.listingId !== "string" || (src === "Cboe Europe" && r.date !== doc.session)) continue;
    const o = by.get(r.listingId);
    if (!o || o.date < r.date) by.set(r.listingId, { ...r, src, previous: priorClose(r) });
  }
  const cb = d.cb;
  if (cb?.source === "Cboe Europe" && validSession(cb.session) && Array.isArray(cb.retained)) {
    for (const r of cb.retained) {
      if (!priced(r) || !r.listingId || !r.mic || r.date > cb.session) continue;
      const o = by.get(r.listingId);
      if (!o || (o.date < r.date && o.currency === r.currency)) {
        by.set(r.listingId, {...r, src:"Cboe Europe", priceStatus:"retained", previous:priorClose(r)});
      }
    }
  }
  for (const r of pairReferences(d.context)) {
    const o = by.get(r.listingId);
    if (!o || (o.mic === r.mic && o.currency === r.currency && o.date < r.date)) by.set(r.listingId,r);
  }
  return [...by.values()];
}
/** One line on where an end-of-day close comes from. */
export const eodNote = (r) => r?.reference
  ? "Individual daily observation from the Stockwatch share-class feed (Yahoo Finance). It may change during trading."
  : r?.src === "NSE"
  ? "Official closing price from NSE (source: National Stock Exchange of India). Collected once a day. Not a live quote."
  : r?.src === "Zagreb Stock Exchange"
  ? "Closing price from the Zagreb Stock Exchange (source: Zagreb Stock Exchange). Collected once a day. Not a live quote."
  : r?.src === "TMX Money"
  ? "End-of-day close from TMX Money (source: TMX Group). Collected once a day. Not a live quote."
  : r?.src === "Naver Finance"
  ? "End-of-day close from Naver Finance (source: Naver Finance). Collected once a day. Not a live quote."
  : r?.src === "EODHD"
  ? "End-of-day close from EODHD (source: EODHD). Collected once a day. Not a live quote."
  : r?.src === "Tiingo"
  ? "End-of-day close from Tiingo (source: Tiingo). Collected once a day. Not a live quote."
  : r?.src === "Euronext"
  ? "Official closing price from Euronext (source: Euronext). Collected once a day. Not a live quote."
  : r?.src === "Cboe Europe"
  ? "End-of-day close on Cboe Europe (source: Cboe Europe). Cboe's close for this listing, not the primary exchange's official close. Not a live quote."
  : "End-of-day close from Marketstack. This listing is refreshed about every 3–4 weeks (free plan), so the close can be weeks old. Not a live quote.";
/** Every tracked listing with whatever we may show for it: scan price (c), end-of-day close (ms, Cboe or Marketstack), annual figures (fund). */
// Projection emitted by the signature-verified sync. Do not mix deployment generations.
export function companyIndex(d) {
  const x = d.issuersV1, s = d.onboard, rows = x?.companies, c = s?.companyCoverage;
  if (!s?.signed || !c || x?.schema !== 1 || x.payloadHash !== s.payloadHash ||
      x.generation !== s.generation || c.generation !== s.generation || !Array.isArray(rows) ||
      c.listed + c.unlisted !== rows.length || c.total !== rows.length ||
      rows.filter(r => r?.kind === "listed").length !== c.listed ||
      rows.filter(r => r?.kind === "unlisted").length !== c.unlisted) return null;
  const keys = new Set();
  for (const r of rows) {
    if (!r.name || !r.id || !Array.isArray(r.listingIds) || !Array.isArray(r.aliases) ||
        (r.kind === "listed" ? r.listingIds[0] !== r.id : !r.id.startsWith("unlisted:") || r.listingIds.length)) return null;
    for (const id of r.listingIds.length ? r.listingIds : [r.id]) {
      if (!id || keys.has(id)) return null;
      keys.add(id);
    }
  }
  return rows;
}

export function universe(d, includeUnlisted = false) {
  const sig = new Map((d.signals?.companies || []).map((c) => [c.ticker, c]));
  const out = new Map();
  for (const r of d.listing?.records || []) out.set(r.id, { ...r, name: titleCase(r.name || r.id), c: sig.get(r.id) || null });
  for (const r of d.grid?.records || []) if (!out.has(r.id)) out.set(r.id, { ...r, name: titleCase(r.name), venue: MIC_VENUE[r.mic] || r.market, group: "expansion", c: null });
  for (const [t, c] of sig) if (!out.has(t)) out.set(t, { id: t, name: c.name, venue: c.exchange, sector: c.sector, group: "monitored", c });
  const directory = companyIndex(d);
  if (directory) {
    const current = new Map(out);
    out.clear();
    for (const issuer of directory) {
      if (issuer.kind === "unlisted") {
        if (includeUnlisted) out.set(issuer.id, { ...issuer, issuer, venue: "Unlisted", group: "unlisted", c: null });
        continue;
      }
      for (const id of issuer.listingIds) {
        const u = current.get(id) || { id, group: "registry", c: sig.get(id) || null };
        if (id === issuer.id) {
          u.name = issuer.name;
          u.sector = issuer.sector || u.sector;
          u.isin = issuer.isin || u.isin;
          u.mic = issuer.mic || u.mic;
          u.venue ||= MIC_VENUE[u.mic] || u.mic;
        }
        u.issuer = issuer;
        u.name ||= id;
        out.set(id, u);
      }
    }
  }
  const closes = new Map(eodRows(d).map(r => [r.listingId,r]));
  for (const u of out.values()) {
    if (u.kind === "unlisted") continue;
    const ref = d.signals?.referenceSymbols?.[u.id];
    if (ref && ref.mic === u.mic && titleCase(ref.name) === u.name) {
      u.quoteSymbol = ref.symbol;
      u.quoteSegment = ref.segment;
    }
    selectQuote(u, closes.get(u.id));
  }
  for (const f of [...(d.sec?.companies || []), ...(d.fund?.companies || [])]) for (const id of f.listingIds) { const u = out.get(id); if (u && !u.fund) u.fund = f; }
  return [...out.values()];
}

/** Watchlist: the same browser storage the classic pages use, so saved companies carry over. */
const FAV_KEY = "stockwatch-v4-favorites";
export const favorites = {
  get() { try { return new Set(JSON.parse(localStorage.getItem(FAV_KEY) || "[]")); } catch { return new Set(); } },
  toggle(id) { const f = this.get(); f.has(id) ? f.delete(id) : f.add(id); try { localStorage.setItem(FAV_KEY, JSON.stringify([...f])); } catch { /* private mode */ } return f.has(id); },
};

/** Tooltip shared by charts and tiles. */
export function tooltip() {
  let el = $("sw2-tip");
  if (!el) { el = document.createElement("div"); el.id = "sw2-tip"; el.className = "sw2-tip"; el.setAttribute("role", "tooltip"); el.hidden = true; document.body.appendChild(el); }
  return {
    show(html, x, y) { el.innerHTML = html; el.hidden = false; const w = el.offsetWidth, h = el.offsetHeight; el.style.left = Math.min(innerWidth - w - 8, Math.max(8, x + 14)) + "px"; el.style.top = (y + h + 20 > innerHeight ? y - h - 12 : y + 16) + "px"; },
    hide() { el.hidden = true; },
  };
}

/** Small sparkline from a list of numbers. */
export function spark(values, w = 120, h = 32) {
  const v = (values || []).filter((x) => num(x) !== null);
  if (v.length < 2) return "";
  const lo = Math.min(...v), hi = Math.max(...v), span = hi - lo || 1, up = v[v.length - 1] >= v[0];
  const d = v.map((y, i) => `${i ? "L" : "M"}${(i / (v.length - 1) * w).toFixed(1)},${(h - 2 - (y - lo) / span * (h - 4)).toFixed(1)}`).join("");
  return `<svg class="sw2-spark ${up ? "up" : "down"}" viewBox="0 0 ${w} ${h}" preserveAspectRatio="none" aria-hidden="true"><path d="${d}"/></svg>`;
}

/** Line chart with a hover crosshair. points: [{date, value}] */
export function lineChart(host, points, { unit = "", label = "" } = {}) {
  const pts = (points || []).filter((p) => num(p.value) !== null && p.date);
  if (pts.length < 2) { host.innerHTML = '<p class="sw2-empty">Not enough observations to draw.</p>'; return; }
  const W = 800, H = 260, P = { l: 52, r: 12, t: 12, b: 26 };
  const vs = pts.map((p) => p.value), lo = Math.min(...vs), hi = Math.max(...vs), span = hi - lo || 1;
  const x = (i) => P.l + (i / (pts.length - 1)) * (W - P.l - P.r), y = (v) => P.t + (1 - (v - lo) / span) * (H - P.t - P.b);
  const d = pts.map((p, i) => `${i ? "L" : "M"}${x(i).toFixed(1)},${y(p.value).toFixed(1)}`).join("");
  const ticks = [lo, lo + span / 2, hi];
  const fmt = (v) => (Math.abs(v) >= 1000 ? nf(v, 0) : nf(v, 2));
  host.innerHTML = `<svg class="sw2-line" viewBox="0 0 ${W} ${H}" role="img" aria-label="${esc(label)}: ${esc(pts[0].date)} to ${esc(pts.at(-1).date)}, ${esc(fmt(lo))} to ${esc(fmt(hi))} ${esc(unit)}">`
    + ticks.map((t) => `<line class="grid" x1="${P.l}" x2="${W - P.r}" y1="${y(t)}" y2="${y(t)}"/><text class="ax" x="${P.l - 6}" y="${y(t) + 4}" text-anchor="end">${esc(fmt(t))}</text>`).join("")
    + `<text class="ax" x="${P.l}" y="${H - 6}">${esc(pts[0].date)}</text><text class="ax" x="${W - P.r}" y="${H - 6}" text-anchor="end">${esc(pts.at(-1).date)}</text>`
    + `<path class="area" d="${d}L${x(pts.length - 1)},${H - P.b}L${P.l},${H - P.b}Z"/><path class="ln" d="${d}"/>`
    + `<line class="cross" y1="${P.t}" y2="${H - P.b}" visibility="hidden"/><circle class="pt" r="5" visibility="hidden"/><rect class="hit" x="${P.l}" y="0" width="${W - P.l - P.r}" height="${H}"/></svg>`;
  const svg = host.querySelector("svg"), tip = tooltip(), cross = svg.querySelector(".cross"), pt = svg.querySelector(".pt");
  const at = (e) => { const r = svg.getBoundingClientRect(); const f = ((e.clientX - r.left) / r.width * W - P.l) / (W - P.l - P.r); return Math.max(0, Math.min(pts.length - 1, Math.round(f * (pts.length - 1)))); };
  svg.addEventListener("pointermove", (e) => {
    const i = at(e), cx = x(i), cy = y(pts[i].value);
    cross.setAttribute("x1", cx); cross.setAttribute("x2", cx); cross.setAttribute("visibility", "visible");
    pt.setAttribute("cx", cx); pt.setAttribute("cy", cy); pt.setAttribute("visibility", "visible");
    tip.show(`<strong>${esc(pts[i].date)}</strong><span class="m">${esc(fmt(pts[i].value))} ${esc(unit)}</span>`, e.clientX, e.clientY);
  });
  svg.addEventListener("pointerleave", () => { cross.setAttribute("visibility", "hidden"); pt.setAttribute("visibility", "hidden"); tip.hide(); });
}

/** Fixed order for compared series (validated for colour-blind separation on the dark surface). */
export const SERIES_COLORS = ["#3d95e0", "#c2841c", "#27a07a", "#b874d0"];

/**
 * Several series on one shared x axis, with a crosshair that lists every value.
 * labels: x labels (dates or "−29 d" style); series: [{name, values}] aligned to labels (null = no value).
 */
export function multiChart(host, labels, series, { unit = "", base = null } = {}) {
  const all = series.flatMap((s) => s.values.filter((v) => num(v) !== null));
  if (labels.length < 2 || !all.length) { host.innerHTML = '<p class="sw2-empty">Not enough shared observations to draw.</p>'; return; }
  const W = 800, H = 300, P = { l: 56, r: 16, t: 14, b: 28 };
  let lo = Math.min(...all), hi = Math.max(...all);
  if (base !== null) { lo = Math.min(lo, base); hi = Math.max(hi, base); }
  const span = hi - lo || 1; lo -= span * 0.04; hi += span * 0.04;
  const x = (i) => P.l + (i / (labels.length - 1)) * (W - P.l - P.r), y = (v) => P.t + (1 - (v - lo) / (hi - lo)) * (H - P.t - P.b);
  const fmt = (v) => (Math.abs(v) >= 1000 ? nf(v, 0) : nf(v, Math.abs(v) >= 100 ? 1 : 2));
  const path = (vals) => { let d = "", pen = false; vals.forEach((v, i) => { if (num(v) === null) { pen = false; return; } d += `${pen ? "L" : "M"}${x(i).toFixed(1)},${y(v).toFixed(1)}`; pen = true; }); return d; };
  const ticks = [0, 0.25, 0.5, 0.75, 1].map((f) => lo + (hi - lo) * f);
  const mid = Math.floor((labels.length - 1) / 2);
  host.innerHTML = `<ul class="sw2-legend">${series.map((s, i) => `<li><i style="background:${SERIES_COLORS[i]}"></i>${esc(s.name)}</li>`).join("")}</ul>`
    + `<svg class="sw2-line sw2-multi" viewBox="0 0 ${W} ${H}" role="img" aria-label="${esc(series.map((s) => s.name).join(", "))}: ${esc(labels[0])} to ${esc(labels.at(-1))}">`
    + ticks.map((t) => `<line class="grid" x1="${P.l}" x2="${W - P.r}" y1="${y(t)}" y2="${y(t)}"/><text class="ax" x="${P.l - 6}" y="${y(t) + 4}" text-anchor="end">${esc(fmt(t))}</text>`).join("")
    + (base !== null ? `<line class="base" x1="${P.l}" x2="${W - P.r}" y1="${y(base)}" y2="${y(base)}"/>` : "")
    + `<text class="ax" x="${P.l}" y="${H - 8}">${esc(labels[0])}</text>`
    + (labels.length > 2 ? `<text class="ax" x="${x(mid)}" y="${H - 8}" text-anchor="middle">${esc(labels[mid])}</text>` : "")
    + `<text class="ax" x="${W - P.r}" y="${H - 8}" text-anchor="end">${esc(labels.at(-1))}</text>`
    + series.map((s, i) => `<path class="ml" style="stroke:${SERIES_COLORS[i]}" d="${path(s.values)}"/>`).join("")
    + `<line class="cross" y1="${P.t}" y2="${H - P.b}" visibility="hidden"/>`
    + series.map((s, i) => `<circle class="pt" data-i="${i}" r="4.5" style="fill:${SERIES_COLORS[i]}" visibility="hidden"/>`).join("")
    + `<rect class="hit" x="${P.l}" y="0" width="${W - P.l - P.r}" height="${H}"/></svg>`;
  const svg = host.querySelector("svg"), tip = tooltip(), cross = svg.querySelector(".cross"), dots = [...svg.querySelectorAll(".pt")];
  svg.addEventListener("pointermove", (e) => {
    const r = svg.getBoundingClientRect(), f = ((e.clientX - r.left) / r.width * W - P.l) / (W - P.l - P.r);
    const i = Math.max(0, Math.min(labels.length - 1, Math.round(f * (labels.length - 1)))), cx = x(i);
    cross.setAttribute("x1", cx); cross.setAttribute("x2", cx); cross.setAttribute("visibility", "visible");
    dots.forEach((d, k) => { const v = series[k].values[i]; if (num(v) === null) { d.setAttribute("visibility", "hidden"); return; } d.setAttribute("cx", cx); d.setAttribute("cy", y(v)); d.setAttribute("visibility", "visible"); });
    tip.show(`<strong>${esc(labels[i])}</strong>` + series.map((s, k) => `<span class="m"><i style="background:${SERIES_COLORS[k]}"></i>${esc(s.name)}: ${num(s.values[i]) === null ? "–" : esc(fmt(s.values[i])) + (unit ? " " + esc(unit) : "")}</span>`).join(""), e.clientX, e.clientY);
  });
  svg.addEventListener("pointerleave", () => { cross.setAttribute("visibility", "hidden"); dots.forEach((d) => d.setAttribute("visibility", "hidden")); tip.hide(); });
}

/** Phone menu drawer, filled from the shared menu. */
export function drawer() {
  const btn = document.querySelector(".sw2-menu"), dr = $("sw2-drawer"), nav = document.querySelector(".sw2-nav");
  if (!btn || !dr || !nav) return;
  dr.innerHTML = nav.innerHTML;
  btn.addEventListener("click", () => { const open = dr.hidden; dr.hidden = !open; btn.setAttribute("aria-expanded", String(open)); });
}
export function fresh(el, iso) {
  if (!el || !iso) return;
  el.dataset.fresh = (Date.now() - Date.parse(iso)) / 36e5 < 26 ? "fresh" : "old";
  el.lastElementChild.textContent = "Updated " + new Date(iso).toLocaleString("en-GB", { day: "numeric", month: "short", hour: "2-digit", minute: "2-digit", timeZone: "UTC" }) + " UTC";
}

export function priceCell(r) {
  if (!priced(r)) return '<span class="muted">Price unavailable</span>';
  const prev = priorClose(r);
  const state = r.priceStatus === "retained" ? (r.src ? "Retained · " + r.src : "Retained") : r.src || (r.sessionComplete ? "Close" : "Latest");
  return esc(quoteNumber(r.close)) + ' ' + esc(r.currency) + '<small style="display:block">' + esc(state) + ' · ' + esc(day(r.date)) +
    '</small><small style="display:block">' + (prev ? 'Prev ' + esc(quoteNumber(prev.close)) + ' · ' + esc(day(prev.date)) : 'Prev unavailable') + '</small>';
}
