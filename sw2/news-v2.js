// Stockwatch news page (preview): the hourly scan's archive (data/news-store) plus the rotating
// search over every other tracked listing (data/news-universe), in one searchable list.
const $ = (id) => document.getElementById(id);
const esc = (s) => String(s ?? "").replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
const safeUrl = (u) => (/^https?:\/\//i.test(String(u || "")) ? String(u) : null);
const nf = (v) => Number(v || 0).toLocaleString("en-GB");
const norm = (s) => String(s || "").toLowerCase().normalize("NFD").replace(/[̀-ͯ]/g, "");
const titleCase = (s) => (s && s === s.toUpperCase() && /[A-Z]{4}/.test(s)
  ? s.toLowerCase().replace(/(^|[\s\-/(])(\p{L})/gu, (m, a, b) => a + b.toUpperCase()).replace(/\b(Asa|Ab|Oyj|Plc|Se|Sa|Nv|Ag)\b/g, (m) => m.toUpperCase())
  : s);
const SUFFIX_VENUE = { OL: "Oslo", ST: "Stockholm", CO: "Copenhagen", HE: "Helsinki", DE: "XETRA", PA: "Paris", MI: "Milan", VI: "Vienna", BR: "Brussels", AS: "Amsterdam", MC: "MCE", IR: "Irish", L: "London", SW: "SIX Swiss", HK: "HKSE" };
const TYPES = [["all", "All"], ["Earnings / results", "Results"], ["Dividends", "Dividends"], ["M&A", "M&A"], ["Contracts", "Contracts"], ["Guidance", "Guidance"], ["Management", "Management"], ["Capital & ownership", "Capital"], ["disclosure", "Filings"], ["General", "Other news"]];
const PAGE = 120;

async function load(path) {
  try { const r = await fetch(path, { cache: "no-cache" }); return r.ok ? await r.json() : null; } catch { return null; }
}
const dayLabel = (iso) => new Date(iso).toLocaleDateString("en-GB", { weekday: "long", day: "numeric", month: "long", year: "numeric", timeZone: "UTC" });
const timeLabel = (iso) => new Date(iso).toLocaleTimeString("en-GB", { hour: "2-digit", minute: "2-digit", timeZone: "UTC" }) + " UTC";

const state = { rows: [], q: "", period: "7d", venue: "", sector: "", type: "all", weak: false, routine: false, company: "", shown: PAGE };
const params = new URLSearchParams(location.search);
state.company = params.get("company") || "";
state.q = params.get("q") || "";

let scanVenue = new Map(), loadedMonths = new Set(), months = [];

function normalise(x, scope) {
  const venue = x.venue || scanVenue.get(x.ticker) || SUFFIX_VENUE[String(x.ticker || "").split(".").pop()] || "";
  return { id: x.id || x.url, ticker: x.ticker, name: titleCase(x.name || x.ticker), venue, sector: x.sector || "", type: x.type, category: x.category || "General",
    headline: x.headline, english: x.english, lang: x.lang, publisher: x.publisher, url: x.url, published: x.published,
    tier: x.identityTier, routine: !!x.routine, duplicate: !!(x.duplicate || x.duplicateOf), scope };
}
async function loadMonth(month) {
  if (loadedMonths.has(month)) return;
  loadedMonths.add(month);
  const [a, b] = await Promise.all([load(`data/news-store/${month}.json`), load(`data/news-universe/${month}.json`)]);
  const add = [...(a?.items || []).map((x) => normalise(x, "scan")), ...(b?.items || []).map((x) => normalise(x, "universe"))];
  const key=x=>JSON.stringify([x.ticker,x.url]);
  const have = new Set(state.rows.map(key));
  for (const x of add) if (x.url && x.published && !have.has(key(x))) { have.add(key(x)); state.rows.push(x); }
  state.rows.sort((p, q) => String(q.published).localeCompare(String(p.published)));
}
function periodRange() {
  const now = Date.now();
  if (state.period === "24h") return [now - 24 * 36e5, now + 1];
  if (state.period === "7d") return [now - 7 * 864e5, now + 1];
  if (state.period === "30d") return [now - 30 * 864e5, now + 1];
  const [y, m] = state.period.split("-").map(Number);
  return [Date.UTC(y, m - 1, 1), Date.UTC(y, m, 1)];
}
async function ensurePeriod() {
  const [from, to] = periodRange(), need = [];
  for (let t = new Date(from); t.getTime() < to; t = new Date(Date.UTC(t.getUTCFullYear(), t.getUTCMonth() + 1, 1))) need.push(t.toISOString().slice(0, 7));
  await Promise.all(need.filter((m) => months.includes(m)).map(loadMonth));
}
function matches(x, [from, to], ignoreType = false) {
  const t = Date.parse(x.published);
  if (!(t >= from && t < to)) return false;
  if (!state.weak && x.tier === "review_candidate") return false;
  if (!state.routine && x.routine) return false;
  if (x.duplicate) return false;
  if (state.company && x.ticker !== state.company && !state.related?.includes(x.ticker)) return false;
  if (state.venue && x.venue !== state.venue) return false;
  if (state.sector && x.sector !== state.sector) return false;
  if (!ignoreType && state.type !== "all" && (state.type === "disclosure" ? x.type !== "disclosure" : x.category !== state.type || x.type === "disclosure")) return false;
  if (state.q) { const q = norm(state.q); if (!norm(x.name).includes(q) && !norm(x.headline).includes(q) && !norm(x.english).includes(q) && !norm(x.ticker).includes(q)) return false; }
  return true;
}
function render() {
  const range = periodRange(), base = state.rows.filter((x) => matches(x, range, true)), rows = base.filter((x) => matches(x, range));
  const companies = new Set(rows.map((x) => x.ticker)).size;
  $("nw-count").textContent = `${nf(rows.length)} item${rows.length === 1 ? "" : "s"} · ${nf(companies)} compan${companies === 1 ? "y" : "ies"}`;
  // Type chips with counts for the current view.
  $("nw-types").innerHTML = TYPES.map(([k, l]) => {
    const n = k === "all" ? base.length : base.filter((x) => (k === "disclosure" ? x.type === "disclosure" : x.category === k && x.type !== "disclosure")).length;
    return n || k === "all" || k === state.type ? `<button type="button" data-k="${esc(k)}" aria-pressed="${k === state.type}">${esc(l)} <span>${nf(n)}</span></button>` : "";
  }).join("");
  // List grouped by day.
  let html = "", last = "";
  for (const x of rows.slice(0, state.shown)) {
    const d = x.published.slice(0, 10);
    if (d !== last) { html += `<h2 class="nw-day">${esc(dayLabel(x.published))}</h2>`; last = d; }
    const u = safeUrl(x.url), text = x.english || x.headline, lang = x.english || !x.lang || x.lang === "en" ? "" : x.lang.toUpperCase();
    const cat = x.type === "disclosure" ? "Filing" : x.category !== "General" ? x.category.replace(" / results", "") : "";
    // A story about a company without a listing here has no company page to open.
    const company = x.ticker ? `<a href="company-preview.html?id=${encodeURIComponent(x.ticker)}">${esc(x.name)}</a>` : `<span>${esc(x.name)}</span>`;
    html += `<article class="nw-item"><div class="co">${company}<span>${esc(x.venue || "")}${x.sector ? " · " + esc(x.sector) : ""}</span></div>`
      + `<a class="hl" href="${esc(u || "#")}" target="_blank" rel="noopener noreferrer">${esc(text)}</a>`
      + `<div class="meta">${cat ? `<span class="nk-chip">${esc(cat)}</span>` : ""}${lang ? `<span class="lang">${esc(lang)}</span>` : ""}${esc(x.publisher || "")} · ${esc(timeLabel(x.published))}`
      + `${x.tier === "review_candidate" ? '<span class="weak">weak name match</span>' : ""}${x.routine ? "<span>routine notice</span>" : ""}</div></article>`;
  }
  $("nw-list").innerHTML = html || '<p class="sw2-empty">Nothing matches these filters. Try a longer period, another type, or include weak matches.</p>';
  $("nw-more").hidden = rows.length <= state.shown;
  $("nw-more").textContent = `Show more (${nf(rows.length - state.shown)} left)`;
  // Most covered companies in this view.
  const count = new Map();
  for (const x of rows) if (x.ticker) { const c = count.get(x.ticker) || { name: x.name, n: 0 }; c.n++; count.set(x.ticker, c); }
  $("nw-top").innerHTML = [...count].sort((a, b) => b[1].n - a[1].n).slice(0, 15)
    .map(([t, c]) => `<li><button type="button" data-t="${esc(t)}"><span>${esc(c.name)}</span><b>${nf(c.n)}</b></button></li>`).join("") || '<li class="sw2-empty">No companies in this view.</li>';
  renderCompany();
  const url = new URL(location.href);
  for (const [k, v] of [["company", state.company], ["q", state.q]]) v ? url.searchParams.set(k, v) : url.searchParams.delete(k);
  history.replaceState(null, "", url);
}
function renderCompany() {
  const box = $("nw-company");
  if (!state.company) { box.hidden = true; return; }
  const x = state.rows.find((r) => r.ticker === state.company);
  box.hidden = false;
  box.innerHTML = `<b>${esc(x ? x.name : state.company)}</b><span>${esc(x?.venue || "")}${x?.sector ? " · " + esc(x.sector) : ""}</span>`
    + `<a href="company-preview.html?id=${encodeURIComponent(state.company)}">Company page →</a>`
    + `<a href="#" id="nw-clear">Show all companies</a>`;
  $("nw-clear").addEventListener("click", (e) => { e.preventDefault(); state.company = ""; state.shown = PAGE; render(); });
}
function options(sel, values) {
  const cur = sel.value;
  sel.innerHTML = sel.options[0].outerHTML + values.map((v) => `<option value="${esc(v)}">${esc(v)}</option>`).join("");
  sel.value = cur;
}

function setupDrawer() {
  const btn = document.querySelector(".sw2-menu"), drawer = $("sw2-drawer");
  drawer.innerHTML = document.querySelector(".sw2-nav").innerHTML;
  btn.addEventListener("click", () => { const open = drawer.hidden; drawer.hidden = !open; btn.setAttribute("aria-expanded", String(open)); });
}

async function main() {
  setupDrawer();
  const [signals, idxA, idxB] = await Promise.all([load("data/signals.json"), load("data/news-store/index.json"), load("data/news-universe/index.json")]);
  scanVenue = new Map((signals?.companies || []).map((c) => [c.ticker, c.exchange]));
  months = [...new Set([...(idxA?.months || []), ...(idxB?.months || [])].map((m) => m.month))].sort().reverse();
  const per = $("nw-period");
  per.innerHTML = `<option value="24h">Last 24 hours</option><option value="7d">Last 7 days</option><option value="30d">Last 30 days</option>`
    + months.map((m) => `<option value="${m}">${new Date(m + "-01T00:00:00Z").toLocaleDateString("en-GB", { month: "long", year: "numeric", timeZone: "UTC" })} (archive)</option>`).join("");
  if(state.company && params.get("issuer")==="1"){
    const d=await load("data/company-directory-v1.json");
    state.related=d?.companies?.find(r=>r.listingIds.includes(state.company))?.listingIds;
  }
  per.value = months.includes(params.get("month"))?params.get("month"):state.company ? "30d" : "7d";
  state.period = per.value;
  $("nw-q").value = state.q;
  await ensurePeriod();
  const stored = (idxA?.total || 0) + (idxB?.total || 0);
  $("nw-lede").textContent = `${nf(stored)} headlines and exchange disclosures stored since ${months.length ? new Date(months.at(-1) + "-01T00:00:00Z").toLocaleDateString("en-GB", { month: "long", year: "numeric", timeZone: "UTC" }) : "2026"}, for the 139 companies in the hourly scan and ${nf(idxB?.listings || 0)} more tracked listings (${nf(idxB?.checkedOnce || 0)} searched so far). Newest first, with a link to every original source.`;
  const gen = [idxA?.generated, idxB?.generated].filter(Boolean).sort().at(-1);
  if (gen) { const f = $("nw-fresh"); f.dataset.fresh = (Date.now() - Date.parse(gen)) / 36e5 < 26 ? "fresh" : "old"; f.lastElementChild.textContent = "Updated " + new Date(gen).toLocaleString("en-GB", { day: "numeric", month: "short", hour: "2-digit", minute: "2-digit", timeZone: "UTC" }) + " UTC"; }
  const refreshOptions = () => {
    options($("nw-venue"), [...new Set(state.rows.map((x) => x.venue).filter(Boolean))].sort());
    options($("nw-sector"), [...new Set(state.rows.map((x) => x.sector).filter(Boolean))].sort());
  };
  refreshOptions();
  render();
  let timer = 0;
  $("nw-q").addEventListener("input", () => { clearTimeout(timer); timer = setTimeout(() => { state.q = $("nw-q").value.trim(); state.shown = PAGE; render(); }, 150); });
  per.addEventListener("change", async () => { state.period = per.value; state.shown = PAGE; $("nw-count").textContent = "Loading…"; await ensurePeriod(); refreshOptions(); render(); });
  $("nw-venue").addEventListener("change", (e) => { state.venue = e.target.value; state.shown = PAGE; render(); });
  $("nw-sector").addEventListener("change", (e) => { state.sector = e.target.value; state.shown = PAGE; render(); });
  $("nw-weak").addEventListener("change", (e) => { state.weak = e.target.checked; render(); });
  $("nw-routine").addEventListener("change", (e) => { state.routine = e.target.checked; render(); });
  $("nw-filters").addEventListener("submit", (e) => e.preventDefault());
  $("nw-types").addEventListener("click", (e) => { const b = e.target.closest("button"); if (!b) return; state.type = b.dataset.k; state.shown = PAGE; render(); });
  $("nw-top").addEventListener("click", (e) => { const b = e.target.closest("button"); if (!b) return; state.related = null; state.company = b.dataset.t; state.shown = PAGE; render(); scrollTo({ top: 0 }); });
  $("nw-more").addEventListener("click", () => { state.shown += PAGE; render(); });
}
main();
