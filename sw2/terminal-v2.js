// Research terminal (new design): compare up to four companies or four official economic series on one chart.
import { $, esc, safeUrl, num, nf, pct, day, longDay, norm, companyUrl, loadAll, sessionDate, universe, favorites, multiChart, SERIES_COLORS, drawer, fresh } from "./common-v2.js";

const MAX = 4;
const params = new URLSearchParams(location.search);
const state = { tab: params.get("tab") === "econ" ? "econ" : "co", co: (params.get("c") || "").split(",").filter(Boolean), ec: (params.get("s") || "").split(",").filter(Boolean), range: 365 };

function saveUrl() {
  const url = new URL(location.href);
  url.searchParams.set("tab", state.tab);
  state.co.length ? url.searchParams.set("c", state.co.join(",")) : url.searchParams.delete("c");
  state.ec.length ? url.searchParams.set("s", state.ec.join(",")) : url.searchParams.delete("s");
  history.replaceState(null, "", url);
}

const chips = (host, items, onRemove) => {
  host.innerHTML = items.map((x, i) => `<li><i style="background:${SERIES_COLORS[i]}"></i>${esc(x.name)}<button type="button" data-rm="${esc(x.id)}" aria-label="Remove ${esc(x.name)}">×</button></li>`).join("");
  host.onclick = (e) => { const b = e.target.closest("[data-rm]"); if (b) onRemove(b.dataset.rm); };
};

function fundRevenue(f) {
  const m = f?.metrics || {}, v = Number(m.revenue ?? m.revenueFromContracts ?? m.revenues);
  return Number.isFinite(v) && v ? { v, cur: f.currency, year: String(f.periodEnd || "").slice(0, 4) } : null;
}
const big = (v) => (Math.abs(v) >= 1e9 ? nf(v / 1e9, 1) + " bn" : Math.abs(v) >= 1e6 ? nf(v / 1e6, 0) + " m" : nf(v, 0));

// ---- Companies -------------------------------------------------------------
function setupCompanies(all, news, date) {
  const byId = new Map(all.map((u) => [u.id, u]));
  const priced = all.filter((u) => u.c && (u.c.spark || []).length >= 5);
  state.co = state.co.filter((id) => byId.has(id)).slice(0, MAX);
  if (!state.co.length) {
    const fav = [...favorites.get()].filter((id) => byId.has(id));
    state.co = (fav.length >= 2 ? fav : priced.filter((u) => u.c.date === date).sort((a, b) => Math.abs(b.c.changePct || 0) - Math.abs(a.c.changePct || 0)).map((u) => u.id)).slice(0, 2);
  }
  const input = $("tm-co-add"), list = $("tm-co-results");
  let hits = [];
  const add = (u) => { if (!u || state.co.includes(u.id)) return; if (state.co.length >= MAX) state.co.shift(); state.co.push(u.id); input.value = ""; hits = []; list.hidden = true; draw(); };
  input.addEventListener("input", () => {
    const q = norm(input.value.trim());
    hits = q ? all.filter((u) => !state.co.includes(u.id) && (norm(u.name).includes(q) || norm(u.issuer?.aliases?.join(" ")).includes(q) || norm(u.id).includes(q) || norm(u.c?.ticker).includes(q))).slice(0, 8) : [];
    list.innerHTML = hits.map((u, i) => `<li role="option" data-i="${i}"><b>${esc(u.name)}</b><span>${esc(u.venue || "")}</span></li>`).join("") || (q ? '<li class="none">No company matches. Only companies in the hourly scan have a price history.</li>' : "");
    list.hidden = !q;
  });
  list.addEventListener("mousedown", (e) => e.preventDefault());
  list.addEventListener("click", (e) => { const li = e.target.closest("li[data-i]"); if (li) add(hits[li.dataset.i]); });
  input.addEventListener("keydown", (e) => { if (e.key === "Enter") { e.preventDefault(); add(hits[0]); } if (e.key === "Escape") list.hidden = true; });
  input.addEventListener("blur", () => setTimeout(() => { list.hidden = true; }, 150));
  $("tm-co-fill").addEventListener("click", (e) => {
    const b = e.target.closest("button"); if (!b) return;
    let ids = [];
    if (b.dataset.f === "fav") ids = [...favorites.get()].filter((id) => byId.has(id));
    if (b.dataset.f === "movers") ids = priced.filter((u) => u.c.date === date).sort((a, c) => Math.abs(c.c.changePct || 0) - Math.abs(a.c.changePct || 0)).map((u) => u.id);
    if (b.dataset.f === "sector") { const s = byId.get(state.co[0])?.sector; ids = [state.co[0], ...priced.filter((u) => u.sector === s && u.id !== state.co[0]).sort((a, c) => (c.c.volume || 0) - (a.c.volume || 0)).map((u) => u.id)].filter(Boolean); }
    $("tm-co-note").textContent = ids.length ? "" : b.dataset.f === "fav" ? "Your watchlist has no saved companies. Press ★ on Stocks & sectors to save some." : "";
    if (ids.length) { state.co = ids.slice(0, MAX); draw(); }
  });

  function draw() {
    const us = state.co.map((id) => byId.get(id)).filter(Boolean);
    chips($("tm-co-chips"), us.map((u) => ({ id: u.id, name: u.name })), (id) => { state.co = state.co.filter((x) => x !== id); draw(); });
    const n = Math.max(0, ...us.map((u) => u.c?.spark?.length || 0));
    const labels = Array.from({ length: n }, (_, i) => (i === n - 1 ? "Latest close" : `${n - 1 - i} trading days earlier`));
    const series = us.map((u) => { const s = u.c?.spark || [], pad = n - s.length, b = s.find((v) => num(v) !== null && v > 0); return { name: u.name, values: [...Array(pad).fill(null), ...s.map((v) => (b && num(v) !== null ? (v / b) * 100 : null))] }; });
    if (n > 1) multiChart($("tm-co-chart"), labels, series, { unit: "(first close = 100)", base: 100 });
    else $("tm-co-chart").innerHTML = '<p class="sw2-empty">Price charts require at least two eligible closes. Other figures appear below.</p>';
    $("tm-co-rows").innerHTML = us.map((u, i) => {
      const c = u.c || {}, s = (c.spark || []).filter((v) => num(v) !== null), live = c.date === date;
      const ch30 = s.length >= 2 ? (s.at(-1) / s[0] - 1) * 100 : null;
      const rets = s.slice(1).map((v, k) => Math.log(v / s[k])).filter(Number.isFinite);
      const mean = rets.reduce((a, b) => a + b, 0) / (rets.length || 1);
      const swing = rets.length > 2 ? Math.sqrt(rets.reduce((a, b) => a + (b - mean) ** 2, 0) / (rets.length - 1)) * 100 : null;
      const rev = fundRevenue(u.fund), sig = c.excessSigma ?? c.sigma;
      return `<tr><td><i class="tm-sw" style="background:${SERIES_COLORS[i]}"></i><a href="${companyUrl(u.id)}">${esc(u.name)}</a><span>${esc(c.ticker)} · ${esc(u.venue || c.exchange || "")}</span></td>`
        + `<td class="n">${nf(c.close, 2)}<small>${esc(c.currency || "")}</small></td><td class="n">${live ? esc(pct(c.changePct, 2)) : `<span class="muted">${esc(day(c.date) || (u.kind==="unlisted"?"N/A":"–"))}</span>`}</td><td class="n">${esc(pct(ch30, 1))}</td>`
        + `<td class="n hide-s">${s.length ? `${nf(Math.min(...s), 2)} – ${nf(Math.max(...s), 2)}` : "–"}</td><td class="n hide-s">${swing === null ? "–" : "±" + swing.toFixed(1) + "%"}</td>`
        + `<td class="n hide-m">${live && num(sig) !== null ? Math.abs(sig).toFixed(1) : "–"}</td><td class="n hide-m">${live && num(c.rvol) !== null ? c.rvol.toFixed(1) + "×" : "–"}</td><td class="n hide-m">${nf(news.get(u.id) || 0)}</td>`
        + `<td class="n hide-s">${rev ? `${big(rev.v)}<small>${esc(rev.cur)} · ${esc(rev.year)}</small>` : '<span class="muted">unavailable</span>'}</td></tr>`;
    }).join("");
    saveUrl();
  }
  draw();
}

// ---- Economy ---------------------------------------------------------------
function setupEconomy(d) {
  const series = [...(d.econ?.series || []), ...(d.open?.series || [])].filter((s) => (s.history || []).filter((h) => num(h.value) !== null).length >= 5);
  const byKey = new Map(series.map((s) => [s.key, s]));
  state.ec = state.ec.filter((k) => byKey.has(k)).slice(0, MAX);
  if (!state.ec.length) state.ec = ["eia:RBRTE", "fx:EUR/NOK"].filter((k) => byKey.has(k));
  if (!state.ec.length && series[0]) state.ec = [series[0].key];
  const sel = $("tm-ec-add");
  const groups = new Map();
  for (const s of series) { const g = s.provider ? s.provider.toUpperCase() : "Other"; if (!groups.has(g)) groups.set(g, []); groups.get(g).push(s); }
  sel.innerHTML = sel.options[0].outerHTML + [...groups].map(([g, ss]) => `<optgroup label="${esc(g)}">${ss.map((s) => `<option value="${esc(s.key)}">${esc(s.label)}${s.country && s.country !== "Global" ? " · " + esc(s.country) : ""}</option>`).join("")}</optgroup>`).join("");
  sel.addEventListener("change", () => { const k = sel.value; sel.value = ""; if (!k || state.ec.includes(k)) return; if (state.ec.length >= MAX) state.ec.shift(); state.ec.push(k); draw(); });
  $("tm-ec-range").addEventListener("click", (e) => { const b = e.target.closest("button"); if (!b) return; state.range = Number(b.dataset.r); $("tm-ec-range").querySelectorAll("button").forEach((x) => x.setAttribute("aria-pressed", String(x === b))); draw(); });

  function draw() {
    const ss = state.ec.map((k) => byKey.get(k)).filter(Boolean);
    chips($("tm-ec-chips"), ss.map((s) => ({ id: s.key, name: s.label })), (k) => { state.ec = state.ec.filter((x) => x !== k); draw(); });
    if (!ss.length) { $("tm-ec-chart").innerHTML = '<p class="sw2-empty">Add a series above to start.</p>'; $("tm-ec-rows").innerHTML = ""; $("tm-ec-note").textContent = ""; saveUrl(); return; }
    const hist = ss.map((s) => new Map(s.history.filter((h) => num(h.value) !== null).map((h) => [h.date, h.value])));
    const latest = ss.map((s, i) => [...hist[i].keys()].sort().at(-1)).sort()[0];
    const cut = state.range ? new Date(Date.parse(latest) - state.range * 864e5).toISOString().slice(0, 10) : "";
    let dates;
    if (ss.length === 1) dates = [...hist[0].keys()].filter((t) => t >= cut).sort();
    else dates = [...hist[0].keys()].filter((t) => t >= cut && hist.every((h) => h.has(t))).sort();
    const one = ss.length === 1;
    $("tm-ec-note").textContent = one ? `${ss[0].unit || ""} · original units` : dates.length >= 2 ? `Each series indexed to 100 on ${dates[0]}, the first date all ${ss.length} share. Only shared dates are drawn; nothing is filled in.` : "These series share too few dates to compare. Try a longer range or a different mix (daily and monthly series rarely share dates).";
    const values = ss.map((s, i) => { const b = hist[i].get(dates[0]); return dates.map((t) => { const v = hist[i].get(t); return one ? v : b ? (v / b) * 100 : null; }); });
    multiChart($("tm-ec-chart"), dates, ss.map((s, i) => ({ name: s.label, values: values[i] })), one ? { unit: ss[0].unit || "" } : { unit: "(first shared date = 100)", base: 100 });
    $("tm-ec-rows").innerHTML = ss.map((s, i) => {
      const ks = [...hist[i].keys()].sort(), last = ks.at(-1), inRange = ks.filter((t) => t >= cut), first = inRange[0];
      const ch = first && hist[i].get(first) ? (hist[i].get(last) / hist[i].get(first) - 1) * 100 : null;
      const url = safeUrl(s.sourceUrl);
      return `<tr><td><i class="tm-sw" style="background:${SERIES_COLORS[i]}"></i>${esc(s.label)}<span>${esc(s.country || "")}${s.frequency ? " · " + esc(s.frequency.replace("_", " ")) : ""}</span></td>`
        + `<td class="n">${nf(hist[i].get(last), Math.abs(hist[i].get(last)) >= 1000 ? 0 : 3)}<small>${esc(s.unit || "")}</small></td><td class="n">${esc(pct(ch, 1))}</td><td class="hide-s">${esc(last)}</td>`
        + `<td class="hide-s">${url ? `<a href="${esc(url)}" target="_blank" rel="noopener noreferrer">${esc(s.provider ? s.provider.toUpperCase() : "Source")} ↗</a>` : esc(s.provider || "")}</td></tr>`;
    }).join("");
    saveUrl();
  }
  draw();
}

function setupTabs() {
  const tabs = [$("tm-tab-co"), $("tm-tab-ec")], panels = [$("tm-co"), $("tm-ec")];
  const show = (i, focus) => {
    tabs.forEach((t, k) => { t.setAttribute("aria-selected", String(k === i)); t.tabIndex = k === i ? 0 : -1; panels[k].hidden = k !== i; });
    state.tab = i ? "econ" : "co"; saveUrl(); if (focus) tabs[i].focus();
  };
  tabs.forEach((t, i) => {
    t.addEventListener("click", () => show(i));
    t.addEventListener("keydown", (e) => { if (e.key === "ArrowRight" || e.key === "ArrowLeft") { e.preventDefault(); show(1 - i, true); } });
  });
  show(state.tab === "econ" ? 1 : 0);
}

async function main() {
  drawer();
  const d = await loadAll({ signals: "data/signals.json", listing: "data/listing-coverage-v1.json", grid: "data/grid-listing-expansion-v1.json",
    privateNews: "data/unlisted-news-latest-n41.json", news: "data/news-latest.json", newsU: "data/news-universe/latest.json", fund: "data/fundamentals-esef-v1.json", sec: "data/fundamentals-sec-v1.json",
    econ: "data/economic-feeds.json", open: "data/open-data.json" });
  fresh($("pg-fresh"), d.signals?.generated);
  const date = sessionDate(d.signals), all = universe(d,true);
  $("tm-date").textContent = "Research terminal · prices to " + longDay(date);
  const news = new Map(), cut = Date.now() - 7 * 864e5;
  for (const x of [...(d.news?.items || []), ...(d.newsU?.items || []), ...(d.privateNews?.items || []).filter(r=>r.tier==="named reference").map(x=>({ticker:"unlisted:"+x.company,published:x.date}))]) if (Date.parse(x.published) >= cut && x.identityTier !== "review_candidate") news.set(x.ticker, (news.get(x.ticker) || 0) + 1);
  setupTabs();
  setupCompanies(all, news, date);
  setupEconomy(d);
}
main();
