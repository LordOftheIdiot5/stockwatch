// Market workspace (new design): watchlist, snapshot, movers, sectors, indices, economic chart, coverage, filings.
import { quoteLink, priceCell, $, esc, num, nf, pct, day, longDay, median, norm, companyUrl, loadAll, moveColor, sessionDate, sessionLabel, universe, favorites, spark, lineChart, drawer, fresh, safeUrl } from "./common-v2.js?v=2h10";

const COVERAGE = "https://stockwatch-nasdaq-display.gauchovidar.workers.dev/coverage-summary-v2";

function renderWatch(all, newsCount) {
  const favs = favorites.get();
  const rows = all.filter((u) => favs.has(u.id) || (u.c && favs.has(u.c.ticker)));
  $("ws-watch-n").textContent = rows.length ? `${rows.length} saved in this browser` : "";
  $("ws-watch").innerHTML = rows.length ? `<table class="cp-table ws-wtable"><tbody>${rows.map((u) => {
    const c = u.c, move = c && num(c.changePct) !== null ? c.changePct : null;
    const price = !c && !u.ms && quoteLink(u)
      ? `<a href="${esc(quoteLink(u))}" target="_blank" rel="noopener noreferrer">View price ↗ · Yahoo</a>`
      : priceCell(c || u.ms);
    return `<tr><td><button type="button" class="star on" data-fav="${esc(u.id)}" aria-label="Remove ${esc(u.name)} from the watchlist">★</button></td>`
      + `<td><a href="${companyUrl(u.id)}">${esc(u.name)}</a><span>${esc(u.venue || "")}</span></td><td class="n">${price}</td>`
      + `<td class="n">${move !== null ? `<b style="color:${move >= 0 ? "var(--nk-up)" : "var(--nk-down)"}">${esc(pct(move, 2))}</b>` : ""}</td>`
      + `<td class="hide-s">${c ? spark(c.spark) : ""}</td><td class="n hide-s">${newsCount.get(u.id) ? nf(newsCount.get(u.id)) + " news" : ""}</td></tr>`;
  }).join("")}</tbody></table>`
    : '<p class="sw2-empty">No saved companies yet. Add one above, or press ★ on any company in <a href="stocks-v2.html">Stocks &amp; sectors</a>. Saved companies stay in this browser.</p>';
}

function setupAdd(all, refresh) {
  const input = $("ws-add"), list = $("ws-add-results");
  let hits = [];
  input.addEventListener("input", () => {
    const q = norm(input.value.trim());
    hits = q ? all.filter((u) => norm(u.name).includes(q) || norm(u.issuer?.aliases?.join(" ")).includes(q) || norm(u.id).includes(q) || norm(u.c?.ticker).includes(q)).slice(0, 8) : [];
    list.innerHTML = hits.map((u, i) => `<li role="option" data-i="${i}"><b>${esc(u.name)}</b><span>${esc(u.venue || "")}</span></li>`).join("") || (q ? '<li class="none">No tracked company matches</li>' : "");
    list.hidden = !q;
  });
  const add = (u) => { if (!u) return; if (!favorites.get().has(u.id)) favorites.toggle(u.id); input.value = ""; hits = []; list.hidden = true; refresh(); };
  list.addEventListener("mousedown", (e) => e.preventDefault()); // keep focus so blur does not hide the list first
  list.addEventListener("click", (e) => { const li = e.target.closest("li[data-i]"); if (li) add(hits[li.dataset.i]); });
  input.addEventListener("keydown", (e) => { if (e.key === "Enter") { e.preventDefault(); add(hits[0]); } if (e.key === "Escape") list.hidden = true; });
  input.addEventListener("blur", () => setTimeout(() => { list.hidden = true; }, 150));
}

function renderSnapshot(s) {
  const date = sessionDate(s), rows = (s.companies || []).filter((c) => c.priceStatus !== "unavailable" && c.date === date && num(c.changePct) !== null);
  const up = rows.filter((c) => c.changePct > 0).length, down = rows.filter((c) => c.changePct < 0).length, flat = rows.length - up - down;
  const unusual = rows.filter((c) => Math.abs(c.excessSigma ?? c.sigma ?? 0) >= 2).length;
  $("ws-date").textContent = sessionLabel(s, date);
  $("ws-snap-date").textContent = day(date);
  const w = (n) => (rows.length ? (n / rows.length) * 100 : 0).toFixed(2);
  $("ws-snap").innerHTML = `<div class="ws-kpis"><div><p class="nk-label">Median move</p><p class="nk-value">${esc(pct(median(rows.map((c) => c.changePct)), 2))}</p></div>`
    + `<div><p class="nk-label">Priced · ${esc(day(date))}</p><p class="nk-value">${nf(rows.length)}<small> / ${nf((s.companies || []).length)}</small></p></div>`
    + `<div><p class="nk-label">Unusual moves</p><p class="nk-value">${nf(unusual)}</p></div></div>`
    + `<div class="sw2-bar"><i class="up" style="width:${w(up)}%"></i><i class="flat" style="width:${w(flat)}%"></i><i class="down" style="width:${w(down)}%"></i></div>`
    + `<div class="sw2-bar-l"><span><b>${up}</b> up</span><span><b>${flat}</b> unchanged</span><span><b>${down}</b> down</span></div>`;
  return { date, rows };
}

function renderMovers(rows) {
  const by = [...rows].sort((a, b) => b.changePct - a.changePct);
  const li = (c) => `<li><a href="${companyUrl(c.ticker)}">${esc(c.name)}</a><span>${esc(c.ticker)}</span><b style="color:${c.changePct >= 0 ? "var(--nk-up)" : "var(--nk-down)"}">${esc(pct(c.changePct, 2))}</b></li>`;
  $("ws-movers").innerHTML = `<div class="ws-two"><div><p class="nk-label">Up most</p><ol class="ws-list">${by.slice(0, 6).map(li).join("")}</ol></div>`
    + `<div><p class="nk-label">Down most</p><ol class="ws-list">${by.slice(-6).reverse().map(li).join("")}</ol></div></div>`;
}

function renderSectors(rows) {
  const by = new Map();
  for (const c of rows) { if (!by.has(c.sector)) by.set(c.sector, []); by.get(c.sector).push(c); }
  const list = [...by].map(([sector, cs]) => ({ sector, n: cs.length, med: median(cs.map((c) => c.changePct)), up: cs.filter((c) => c.changePct > 0).length })).sort((a, b) => b.med - a.med);
  $("ws-sectors").innerHTML = `<ul class="ws-sec">${list.map((x) => `<li><a href="stocks-v2.html?sector=${encodeURIComponent(x.sector)}">${esc(x.sector)}</a>`
    + `<span class="bar"><i style="background:${moveColor(x.med)};width:${Math.min(100, Math.abs(x.med) / 3 * 100)}%"></i></span><b>${esc(pct(x.med))}</b><small>${x.up}/${x.n} up</small></li>`).join("")}</ul>`;
}

function renderIndices(list) {
  $("ws-indices").innerHTML = list.filter(Boolean).map((ix) => {
    const l = ix.latest || {}, hist = (ix.history || []).map((h) => h.close);
    return `<div class="ws-ix"><p class="nk-label">${esc(ix.market || "")} · ${esc(ix.name)}</p><p class="nk-value">${esc(nf(l.close, 2))}</p>`
      + `<p class="cp-move ${l.changePct >= 0 ? "up" : "down"}">${esc(pct(l.changePct, 2))} <small>${esc(day(l.date))}</small></p>${spark(hist, 220, 40)}`
      + `<p class="nk-source"><a href="${esc(safeUrl(ix.sourceUrl) || "#")}" target="_blank" rel="noopener noreferrer">${esc(ix.provider || "Source")} ↗</a></p></div>`;
  }).join("") || '<p class="sw2-empty">Index data is not available right now.</p>';
}

function setupChart(d) {
  const series = [...(d.econ?.series || []), ...(d.open?.series || [])].filter((s) => (s.history || []).length >= 5);
  const sel = $("ws-series");
  sel.innerHTML = series.map((s, i) => `<option value="${i}">${esc(s.label)}${s.country && s.country !== "Global" ? " · " + esc(s.country) : ""}</option>`).join("");
  const def = series.findIndex((s) => s.key === "fx:EUR/NOK");
  sel.value = String(def >= 0 ? def : 0);
  let range = 365;
  const draw = () => {
    const s = series[Number(sel.value)]; if (!s) return;
    const hist = s.history.filter((h) => num(h.value) !== null);
    const last = hist.at(-1);
    const cut = range ? new Date(Date.parse(last.date) - range * 864e5).toISOString().slice(0, 10) : "";
    const pts = range ? hist.filter((h) => h.date >= cut) : hist;
    $("ws-chart-value").innerHTML = `<b>${esc(nf(last.value, Math.abs(last.value) >= 1000 ? 0 : 3))}</b> ${esc(s.unit || "")} · ${esc(last.date)}`;
    lineChart($("ws-chart"), pts.length >= 2 ? pts : hist, { unit: s.unit || "", label: s.label });
    $("ws-chart-src").innerHTML = `${esc(s.provider ? s.provider.toUpperCase() : "")} · ${nf(hist.length)} dated observations · ${esc(s.license || "")} ${safeUrl(s.sourceUrl) ? `· <a href="${esc(s.sourceUrl)}" target="_blank" rel="noopener noreferrer">Source ↗</a>` : ""}`;
  };
  sel.addEventListener("change", draw);
  $("ws-range").addEventListener("click", (e) => { const b = e.target.closest("button"); if (!b) return; range = Number(b.dataset.r); $("ws-range").querySelectorAll("button").forEach((x) => x.setAttribute("aria-pressed", String(x === b))); draw(); });
  draw();
}

function renderCoverage(cov, s) {
  if (!cov) { $("ws-cover").innerHTML = `<p class="sw2-empty">The exchange coverage service could not be reached. ${nf((s?.companies || []).length)} companies are priced by the hourly scan.</p>`; return; }
  const max = Math.max(1, ...(cov.sourceCounts || []).map((x) => x.observations));
  $("ws-cover").innerHTML = `<p class="nk-value">${nf(cov.covered)}<small> / ${nf(cov.universe)}</small></p><p class="nk-source">tracked listings with a dated exchange price · ${nf(cov.remaining)} remaining · checked ${esc(day(cov.checkedAt))}</p>`
    + `<ul class="ws-src">${(cov.sourceCounts || []).filter((x) => x.observations).map((x) => `<li><span>${esc(x.source)}</span><span class="bar"><i style="width:${x.observations / max * 100}%"></i></span><b>${nf(x.observations)}</b></li>`).join("")}</ul>`
    + `<p class="nk-source">Prices from these sources are shown on the exchange's own display, not republished here.</p>`;
}

function renderFilings(d) {
  const rows = [...(d.news?.items || []), ...(d.newsU?.items || []), ...(d.privateNews?.items || []).filter(r=>r.tier==="named reference").map(x=>({ticker:"unlisted:"+x.company,published:x.date}))].filter((x) => x.type === "disclosure" && x.identityTier === "issuer_verified" && !x.routine)
    .sort((a, b) => String(b.published).localeCompare(String(a.published))).slice(0, 8);
  $("ws-filings").innerHTML = rows.map((x) => `<li><a class="co" href="${companyUrl(x.ticker)}">${esc(x.name || x.ticker)}</a><a class="hl" href="${esc(safeUrl(x.url) || "#")}" target="_blank" rel="noopener noreferrer">${esc(x.english || x.headline)}</a>`
    + `<span class="meta"><span class="nk-chip">${esc(x.category && x.category !== "General" ? x.category.replace(" / results", "") : "Filing")}</span>${esc(x.publisher || "")} · ${esc(day(x.published))}</span></li>`).join("")
    || '<li class="sw2-empty">No verified issuer disclosures in the latest data.</li>';
}

async function main() {
  drawer();
  const d = await loadAll({ signals: "data/signals.json", listing: "data/listing-coverage-v1.json", grid: "data/grid-listing-expansion-v1.json",
    context: "data/context.json", ms: "data/marketstack-closes-v1.json", en: "data/euronext-closes-v1.json", us: "data/us-closes-v1.json", no: "data/nordic-closes-v1.json", as: "data/asia-closes-v1.json", ca: "data/canada-closes-v1.json", hr: "data/croatia-closes-v1.json", ni: "data/india-closes-v1.json", cb: "data/cboe-eod-closes-v1.json", privateNews: "data/unlisted-news-latest-n41.json", news: "data/news-latest.json", newsU: "data/news-universe/latest.json", econ: "data/economic-feeds.json",
    open: "data/open-data.json", taiex: "data/global-indices-v1.json", formosa: "data/global-index-formosa.json", tpex: "data/global-index-tpex.json", cov: COVERAGE });
  fresh($("pg-fresh"), d.signals?.generated);
  const all = universe(d,true);
  const cut = Date.now() - 7 * 864e5, newsCount = new Map();
  for (const x of [...(d.news?.items || []), ...(d.newsU?.items || []), ...(d.privateNews?.items || []).filter(r=>r.tier==="named reference").map(x=>({ticker:"unlisted:"+x.company,published:x.date}))]) if (Date.parse(x.published) >= cut && x.identityTier !== "review_candidate") newsCount.set(x.ticker, (newsCount.get(x.ticker) || 0) + 1);
  const sections = [
    ["watch", () => { const refresh = () => renderWatch(all, newsCount); refresh(); setupAdd(all, refresh);
      $("ws-watch").addEventListener("click", (e) => { const b = e.target.closest("[data-fav]"); if (b) { favorites.toggle(b.dataset.fav); refresh(); } }); }],
    ["snapshot", () => { const { rows } = renderSnapshot(d.signals); renderMovers(rows); renderSectors(rows); }],
    ["indices", () => renderIndices([d.taiex, d.tpex, d.formosa])],
    ["chart", () => setupChart(d)],
    ["coverage", () => renderCoverage(d.cov, d.signals)],
    ["filings", () => renderFilings(d)],
  ];
  for (const [name, f] of sections) { try { f(); } catch (err) { console.error("Market workspace section failed:", name, err); } }
}
main();
