/* Stockwatch Intelligence map: read this site's live data, then start the V13 renderer.
   - data/signals.json: the hourly scan's dated closes (priceStatus "reported" only).
   - data/onboarding-registry.json: companies admitted through onboarding; new admissions appear after
     the next hourly scan, with no deploy. Placement uses the exchange only; unlisted stay "Unlocated".
   If a file cannot be read or fails its checks, the renderer keeps its snapshot for that part and the
   source notes say so. Built by scripts/prepare_intelligence_map.py. */
(function () {
  "use strict";
  var me = document.currentScript;
  var files = (me && me.dataset.scripts || "").split(/\s+/).filter(Boolean);
  var base = (me && me.dataset.data) || "/data/";
  var ID = /^(listing:[A-Z0-9]{4}:[A-Z0-9.\-]{1,20}|entity:[A-Z]{2}:[A-Z0-9]{1,40})$/;
  var EXTRA_VENUES = { XHKG: "HKSE" };
  var DAY = /^\d{4}-\d{2}-\d{2}$/;

  function get(name) {
    return fetch(base + name, { cache: "no-cache" }).then(function (r) {
      if (!r.ok) throw new Error(name + " " + r.status);
      return r.json();
    });
  }

  function prices(s) {
    var out = {}, n = 0;
    (s && Array.isArray(s.companies) ? s.companies : []).forEach(function (c) {
      if (!c || c.priceStatus !== "reported" || typeof c.ticker !== "string") return;
      if (typeof c.close !== "number" || !isFinite(c.close) || typeof c.changePct !== "number" || !isFinite(c.changePct)) return;
      if (!DAY.test(String(c.date || ""))) return;
      out[c.ticker] = { close: c.close, change: c.changePct, currency: String(c.currency || ""), date: c.date };
      n++;
    });
    if (n < 20) throw new Error("too few dated closes");
    return { generated: String(s.generated || ""), date: String(s.marketComparisonDate || ""), count: n, prices: out, extra: {} };
  }

  // End-of-day closes for listings the hourly scan does not price: Cboe Europe (CEUX order-book close,
  // free to distribute as End of Day Data, Cboe named) and Marketstack (free plan, refreshed every few
  // weeks). The scan always wins; each close keeps its own date and source.
  function fill(p, doc, src) {
    if (!p || !doc || !Array.isArray(doc.rows)) return;
    var n = 0;
    doc.rows.forEach(function (r) {
      if (!r || typeof r.listingId !== "string" || p.prices[r.listingId]) return;
      if (typeof r.close !== "number" || !isFinite(r.close) || r.close <= 0 || !DAY.test(String(r.date || ""))) return;
      var ch = typeof r.changePct === "number" && isFinite(r.changePct) ? r.changePct : null;
      if (ch === null && r.previous && typeof r.previous.close === "number" && r.previous.close > 0 && String(r.previous.date) < r.date)
        ch = Math.round((r.close / r.previous.close - 1) * 10000) / 100;
      p.prices[r.listingId] = { close: r.close, change: ch, currency: String(r.currency || ""), date: r.date, src: src };
      n++;
    });
    p.extra[src] = n;
    p.count += n;
  }

  function registry(g) {
    if (!g || g.schema !== 1 || !Array.isArray(g.added)) throw new Error("registry schema");
    var adds = [];
    g.added.forEach(function (c) {
      if (!c || c.status !== "enabled" || typeof c.id !== "string" || !ID.test(c.id)) return;
      var unlisted = c.kind === "unlisted", mic = String(c.mic || "").toUpperCase();
      adds.push({
        id: c.id, name: String(c.name || c.id).slice(0, 200),
        venue: unlisted || !mic ? "Unlocated" : (EXTRA_VENUES[mic] || mic),
        sector: String(c.sector || "").slice(0, 80), kind: unlisted ? "unlisted" : "listed"
      });
    });
    return { source: "data/onboarding-registry.json", generation: g.generation, signed: !!g.signed, additions: adds };
  }

  function note(p, r) {
    var foot = document.querySelector(".sourcefoot details");
    if (!foot) return;
    var el = document.createElement("p");
    el.className = "nordl-live-note";
    var extra = 0, more = [];
    if (p) Object.keys(p.extra).forEach(function (k) {
      if (!p.extra[k]) return;
      extra += p.extra[k];
      more.push(p.extra[k] + (k === "Cboe" ? " from Cboe Europe end-of-day closes (source: Cboe Europe; Cboe's close, not the primary exchange's official close)"
                                           : " from " + k + " end-of-day closes"));
    });
    el.textContent = (p ? "Live: dated closes for " + p.count + " companies: " + (p.count - extra) + " from the Stockwatch hourly scan of " +
                          p.generated.slice(0, 16).replace("T", " ") + " UTC" + (more.length ? "; " + more.join("; ") : "") + "."
                        : "Live prices could not be read; quotes below are the snapshot's.") + " " +
                     (r ? "Companies: onboarding registry generation " + r.generation + "."
                        : window.NORDL_REGISTRY_LIVE ? "Companies: registry from the last site build (generation " + window.NORDL_REGISTRY_LIVE.generation + ")."
                        : "The onboarding registry could not be read; newly admitted companies are missing.");
    var summary = foot.querySelector("summary");
    foot.insertBefore(el, summary ? summary.nextSibling : foot.firstChild);
  }

  function start() {
    var i = 0;
    (function next() {
      if (i >= files.length) { window.NORDL_MAP_READY = true; document.dispatchEvent(new Event("nordl-map-ready")); return; }
      var s = document.createElement("script");
      s.src = files[i++];
      s.onload = next;
      s.onerror = next;
      document.body.appendChild(s);
    })();
  }

  Promise.all([
    get("signals.json").then(prices).catch(function () { return null; }),
    get("onboarding-registry.json").then(registry).catch(function () { return null; }),
    get("cboe-eod-closes-v1.json").catch(function () { return null; }),
    get("marketstack-closes-v1.json").catch(function () { return null; })
  ]).then(function (r) {
    fill(r[0], r[2], "Cboe");
    fill(r[0], r[3], "Marketstack");
    if (r[0]) window.NORDL_PRICES_LIVE = r[0];
    if (r[1]) window.NORDL_REGISTRY_LIVE = r[1];
    start();
    note(r[0], r[1]);
  });
})();
