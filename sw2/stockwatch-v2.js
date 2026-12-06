// Stockwatch overview v2 (preview). Reads the same public data files as the classic overview.
const FILES = {
  signals: "data/signals.json", context: "data/context.json", econ: "data/economic-feeds.json",
  health: "data/source-health.json", sec: "data/sec-filings.json", nasdaq: "data/nasdaq-nordic-notices.json",
  catalog: "data/dataset-catalog.json", news: "data/news-latest.json", open: "data/open-data.json",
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
const companyUrl = (t) => "company.html?ticker=" + encodeURIComponent(t);

async function load(path) {
  try { const r = await fetch(path, { cache: "no-cache" }); return r.ok ? await r.json() : null; } catch { return null; }
}

// Diverging colour: orange (down) – neutral – blue (up), saturating at ±3%.
function moveColor(p) {
  if (num(p) === null) return "var(--sw2-mid)";
  const k = Math.min(1, Math.abs(p) / 3);
  const pole = p >= 0 ? "var(--sw2-up)" : "var(--sw2-down)";
  return `color-mix(in oklab, ${pole} ${Math.round(18 + k * 82)}%, var(--sw2-mid))`;
}

/* ---------- tooltip ---------- */
const tip = $("sw2-tip");
function showTip(html, x, y) {
  tip.innerHTML = html; tip.hidden = false;
  const w = tip.offsetWidth, h = tip.offsetHeight;
  tip.style.left = Math.min(window.innerWidth - w - 8, Math.max(8, x + 14)) + "px";
  tip.style.top = (y + h + 20 > window.innerHeight ? y - h - 12 : y + 16) + "px";
}
const hideTip = () => { tip.hidden = true; };

/* ---------- hero ---------- */
function compared(s) {
  const date = s.marketComparisonDate;
  return s.companies.filter((c) => num(c.changePct) !== null && (!date || c.date === date));
}
function sectorStats(rows) {
  const by = new Map();
  for (const c of rows) { if (!by.has(c.sector)) by.set(c.sector, []); by.get(c.sector).push(c.changePct); }
  return [...by].map(([sector, v]) => ({ sector, n: v.length, med: median(v) })).sort((a, b) => b.med - a.med);
}
function renderHero(d) {
  const s = d.signals;
  if (!s) { $("sw2-headline").textContent = "Market data is not available right now"; return; }
  const rows = compared(s);
  const med = median(rows.map((c) => c.changePct));
  const secs = sectorStats(rows).filter((x) => x.n >= 3);
  const top = [...rows].sort((a, b) => Math.abs(b.excessSigma ?? b.sigma ?? 0) - Math.abs(a.excessSigma ?? a.sigma ?? 0))[0];
  const when = day(s.marketComparisonDate);
  $("sw2-date").textContent = "Market close · " + longDay(s.marketComparisonDate);
  if (secs.length >= 2 && top) {
    const best = secs[0], worst = secs[secs.length - 1];
    $("sw2-headline").textContent = `${best.sector} led on ${when} (${pct(best.med)}), ${worst.sector} lagged (${pct(worst.med)})`;
    const sig = num(top.excessSigma ?? top.sigma);
    $("sw2-lede").innerHTML = `The typical tracked company moved <b>${esc(pct(med, 2))}</b>. The most unusual move was <a href="${companyUrl(top.ticker)}">${esc(top.name)}</a> at ${esc(pct(top.changePct))}`
      + (sig !== null ? `, ${esc(Math.abs(sig).toFixed(1))}σ from its normal day` : "")
      + (num(top.rvol) !== null ? ` on ${esc(top.rvol.toFixed(1))}× its usual volume.` : ".");
  }
  const up = rows.filter((c) => c.changePct > 0).length, down = rows.filter((c) => c.changePct < 0).length;
  const h = d.health || {}, nq = h.newsQuality || {};
  const filings = (d.sec?.items?.length || 0) + (d.nasdaq?.items?.length || 0);
  const series = (d.econ?.series?.length || 0) + (d.open?.series?.length || 0);
  const kpis = [
    ["Companies priced", `${nf(h.priced ?? rows.length)}<small> / ${nf(h.tracked ?? s.companies.length)}</small>`, `${nf(h.exchanges?.length ?? 0)} exchanges`],
    ["Typical move", esc(pct(med, 2)), `${up} up · ${down} down`],
    ["Unusual moves", nf(rows.filter((c) => Math.abs(c.excessSigma ?? c.sigma ?? 0) >= 2).length), "2σ or more today"],
    ["Signals", nf(s.alertsTotal ?? s.alerts?.length ?? 0), "price and news alerts"],
    ["News stored", nf(nq.total ?? d.news?.totalStored ?? 0), `${nf(nq.issuerLinked ?? 0)} linked to the issuer`],
    ["Filings & notices", nf(filings), "SEC EDGAR + Nasdaq Nordic"],
    ["Economic series", nf(series), "EIA, FRED, World Bank and more"],
  ];
  $("sw2-kpis").innerHTML = kpis.map(([l, v, m]) => `<div class="sw2-kpi"><p class="nk-label">${esc(l)}</p><p class="nk-value">${v}</p><p class="nk-source">${esc(m)}</p></div>`).join("");
  const fresh = $("sw2-fresh");
  const age = (Date.now() - Date.parse(s.generated)) / 36e5;
  fresh.dataset.fresh = age < 26 ? "fresh" : "old";
  fresh.lastElementChild.textContent = "Updated " + new Date(s.generated).toLocaleString("en-GB", { day: "numeric", month: "short", hour: "2-digit", minute: "2-digit", timeZone: "UTC" }) + " UTC";
}

/* ---------- live Europe map ---------- */
// Same projection as brand/europe-laea-sw2.svg (built from Natural Earth 1:50m, Lambert azimuthal equal-area).
const PROJ = { lon0: 12.0, lat0: 54.0, r: 2279.7762, x0: -552.4912, y0: -512.4182, w: 1000, h: 1199 };
function project(lon, lat) {
  const rad = Math.PI / 180, l = (lon - PROJ.lon0) * rad, p = lat * rad, p0 = PROJ.lat0 * rad;
  const k = Math.sqrt(2 / (1 + Math.sin(p0) * Math.sin(p) + Math.cos(p0) * Math.cos(p) * Math.cos(l)));
  return [PROJ.r * k * Math.cos(p) * Math.sin(l) - PROJ.x0, -PROJ.r * k * (Math.cos(p0) * Math.sin(p) - Math.sin(p0) * Math.cos(p) * Math.cos(l)) - PROJ.y0];
}
// Exchange city, label side (x direction, y direction).
const VENUES = {
  // Oslo and Stockholm are nudged apart slightly so their large clusters do not overlap.
  Oslo: { city: "Oslo", at: [9.9, 60.2], side: [-1, 0] }, Stockholm: { city: "Stockholm", at: [18.9, 59.3], side: [1, 0.25] },
  Copenhagen: { city: "Copenhagen", at: [12.57, 55.68], side: [-1, 0.6] }, Helsinki: { city: "Helsinki", at: [24.94, 60.17], side: [1, -0.6] },
  XETRA: { city: "Frankfurt · XETRA", at: [8.68, 50.11], side: [1, 0.2] }, Paris: { city: "Paris", at: [2.35, 48.86], side: [-1, 0.3] },
  Milan: { city: "Milan", at: [9.19, 45.46], side: [1, 0.5] }, Vienna: { city: "Vienna", at: [16.37, 48.21], side: [1, 0] },
  Brussels: { city: "Brussels", at: [4.35, 50.85], side: [-1, 0] }, Amsterdam: { city: "Amsterdam", at: [4.9, 52.37], side: [-1, -0.4] },
  MCE: { city: "Madrid", at: [-3.7, 40.42], side: [1, 0.3] }, Irish: { city: "Dublin", at: [-6.26, 53.35], side: [1, -0.5] },
};
const DOT_R = 8.5, SPACING = 18.5, GOLDEN = Math.PI * (3 - Math.sqrt(5));
const SVG_NS = "http://www.w3.org/2000/svg";

function renderMap(d) {
  const s = d.signals, stage = $("sw2-map-stage");
  if (!s) { $("sw2-map").hidden = true; return; }
  const date = s.marketComparisonDate;
  const by = new Map();
  for (const c of s.companies) { if (!by.has(c.exchange)) by.set(c.exchange, []); by.get(c.exchange).push(c); }
  const venues = [...by].map(([ex, list]) => {
    const v = VENUES[ex];
    const live = list.filter((c) => num(c.changePct) !== null && c.date === date);
    return { ex, v, list, med: median(live.map((c) => c.changePct)), at: v ? project(...v.at) : null };
  }).sort((a, b) => b.list.length - a.list.length);
  const placed = venues.filter((x) => x.at), elsewhere = venues.filter((x) => !x.at);
  // Companies elsewhere get a small cluster in the bottom-right corner.
  if (elsewhere.length) { const all = elsewhere.flatMap((x) => x.list); placed.push({ ex: "Elsewhere", v: { city: "Outside Europe", side: [-1, 0] }, list: all, med: median(all.map((c) => c.changePct).filter((p) => num(p) !== null)), at: [PROJ.w - 60, PROJ.h - 60], corner: true }); }

  let dots = "", halos = "", labels = "", pulses = "";
  const points = [];
  placed.forEach((g, gi) => {
    const list = [...g.list].sort((a, b) => Math.abs(b.excessSigma ?? b.sigma ?? 0) - Math.abs(a.excessSigma ?? a.sigma ?? 0));
    const R = SPACING * 0.62 * Math.sqrt(list.length) + DOT_R + 10;
    halos += `<circle class="halo" cx="${g.at[0].toFixed(1)}" cy="${g.at[1].toFixed(1)}" r="${R.toFixed(1)}" style="--hd:${(gi * 0.35).toFixed(2)}s"/>`;
    list.forEach((c, i) => {
      const rr = SPACING * 0.62 * Math.sqrt(i + 0.5), a = i * GOLDEN;
      const x = g.at[0] + rr * Math.cos(a), y = g.at[1] + rr * Math.sin(a);
      const stale = c.date !== date, sig = Math.abs(c.excessSigma ?? c.sigma ?? 0);
      points.push({ x, y, c });
      const delay = (0.25 + gi * 0.08 + i * 0.012).toFixed(3);
      dots += `<circle class="dot${stale ? " stale" : ""}" cx="${x.toFixed(1)}" cy="${y.toFixed(1)}" r="${DOT_R}" style="fill:${moveColor(stale ? null : c.changePct)};--d:${delay}s" data-i="${points.length - 1}"/>`;
      if (!stale && sig >= 2) pulses += `<circle class="pulse" cx="${x.toFixed(1)}" cy="${y.toFixed(1)}" r="${DOT_R}" style="stroke:${c.changePct >= 0 ? "var(--sw2-up)" : "var(--sw2-down)"};--d:${(Number(delay) + 0.6).toFixed(2)}s"/>`;
    });
    const [sx, sy] = g.v.side, lx = g.at[0] + sx * (R + 8), ly = g.at[1] + sy * (R + 8);
    const anchor = sx < 0 ? "end" : "start";
    labels += `<g class="lab" style="--d:${(0.6 + gi * 0.08).toFixed(2)}s"><text x="${lx.toFixed(1)}" y="${(ly - 4).toFixed(1)}" text-anchor="${anchor}" class="city">${esc(g.v.city)}</text>`
      + `<text x="${lx.toFixed(1)}" y="${(ly + 26).toFixed(1)}" text-anchor="${anchor}" class="stat">${g.list.length} · ${esc(pct(g.med))}</text></g>`;
  });
  stage.innerHTML = `<svg class="sw2-map-svg" viewBox="0 0 ${PROJ.w} ${PROJ.h}" role="img" aria-label="Map of Europe with ${s.companies.length} tracked companies at ${placed.length} exchanges, coloured by their last daily move">`
    + `<defs><radialGradient id="sw2-glow"><stop offset="0" stop-color="#6ca8ff" stop-opacity=".22"/><stop offset="1" stop-color="#6ca8ff" stop-opacity="0"/></radialGradient>`
    + `<linearGradient id="sw2-sweep" x1="0" x2="1"><stop offset="0" stop-color="#6ca8ff" stop-opacity="0"/><stop offset=".5" stop-color="#6ca8ff" stop-opacity=".07"/><stop offset="1" stop-color="#6ca8ff" stop-opacity="0"/></linearGradient></defs>`
    + `<image href="brand/europe-laea-sw2.svg" x="0" y="0" width="${PROJ.w}" height="${PROJ.h}"/>`
    + `<rect class="sweep" x="-300" y="0" width="300" height="${PROJ.h}" fill="url(#sw2-sweep)"/>`
    + `<g class="halos">${halos}</g><g class="pulses">${pulses}</g><g class="dots">${dots}</g><g class="labels">${labels}</g>`
    + `<circle class="focus" r="${DOT_R + 5}" visibility="hidden"/></svg>`;
  const svg = stage.querySelector("svg"), focus = svg.querySelector(".focus");
  const toSvg = (e) => { const r = svg.getBoundingClientRect(); return [(e.clientX - r.left) / r.width * PROJ.w, (e.clientY - r.top) / r.height * PROJ.h, r.width / PROJ.w]; };
  const nearest = (e) => {
    const [x, y, k] = toSvg(e); let best = null, bd = (18 / k) ** 2;
    for (const p of points) { const dd = (p.x - x) ** 2 + (p.y - y) ** 2; if (dd < bd) { bd = dd; best = p; } }
    return best;
  };
  const tipFor = (c) => `<strong>${esc(c.name)}</strong>${esc(c.ticker)} · ${esc(c.exchange)} · ${esc(c.sector)}<br><span class="m">${esc(nf(c.close, 2))} ${esc(c.currency)} · ${esc(pct(c.changePct, 2))}</span>`
    + (num(c.excessSigma ?? c.sigma) !== null ? `<br>${esc(Math.abs(c.excessSigma ?? c.sigma).toFixed(1))}σ move · volume ${esc(nf(c.rvol, 1))}× usual` : "")
    + (c.date !== date ? `<br>Last price ${esc(day(c.date))}` : "");
  svg.addEventListener("pointermove", (e) => {
    const p = nearest(e);
    if (!p) { focus.setAttribute("visibility", "hidden"); svg.style.cursor = ""; return hideTip(); }
    focus.setAttribute("cx", p.x); focus.setAttribute("cy", p.y); focus.setAttribute("visibility", "visible"); svg.style.cursor = "pointer";
    showTip(tipFor(p.c), e.clientX, e.clientY);
  });
  svg.addEventListener("pointerleave", () => { focus.setAttribute("visibility", "hidden"); hideTip(); });
  svg.addEventListener("click", (e) => { const p = nearest(e); if (p) location.href = companyUrl(p.c.ticker); });
  // Exchange list beside the map; hovering one lights up its cluster.
  $("sw2-exlist").innerHTML = venues.map((g) => `<li data-ex="${esc(g.ex)}"><span class="nk-dot" style="background:${moveColor(g.med)}"></span><b>${esc(g.v ? g.v.city.split(" · ")[0] : g.ex)}</b><span>${g.list.length}</span><span class="m">${esc(pct(g.med))}</span></li>`).join("");
  $("sw2-exlist").addEventListener("pointerover", (e) => {
    const li = e.target.closest("li"); svg.classList.toggle("dim", !!li);
    svg.querySelectorAll(".dot").forEach((n) => n.classList.toggle("lit", !!li && points[n.dataset.i].c.exchange === li.dataset.ex));
  });
  $("sw2-exlist").addEventListener("pointerleave", () => { svg.classList.remove("dim"); svg.querySelectorAll(".dot.lit").forEach((n) => n.classList.remove("lit")); });
}

/* ---------- count-up for the key numbers ---------- */
function countUp(root) {
  if (matchMedia("(prefers-reduced-motion: reduce)").matches) return;
  root.querySelectorAll(".nk-value").forEach((el) => {
    const node = el.firstChild; if (!node || node.nodeType !== 3) return;
    const m = node.textContent.match(/^([+−-]?)([\d,]+)(\.\d+)?(%?)$/); if (!m) return;
    const target = Number((m[2] + (m[3] || "")).replace(/,/g, "")), dec = m[3] ? m[3].length - 1 : 0, t0 = performance.now();
    const step = (t) => { const k = Math.min(1, (t - t0) / 1100), e = 1 - (1 - k) ** 3; node.textContent = m[1] + (target * e).toLocaleString("en-GB", { minimumFractionDigits: dec, maximumFractionDigits: dec }) + m[4]; if (k < 1) requestAnimationFrame(step); };
    requestAnimationFrame(step);
  });
}

/* ---------- heatmap ---------- */
function renderHeat(d) {
  const s = d.signals, box = $("sw2-heat");
  if (!s) { box.innerHTML = '<p class="sw2-empty">Prices are not available right now.</p>'; return; }
  const date = s.marketComparisonDate;
  const by = new Map();
  for (const c of s.companies) { if (!by.has(c.sector)) by.set(c.sector, []); by.get(c.sector).push(c); }
  const groups = [...by].map(([sector, list]) => {
    const live = list.filter((c) => num(c.changePct) !== null && c.date === date);
    return { sector, list: list.sort((a, b) => (b.changePct ?? -99) - (a.changePct ?? -99)), med: median(live.map((c) => c.changePct)) };
  }).sort((a, b) => b.list.length - a.list.length);
  box.innerHTML = groups.map((g) => `<div class="sw2-sector${g.list.length >= 12 ? " sw2-sector--wide" : ""}"><div class="sw2-sector-head"><h3>${esc(g.sector)}</h3><span>${esc(pct(g.med))} · ${g.list.length}</span></div><div class="sw2-tiles">`
    + g.list.map((c) => {
      const stale = c.date !== date;
      return `<a class="sw2-tile" href="${companyUrl(c.ticker)}" data-t="${esc(c.ticker)}"${stale ? " data-stale" : ""} style="background-color:${moveColor(stale ? null : c.changePct)}" aria-label="${esc(c.name)} ${esc(pct(c.changePct, 2))}${stale ? ", last price " + esc(day(c.date)) : ""}"><b>${esc(c.ticker.split(".")[0])}</b><span>${esc(pct(c.changePct))}</span></a>`;
    }).join("") + "</div></div>").join("");
  const byT = new Map(s.companies.map((c) => [c.ticker, c]));
  const tipFor = (c) => `<strong>${esc(c.name)}</strong>${esc(c.ticker)} · ${esc(c.exchange)}<br><span class="m">${esc(nf(c.close, 2))} ${esc(c.currency)} · ${esc(pct(c.changePct, 2))}</span>`
    + (num(c.excessSigma ?? c.sigma) !== null ? `<br>${esc(Math.abs(c.excessSigma ?? c.sigma).toFixed(1))}σ move · volume ${esc(nf(c.rvol, 1))}× usual` : "")
    + (c.date !== date ? `<br>Last price ${esc(day(c.date))} (no trade since)` : "");
  box.addEventListener("pointermove", (e) => { const a = e.target.closest(".sw2-tile"); if (!a) return hideTip(); showTip(tipFor(byT.get(a.dataset.t)), e.clientX, e.clientY); });
  box.addEventListener("pointerleave", hideTip);
  box.addEventListener("focusin", (e) => { const a = e.target.closest(".sw2-tile"); if (!a) return; const r = a.getBoundingClientRect(); showTip(tipFor(byT.get(a.dataset.t)), r.left, r.bottom); });
  box.addEventListener("focusout", hideTip);
  const rows = [...s.companies].sort((a, b) => (b.changePct ?? -99) - (a.changePct ?? -99));
  $("sw2-heat-table").innerHTML = `<div class="sw2-table-wrap"><table><thead><tr><th>Company</th><th>Sector</th><th>Exchange</th><th class="n">Close</th><th class="n">Change</th><th class="n">σ</th><th>Date</th></tr></thead><tbody>`
    + rows.map((c) => `<tr><td><a href="${companyUrl(c.ticker)}">${esc(c.name)}</a></td><td>${esc(c.sector)}</td><td>${esc(c.exchange)}</td><td class="n">${esc(nf(c.close, 2))} ${esc(c.currency)}</td><td class="n">${esc(pct(c.changePct, 2))}</td><td class="n">${esc(nf(c.excessSigma ?? c.sigma, 1))}</td><td>${esc(c.date)}</td></tr>`).join("")
    + "</tbody></table></div>";
}

/* ---------- movers ---------- */
function reasonFor(c, alerts) {
  const st = (c.stories || [])[0] || alerts.find((a) => a.kind === "news" && a.ticker === c.ticker);
  if (st) {
    const text = st.english || st.headline;
    const u = safeUrl(st.url);
    const lang = st.english || !st.lang || st.lang === "en" ? "" : ` (${st.lang})`;
    return `<p class="why">${u ? `<a href="${esc(u)}" target="_blank" rel="noopener noreferrer">${esc(text)}</a>` : esc(text)}${esc(lang)} <span class="meta">· ${esc(st.publisher || "")}</span></p>`;
  }
  return `<p class="why none">No company news found yet${num(c.rvol) !== null ? ` · volume ${esc(c.rvol.toFixed(1))}× usual` : ""}.</p>`;
}
function renderMovers(d) {
  const s = d.signals, box = $("sw2-movers");
  if (!s) { box.innerHTML = '<li class="sw2-empty">Not available right now.</li>'; return; }
  const rows = compared(s).filter((c) => !c.thin || Math.abs(c.excessSigma ?? c.sigma ?? 0) >= 3)
    .sort((a, b) => Math.abs(b.excessSigma ?? b.sigma ?? 0) - Math.abs(a.excessSigma ?? a.sigma ?? 0)).slice(0, 8);
  box.innerHTML = rows.map((c) => {
    const dir = c.changePct >= 0 ? "up" : "down", sig = c.excessSigma ?? c.sigma;
    return `<li class="sw2-mover"><span class="sw2-arrow" data-dir="${dir}" aria-label="${dir}">${dir === "up" ? "▲" : "▼"}</span>`
      + `<div><a class="name" href="${companyUrl(c.ticker)}">${esc(c.name)}</a><div class="meta">${esc(c.ticker)} · ${esc(c.sector)}</div></div>`
      + `<div class="num">${esc(pct(c.changePct, 2))}<small>${esc(nf(Math.abs(sig ?? 0), 1))}σ</small></div>${reasonFor(c, s.alerts || [])}</li>`;
  }).join("") || '<li class="sw2-empty">No unusual moves today.</li>';
}

/* ---------- filings ---------- */
function renderFilings(d) {
  const items = [];
  for (const f of d.sec?.items || []) items.push({ t: f.published, title: `${f.name}: ${f.headline}`, url: f.url, src: "SEC EDGAR", chip: f.form, ticker: f.ticker });
  for (const f of d.nasdaq?.items || []) items.push({ t: f.published, title: f.title, url: f.url, src: "Nasdaq Nordic", chip: f.category === "Nordic exchange notices" ? "Exchange notice" : "Company release" });
  for (const f of d.news?.items || []) if (f.type === "disclosure") items.push({ t: f.published, title: `${f.name}: ${f.english || f.headline}`, url: f.url, src: f.publisher, chip: "Disclosure", ticker: f.ticker });
  const seen = new Set();
  const list = items.filter((x) => safeUrl(x.url) && !seen.has(x.url) && seen.add(x.url))
    .sort((a, b) => String(b.t).localeCompare(String(a.t))).slice(0, 9);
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
      + `<div class="chg">${esc(pct(x.changePct, 2))} today · ${esc(pct(x.monthPct))} 1m</div>`
      + (p !== null ? `<div class="sw2-range" role="img" aria-label="At ${p}% of its one-year range"><i style="left:${Math.min(100, Math.max(0, p))}%"></i></div><div class="sw2-range-l"><span>${esc(nf(x.yearLow, x.yearLow >= 1000 ? 0 : 2))}</span><span>1-year range</span><span>${esc(nf(x.yearHigh, x.yearHigh >= 1000 ? 0 : 2))}</span></div>` : "")
      + (x.proxy ? `<span class="sw2-proxy">ETF proxy · ${esc(x.ticker)}</span>` : "") + "</div>";
  }).join("") || '<p class="sw2-empty">Commodity prices are not available right now.</p>';
}

/* ---------- data and coverage ---------- */
function renderData(d) {
  const h = d.health || {}, nq = h.newsQuality || {}, pf = h.priceFreshness || {};
  const cov = [
    ["Prices compared today", `${nf(pf.equities?.comparable)}<small> / ${nf(pf.total)}</small>`, pf.status === "coverage_ok" ? "Coverage OK" : "Coverage check needed"],
    ["Articles in the archive", nf(nq.total), `${nf(nq.issuerLinked)} issuer-confirmed · ${nf(nq.duplicates)} duplicates removed`],
    ["SEC filings tracked", nf(d.sec?.items?.length), `${nf(Object.keys(d.sec?.issuers || {}).length)} US issuers`],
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
  btn.addEventListener("click", () => { const open = drawer.hidden; drawer.hidden = !open; btn.setAttribute("aria-expanded", String(open)); });
  drawer.addEventListener("click", (e) => { if (e.target.closest("a")) { drawer.hidden = true; btn.setAttribute("aria-expanded", "false"); } });
}

async function main() {
  setupDrawer();
  const keys = Object.keys(FILES);
  const vals = await Promise.all(keys.map((k) => load(FILES[k])));
  const d = Object.fromEntries(keys.map((k, i) => [k, vals[i]]));
  for (const [fn, f] of [["hero", renderHero], ["map", renderMap], ["heat", renderHeat], ["movers", renderMovers], ["filings", renderFilings], ["macro", renderMacro], ["comm", renderComm], ["data", renderData]]) {
    try { f(d); } catch (err) { console.error("Stockwatch overview section failed:", fn, err); }
  }
  countUp($("sw2-kpis"));
}
main();
