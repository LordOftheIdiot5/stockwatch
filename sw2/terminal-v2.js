// Research terminal (new design): compare up to four companies or four official economic series on one chart.
import { companyIndex, $, esc, safeUrl, num, nf, pct, day, longDay, norm, companyUrl, loadAll, comparisonSample, closePair, bindPicker, quoteNumber, universe, favorites, multiChart, SERIES_COLORS, drawer, fresh } from "./common-v2.js";

const MAX = Math.min(4, SERIES_COLORS.length);
const params = new URLSearchParams(location.search);
const state = { tab: params.get("tab") === "econ" ? "econ" : "co", co: (params.get("c") || "").split(",").filter(Boolean), ec: (params.get("s") || "").split(",").filter(Boolean), range: 365 };

function saveUrl() {
  const url = new URL(location.href);
  url.searchParams.set("tab", state.tab);
  url.searchParams.set("c", state.co.join(","));
  state.ec.length ? url.searchParams.set("s", state.ec.join(",")) : url.searchParams.delete("s");
  history.replaceState(null, "", url);
}

const chips = (host, items, onRemove) => {
  host.innerHTML = items.map((x, i) => `<li><i style="background:${SERIES_COLORS[i]}"></i>${esc(x.name)}<button type="button" data-rm="${esc(x.id)}" aria-label="Remove ${esc(x.name)}">×</button></li>`).join("");
  host.onclick = (e) => { const b = e.target.closest("[data-rm]"); if (b) onRemove(b.dataset.rm); };
};

function fundRevenue(f) {
  const m = f?.metrics || {}, raw = m.revenue ?? m.revenueFromContracts ?? m.revenues;
  const v = typeof raw === "string" && /^-?[0-9]+(?:\.[0-9]+)?$/.test(raw) ? Number(raw) : num(raw);
  return Number.isFinite(v) && f.currency && f.periodEnd ? { v, cur: f.currency, year: String(f.periodEnd || "").slice(0, 4) } : null;
}
const big = (v) => (Math.abs(v) >= 1e9 ? nf(v / 1e9, 1) + " bn" : Math.abs(v) >= 1e6 ? nf(v / 1e6, 0) + " m" : nf(v, 0));

// ---- Companies -------------------------------------------------------------
function quoteLabel(u, sample) {
  if (u.kind === "unlisted") return "N/A · Unlisted";
  const q = u.c || u.ms;
  if (!q) return "Unavailable";
  const source = q.src || q.source || "Stockwatch scan";
  const status = q.priceStatus === "retained" ? "Retained"
    : q.priceStatus === "stale" ? "Stale"
    : sample.date && q.date < sample.date ? "Earlier session"
    : q.reference || q.sessionComplete === false ? "Latest observation"
    : u.ms || q.sessionComplete === true ? "Close" : "Latest observation";
  return `${quoteNumber(q.close)} ${esc(q.currency)}<small>${status} · ${esc(q.date)}</small><small>${esc(source)}</small>`;
}

function screenerReturn() {
  if (params.get("from") !== "stocks") return;
  const url = new URL("stocks-v2.html", location.href);
  for (const key of ["q","sector","venue","cov","quick","sort","dir","shown"])
    if (params.has(key)) url.searchParams.set(key, params.get(key));
  if (state.co.length) url.searchParams.set("c", state.co.join(","));
  let back = $("tm-back");
  if (!back) {
    back = document.createElement("a");
    back.id = "tm-back";
    back.className = "nk-button nk-button--ghost";
    back.textContent = "← Back to screener";
    $("tm-co").before(back);
  }
  back.href = url.href;
}

function setupCompanies(all, news, sample) {
  const byId = new Map(all.map((u) => [u.id, u]));
  const priced = all.filter(u => sample.includes(u.c));
  const movers = priced.slice().sort((a,b) => Math.abs(b.c.changePct) - Math.abs(a.c.changePct)).map(u => u.id);
  $("tm-co-fill").querySelector('[data-f="movers"]').textContent = "Biggest comparable moves";
  const fillLabel = document.createElement("span");
  fillLabel.textContent = "Replace list with";
  $("tm-co-fill").prepend(fillLabel);
  const heads = $("tm-co-rows").closest("table").querySelectorAll("th");
  ["Company", "Latest quote", "Change", "Sample move", "Sample range", "Sample swing", "Surprise σ", "Volume ×", "News 7d", "Filed revenue"].forEach((label,i) => { heads[i].textContent = label; });
  $("tm-co").querySelector(".nk-source:last-child").textContent = "The chart compares two reported closes on identical dates, starting at 100. Sample move, range and typical swing use each company’s own observations, which may cover different periods. Revenue comes from the company’s ESEF or SEC filing.";
  const requested = state.co.length;
  state.co = [...new Set(state.co)].filter(id => byId.has(id)).slice(0, MAX);
  if (!params.has("c") && params.get("from") !== "stocks") {
    const fav = [...favorites.get()].filter((id) => byId.has(id));
    state.co = (fav.length >= 2 ? fav : movers).slice(0, 2);
  }
  const note = $("tm-co-note");
  note.setAttribute("role","status");
  if (requested > state.co.length) note.textContent = "Some IDs were unavailable, duplicated or over the limit.";
  bindPicker($("tm-co-add"), $("tm-co-results"),
    q => all.filter(u => !state.co.includes(u.id) && [u.name, u.issuer?.aliases?.join(" "), u.id, u.c?.ticker].some(v => norm(v).includes(q))).slice(0, 8),
    u => {
      if (state.co.length >= MAX) { note.textContent = "Remove a selection before adding another."; return; }
      note.textContent = "";
      state.co.push(u.id);
      draw();
    }, "No matching company.");
  $("tm-co-fill").addEventListener("click", (e) => {
    const b = e.target.closest("button"); if (!b) return;
    let ids = [];
    if (b.dataset.f === "fav") ids = [...favorites.get()].filter((id) => byId.has(id));
    if (b.dataset.f === "movers") ids = movers;
    if (b.dataset.f === "sector") {
      const first = byId.get(state.co[0]);
      if (first?.sector) ids = [first.id, ...priced.filter(u => u.sector === first.sector && u.id !== first.id).map(u => u.id)];
    }
    $("tm-co-note").textContent = ids.length ? "" : b.dataset.f === "fav" ? "No saved companies. Use the star in Stocks & sectors." : "No comparable selection available.";
    if (ids.length) { state.co = ids.slice(0, MAX); draw(); }
  });

  function draw() {
    const us = state.co.map((id) => byId.get(id)).filter(Boolean);
    chips($("tm-co-chips"), us.map(u => ({ id: u.id, name: u.issuer?.listingIds.length > 1 ? u.name + " · " + (u.symbol || u.id) : u.name })), id => {
      state.co = state.co.filter(x => x !== id);
      note.textContent = "";
      draw();
      $("tm-co-add").focus();
    });
    const first = us[0]?.c, prior = closePair(first);
    const shared = us.length >= 2 && prior && us.every(u => closePair(u.c)?.date === prior.date && u.c.date === first.date);
    const chart = $("tm-co-chart");
    if (shared) {
      const series = us.map(({name,c}) => ({ name: `${name} · ${c.ticker} · ${c.currency}`, values: [100, 100 * (c.close / c.previous.close)] }));
      multiChart(chart, [prior.date, first.date], series, { unit: "(prior close = 100)", base: 100 });
      chart.insertAdjacentHTML("afterbegin", `<p class="nk-source">${prior.date} to ${first.date} · prior close = 100 · local currency, no FX adjustment</p>`);
    } else {
      chart.innerHTML = '<p class="sw2-empty">No shared pair of reported closes. Compare the dated figures below or choose other companies.</p>';
    }
    $("tm-co-rows").innerHTML = us.map((u, i) => {
      const c = u.c || {}, prev = closePair(c);
      const s = prev && Array.isArray(c.spark) && c.spark.every(v => num(v) !== null && v > 0) ? c.spark : [];
      const move = s.length >= 2 ? (s.at(-1) / s[0] - 1) * 100 : null;
      const rets = s.slice(1).map((v, k) => Math.log(v / s[k])).filter(Number.isFinite);
      const mean = rets.reduce((a, b) => a + b, 0) / (rets.length || 1);
      const swing = rets.length > 2 ? Math.sqrt(rets.reduce((a, b) => a + (b - mean) ** 2, 0) / (rets.length - 1)) * 100 : null;
      const rev = fundRevenue(u.fund), sig = c.excessSigma ?? c.sigma;
      return `<tr><td><i class="tm-sw" style="background:${SERIES_COLORS[i]}"></i><a href="${companyUrl(u.id)}">${esc(u.name)}</a><span>${esc(c.ticker || u.symbol || u.id)} · ${esc(u.venue || c.exchange || "")}</span></td>`
        + `<td class="n">${quoteLabel(u, sample)}</td>`
        + `<td class="n">${prev ? `${esc(pct(c.changePct, 2))}<small>from ${quoteNumber(prev.close)} · ${esc(prev.date)}</small>` : "–"}</td>`
        + `<td class="n">${esc(pct(move, 1))}${move === null ? "" : `<small>${s.length} prices</small>`}</td>`
        + `<td class="n hide-s">${s.length ? `${nf(Math.min(...s), 2)} – ${nf(Math.max(...s), 2)}` : "–"}</td><td class="n hide-s">${swing === null ? "–" : "±" + swing.toFixed(1) + "%"}</td>`
        + `<td class="n hide-m">${prev && num(sig) !== null ? Math.abs(sig).toFixed(1) : "–"}</td><td class="n hide-m">${prev && num(c.rvol) !== null ? c.rvol.toFixed(1) + "×" : "–"}</td><td class="n hide-m">${nf(news.get(u.id) || 0)}</td>`
        + `<td class="n hide-s">${rev ? `${big(rev.v)}<small>${esc(rev.cur)} · ${esc(rev.year)}</small>` : '<span class="muted">unavailable</span>'}</td></tr>`;
    }).join("");
    saveUrl();
    screenerReturn();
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
    context: "data/context.json", ms: "data/marketstack-closes-v1.json", en: "data/euronext-closes-v1.json", us: "data/us-closes-v1.json", no: "data/nordic-closes-v1.json", as: "data/asia-closes-v1.json", ca: "data/canada-closes-v1.json", hr: "data/croatia-closes-v1.json", ni: "data/india-closes-v1.json", cb: "data/cboe-eod-closes-v1.json",
    privateNews: "data/unlisted-news-latest-n41.json", news: "data/news-latest.json", newsU: "data/news-universe/latest.json", fund: "data/fundamentals-esef-v1.json", sec: "data/fundamentals-sec-v1.json",
    econ: "data/economic-feeds.json", open: "data/open-data.json" });
  fresh($("pg-fresh"), d.signals?.generated);
  const sample = comparisonSample(d.signals), all = companyIndex(d) ? universe(d,true) : [];
  $("tm-date").textContent = sample.date ? "Research terminal · comparison session " + longDay(sample.date) : "Research terminal · no common session";
  const news = new Map(), cut = Date.now() - 7 * 864e5;
  for (const x of [...(d.news?.items || []), ...(d.newsU?.items || []), ...(d.privateNews?.items || []).filter(r=>r.tier==="named reference").map(x=>({ticker:"unlisted:"+x.company,published:x.date}))]) if (Date.parse(x.published) >= cut && x.identityTier !== "review_candidate") news.set(x.ticker, (news.get(x.ticker) || 0) + 1);
  setupTabs();
  if (all.length) setupCompanies(all, news, sample);
  else {
    $("tm-co-note").textContent = "Directory unavailable. Reload to verify the selected listings.";
    screenerReturn();
  }
  setupEconomy(d);
}
main();
