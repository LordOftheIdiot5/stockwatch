// Stocks & sectors (new design): one screener over every tracked listing.
import {arrivals} from "./company-arrivals.js";
import { SERIES_COLORS, companyIndex, quoteLink, priceCell, $, esc, num, nf, pct, day, longDay, median, norm, companyUrl, loadAll, moveColor, comparisonSample, sessionLabel, universe, favorites, spark, drawer, fresh } from "./common-v2.js?v=2h10";

const PAGE = 150;
const state = { q: "", venue: "", sector: "", cov: "", quick: "", sort: "move", dir: "desc", shown: PAGE };

function value(u, key, sample, news) {
  const c = u.c, live = sample.includes(c);
  switch (key) {
    case "name": return u.name.toLowerCase();
    case "venue": return (u.venue || "").toLowerCase();
    case "sector": return (u.sector || "").toLowerCase();
    case "price": return c ? c.close : u.ms ? u.ms.close : null;
    case "move": return live ? c.changePct : null;
    case "sigma": return live && num(c.excessSigma ?? c.sigma) !== null ? Math.abs(c.excessSigma ?? c.sigma) : null;
    case "rvol": return live ? num(c.rvol) : null;
    case "news": return news.get(u.id) || 0;
    default: return null;
  }
}

async function main() {
  drawer();
  const d = await loadAll({ history:"data/company-history-v1.json", signals: "data/signals.json", listing: "data/listing-coverage-v1.json", grid: "data/grid-listing-expansion-v1.json",
    context: "data/context.json", ms: "data/marketstack-closes-v1.json", en: "data/euronext-closes-v1.json", us: "data/us-closes-v1.json", no: "data/nordic-closes-v1.json", as: "data/asia-closes-v1.json", ca: "data/canada-closes-v1.json", hr: "data/croatia-closes-v1.json", ni: "data/india-closes-v1.json", cb: "data/cboe-eod-closes-v1.json", news: "data/news-latest.json", newsU: "data/news-universe/latest.json",
    fund: "data/fundamentals-esef-v1.json", sec: "data/fundamentals-sec-v1.json" });
  fresh($("pg-fresh"), d.signals?.generated);
  if(!companyIndex(d)){
    $("st-lede").textContent="The directory is updating. Reload to check the latest release.";
    $("st-count").textContent="Company count unavailable.";
    return;
  }
  const all = universe(d,true), sample = comparisonSample(d.signals), added = arrivals(d);
  const recent=$("st-quick").querySelector('[data-q="new"]');
  recent.disabled=!added;
  if(!added)recent.textContent="Addition dates unavailable";
  const listed=all.filter(u=>u.kind!=="unlisted");
  const news = new Map(), cut = Date.now() - 7 * 864e5;
  for (const x of [...(d.news?.items || []), ...(d.newsU?.items || [])]) if (Date.parse(x.published) >= cut && x.identityTier !== "review_candidate") news.set(x.ticker, (news.get(x.ticker) || 0) + 1);
  $("st-date").textContent = sessionLabel(d.signals, sample.date);
  const nMs = all.filter((u) => u.ms).length;
  const compared = listed.filter(u => sample.includes(u.c)).length;
  const summary = compared ? `${nf(compared)} listings compared from ${sample.previous} to ${sample.date}.`
    : "No shared pair of closing dates available.";
  $("st-lede").textContent = `${summary} Sector moves are medians of those listings. ${nf(d.issuersV1.coverage.total)} companies overall, including ${nf(d.issuersV1.coverage.unlisted)} unlisted. ${nf(listed.length)} listings across ${nf(new Set(listed.map(u => u.venue).filter(Boolean)).size)} exchanges.`;
  if (nMs) $("st-lede").textContent += ` ${nf(nMs)} separate end-of-day quotes are shown outside the comparison.`;
  document.querySelector(".st-table th:nth-child(9)").textContent = "Recent prices";

  // Compact layouts hide some table headers. Keep signed ordering accessible
  // without a horizontal hunt for the Change column.
  const order = document.createElement("div");
  order.className = "sw2-chips";
  order.setAttribute("role", "group");
  order.setAttribute("aria-label", "Order by signed change");
  order.innerHTML = '<button type="button" data-move="desc">Gainers first</button><button type="button" data-move="asc">Decliners first</button>';
  $("st-count").before(order);
  order.addEventListener("click", event => {
    const button = event.target.closest("[data-move]");
    if (!button) return;
    state.sort = "move";
    state.dir = button.dataset.move;
    draw();
  });

  const params = new URLSearchParams(location.search);
  state.sector = params.get("sector") || ""; state.venue = params.get("venue") || ""; state.q = params.get("q") || "";
  const opts = (sel, values) => { sel.innerHTML = sel.options[0].outerHTML + values.map((v) => `<option>${esc(v)}</option>`).join(""); };
  opts($("st-venue"), [...new Set(all.map((u) => u.venue).filter(Boolean))].sort());
  opts($("st-sector"), [...new Set(all.map((u) => u.sector).filter(Boolean))].sort());
  $("st-venue").value = state.venue; $("st-sector").value = state.sector; $("st-q").value = state.q;

  // The numerator and denominator both count listings, including distinct share classes.
  const bySector = new Map();
  for (const u of listed) {
    if (!u.sector) continue;
    if (!bySector.has(u.sector)) bySector.set(u.sector, []);
    bySector.get(u.sector).push(u);
  }
  const sectors = [...bySector].map(([s, us]) => {
    const changes = us.filter(u => sample.includes(u.c)).map(u => u.c.changePct);
    return { s, n: us.length, eligible: changes.length, med: median(changes) };
  }).sort((a,b) => b.n - a.n).slice(0,18);
  const drawSectors = () => { $("st-sectors").innerHTML = sectors.map((x) => `<button type="button" data-s="${esc(x.s)}" aria-pressed="${x.s === state.sector}">${esc(x.s)}<b style="color:${x.med === null ? "var(--nk-faint)" : x.med >= 0 ? "var(--nk-up)" : "var(--nk-down)"}">${x.med === null ? "–" : esc(pct(x.med))}</b><span>${x.eligible}/${x.n} listings</span></button>`).join(""); };

  const quick = {
    new: (u) => added?.has(u.issuer.id),
    move3: (u) => Math.abs(value(u, "move", sample, news) ?? 0) >= 3,
    sigma2: (u) => (value(u, "sigma", sample, news) ?? 0) >= 2,
    vol: (u) => (value(u, "rvol", sample, news) ?? 0) >= 2.5,
    news: (u) => (news.get(u.id) || 0) > 0,
    fund: (u) => !!u.fund,
    fav: (u) => favorites.get().has(u.id),
  };
  const limit = Math.min(4, SERIES_COLORS.length);
  const byId = new Map(all.map(u => [u.id, u]));
  const requested = [...new Set((params.get("c") || "").split(",").filter(Boolean))];
  const selected = new Set(requested.filter(id => byId.has(id)).slice(0, limit));
  const label = u => u.kind === "unlisted" ? u.name : u.name + " · " + (u.c?.ticker || u.symbol || u.id);
  let warning = requested.length > selected.size ? "Some selections were unavailable or over the limit." : "";
  function syncSelection() {
    const url = new URL(location.href);
    for (const key of ["q", "venue", "sector", "cov", "quick", "sort", "dir", "shown"]) {
      const value = state[key];
      if (value && !(key === "shown" && value === PAGE)) url.searchParams.set(key, value);
      else url.searchParams.delete(key);
    }
    if (selected.size) url.searchParams.set("c", [...selected].join(","));
    else url.searchParams.delete("c");
    history.replaceState(null, "", url);
    $("st-selected").innerHTML = [...selected].map(id => {
      const name = esc(label(byId.get(id)));
      return `<li><button type="button" data-drop="${esc(id)}" aria-label="Remove ${name}">${name} ×</button></li>`;
    }).join("");
    $("st-limit").textContent = warning || (selected.size < 2 ? `Choose 2 to ${limit} listings or companies`
      : selected.size === limit ? "List full. Remove one to add another." : `${selected.size} of ${limit} selected`);
    const open = $("st-open");
    open.textContent = selected.size ? "Compare (" + selected.size + ")" : "Compare";
    open.setAttribute("aria-disabled", String(selected.size < 2));
    if (selected.size < 2) open.removeAttribute("href");
    else {
      const target = new URL("terminal-v2.html", location.href);
      target.searchParams.set("tab", "co");
      target.searchParams.set("from", "stocks");
      for (const key of ["q", "venue", "sector", "cov", "quick", "sort", "dir", "shown", "c"])
        if (url.searchParams.has(key)) target.searchParams.set(key, url.searchParams.get(key));
      open.href = target.href;
    }
    $("st-rows").querySelectorAll("[data-compare]").forEach(button => {
      const chosen = selected.has(button.dataset.compare);
      button.setAttribute("aria-pressed", String(chosen));
      button.textContent = chosen ? "✓ Selected" : "+ Compare";
      button.disabled = !chosen && selected.size >= limit;
    });
  }
  $("st-rows").addEventListener("click", e => {
    const button = e.target.closest("[data-compare]");
    if (!button) return;
    const id = button.dataset.compare;
    if (!selected.delete(id) && selected.size < limit) selected.add(id);
    warning = "";
    syncSelection();
  });
  $("st-selected").addEventListener("click", e => {
    const button = e.target.closest("[data-drop]");
    if (!button) return;
    selected.delete(button.dataset.drop);
    warning = "";
    syncSelection();
    ($("st-selected").querySelector("button") || $("st-q")).focus();
  });

  const valid = (key, choices, fallback = "") => choices.includes(params.get(key)) ? params.get(key) : fallback;
  state.cov = valid("cov", ["scan","ms","none"]);
  state.quick = valid("quick", Object.keys(quick).filter(k => k !== "new" || added));
  const sorts = [...document.querySelectorAll(".st-table [data-sort]")].map(b => b.dataset.sort);
  if (state.quick === "new") sorts.push("added");
  state.sort = valid("sort", sorts, state.quick === "new" ? "added" : "move");
  state.dir = valid("dir", ["asc","desc"], "desc");
  const shown = Number(params.get("shown"));
  if (Number.isSafeInteger(shown) && shown > PAGE && shown <= all.length + PAGE && shown % PAGE === 0)
    state.shown = shown;
  $("st-cov").value = state.cov;
  $("st-quick").querySelectorAll("[data-q]").forEach(b => b.setAttribute("aria-pressed", String(b.dataset.q === state.quick)));

  function draw() {
    const q = norm(state.q);
    let rows = all.filter((u) => (!q || norm(u.name).includes(q) || norm(u.id).includes(q) || norm(u.isin).includes(q) || norm(u.symbol).includes(q) || norm(u.issuer.aliases.join(" ")).includes(q) || norm(u.issuer.name).includes(q))
      && (!state.venue || u.venue === state.venue) && (!state.sector || u.sector === state.sector)
      && (!state.cov || (state.cov === "scan" ? u.c : state.cov === "ms" ? u.ms : u.kind!=="unlisted" && !u.c && !u.ms))
      && (!state.quick || quick[state.quick](u)));
    const dir = state.dir === "asc" ? 1 : -1;
    if(state.sort==="added")rows.sort((a,b)=>added.get(b.issuer.id)-added.get(a.issuer.id)||a.name.localeCompare(b.name));
    else rows.sort((a, b) => {
      const x = value(a, state.sort, sample, news), y = value(b, state.sort, sample, news);
      if (x === null && y === null) return a.name.localeCompare(b.name);
      if (x === null) return 1; if (y === null) return -1;
      if (state.sort === "price") {
        const qa = a.c || a.ms, qb = b.c || b.ms;
        const group = q => [q.currency, q.date, q.src || "scan"].join("/");
        if (group(qa) !== group(qb)) return group(qa).localeCompare(group(qb));
      }
      return (x < y ? -1 : x > y ? 1 : 0) * dir;
    });
    const companies=new Set(rows.map(r=>r.issuer.id)).size;
    const unlisted=rows.filter(u=>u.kind==="unlisted").length;
    $("st-count").textContent = `${nf(companies)} ${companies===1?"company":"companies"} · ${nf(rows.length-unlisted)} listings · ${nf(unlisted)} unlisted${state.sort === "price" ? " · Prices grouped by currency, date and source" : ""}`;
    const favs = favorites.get();
    $("st-rows").innerHTML = rows.slice(0, state.shown).map((u) => {
      const c = u.c, live = sample.includes(c), move = live ? c.changePct : null;
      const price = u.kind==="unlisted" ? '<span class="muted">N/A</span>' : !c && !u.ms && quoteLink(u)
        ? `<a href="${esc(quoteLink(u))}" target="_blank" rel="noopener noreferrer">View price ↗<small style="display:block">Yahoo · ${esc(u.quoteSymbol)}</small></a>`
        : priceCell(c || u.ms);
      return `<tr><td><button type="button" class="star${favs.has(u.id) ? " on" : ""}" data-fav="${esc(u.id)}" aria-pressed="${favs.has(u.id)}" aria-label="${favs.has(u.id) ? "Remove" : "Add"} ${esc(u.name)} ${favs.has(u.id) ? "from" : "to"} the watchlist">★</button></td>`
        + `<td><a href="${companyUrl(u.id)}">${esc(u.name)}</a><span>${esc(c?.ticker || u.symbol || (u.kind==="unlisted"?"Unlisted":u.id))}</span>${added?.has(u.issuer.id)?`<span class="cp-added">New · ${esc(day(new Date(added.get(u.issuer.id)).toISOString()))}</span>`:""}<button class="st-pick" type="button" data-compare="${esc(u.id)}" aria-label="Compare ${esc(label(u))}"></button></td><td>${esc(u.venue || "")}</td><td class="hide-s">${esc(u.sector || "")}</td>`
        + `<td class="n">${price}</td><td class="n">${move !== null ? `<b class="${move >= 0 ? "up" : "down"}" style="background:${moveColor(move)};padding:2px 6px;border-radius:4px;color:#fff">${esc(pct(move, 2))}</b>` : `<span class="muted">${u.kind === "unlisted" ? "N/A" : "–"}</span>`}</td>`
        + `<td class="n hide-s">${live && num(c.excessSigma ?? c.sigma) !== null ? esc(Math.abs(c.excessSigma ?? c.sigma).toFixed(1)) : ""}</td>`
        + `<td class="n hide-s">${live && num(c.rvol) !== null ? esc(c.rvol.toFixed(1)) + "×" : ""}</td>`
        + `<td class="hide-m">${c ? spark(c.spark, 110, 28) : ""}</td><td class="n hide-s">${news.get(u.id) ? nf(news.get(u.id)) : ""}</td></tr>`;
    }).join("") || '<tr><td colspan="10" class="sw2-empty">Nothing matches these filters.</td></tr>';
    $("st-more").hidden = rows.length <= state.shown;
    $("st-more").textContent = `Show more (${nf(Math.max(0,rows.length - state.shown))} left)`;
    order.querySelectorAll("button").forEach(b => b.setAttribute("aria-pressed", String(state.sort === "move" && state.dir === b.dataset.move)));
    document.querySelectorAll(".st-table th button").forEach(b => {
      if (b.dataset.sort === state.sort) b.dataset.dir = state.dir;
      else delete b.dataset.dir;
      const th = b.closest("th");
      if (b.dataset.sort === state.sort) th.setAttribute("aria-sort", state.dir === "asc" ? "ascending" : "descending");
      else th.removeAttribute("aria-sort");
    });
    syncSelection();
    drawSectors();
  }
  let t = 0;
  $("st-q").addEventListener("input", () => { clearTimeout(t); t = setTimeout(() => { state.q = $("st-q").value.trim(); state.shown = PAGE; draw(); }, 150); });
  for (const [id, k] of [["st-venue", "venue"], ["st-sector", "sector"], ["st-cov", "cov"]]) $(id).addEventListener("change", (e) => { state[k] = e.target.value; state.shown = PAGE; draw(); });
  $("st-filters").addEventListener("submit", (e) => e.preventDefault());
  $("st-quick").addEventListener("click", (e) => { const b = e.target.closest("button"); if (!b) return; state.quick = b.dataset.q; if(state.quick==="new"){state.sort="added";state.dir="desc"}else if(state.sort==="added"){state.sort="move";state.dir="desc"} state.shown = PAGE; $("st-quick").querySelectorAll("button").forEach((x) => x.setAttribute("aria-pressed", String(x === b))); draw(); });
  $("st-sectors").addEventListener("click", (e) => { const b = e.target.closest("button"); if (!b) return; state.sector = state.sector === b.dataset.s ? "" : b.dataset.s; $("st-sector").value = state.sector; state.shown = PAGE; draw(); });
  document.querySelector(".st-table thead").addEventListener("click", (e) => { const b = e.target.closest("button[data-sort]"); if (!b) return; const text = ["name", "venue", "sector"].includes(b.dataset.sort);
    state.dir = state.sort === b.dataset.sort ? (state.dir === "desc" ? "asc" : "desc") : text ? "asc" : "desc"; state.sort = b.dataset.sort; draw(); });
  $("st-rows").addEventListener("click", (e) => { const b = e.target.closest("[data-fav]"); if (!b) return; const on = favorites.toggle(b.dataset.fav); b.classList.toggle("on", on); b.setAttribute("aria-pressed", String(on)); if(state.quick==="fav")draw(); });
  $("st-more").addEventListener("click", () => { state.shown += PAGE; draw(); });
  draw();
}
main();
