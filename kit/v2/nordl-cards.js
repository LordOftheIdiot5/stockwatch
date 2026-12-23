/* nordl-cards v2.0 — one card language for every Nordl site.
   Copy this file (with nordl-kit.css v2) into a site; never link it from another domain.

   Every card shows a value, its unit, state (icon + word, never colour alone), freshness and, where given,
   a small history. Every card has a "Data" button that opens the data card: what the number is, observed vs
   collected time, source and terms, the seven permissions from the Nordl rights register, archive status and
   lineage. Unknown permissions are shown as restricted.

   API
     NordlCards.mount(container, specs, {sources})  -> renders cards into container
     NordlCards.card(spec, {sources})               -> one card element
     NordlCards.loadSources(url)                    -> Promise of the register projection (sources.json)
     NordlCards.freshChip(spec)                     -> freshness chip only (for a site's own card design)
     NordlCards.dataButton(spec, {sourcesUrl})      -> Data button only; loads sources.json on first click
   Spec
     {type:"stat"|"range"|"spark"|"feed"|"table", label, value, unit, digits, change:{value, unit, text},
      meaning, observedAt, collectedAt, fresh:{freshHours, oldHours}, state:"ok"|"watch"|"alert",
      history:[{t, v}], range:{min, max, minLabel, maxLabel, normal}, items:[{when, title, detail, url}],
      columns:[...], rows:[[...]], data:{sourceId, source, sourceUrl, terms, termsUrl, archive, lineage:[...],
      object:{type, name, url}, note}}
*/
(function () {
  "use strict";

  var PERMISSIONS = [
    ["internal_research", "Internal research"],
    ["permanent_retention", "Permanent retention"],
    ["public_display", "Public display"],
    ["commercial_redistribution", "Commercial redistribution"],
    ["derived_analytics", "Derived analytics"],
    ["api_delivery", "API delivery"],
    ["broadcast", "Broadcast"]
  ];
  var STATUS = {
    allowed: ["✓", "Allowed"],
    allowed_with_conditions: ["✓", "Allowed with conditions"],
    not_allowed: ["✕", "Not allowed"],
    unknown: ["?", "Unknown, treated as restricted"]
  };
  var STATE = { ok: ["●", "Normal"], watch: ["▲", "Watch"], alert: ["◆", "Alert"] };

  function el(tag, cls, text) {
    var e = document.createElement(tag);
    if (cls) e.className = cls;
    if (text != null) e.textContent = text;
    return e;
  }
  function svg(tag, attrs) {
    var e = document.createElementNS("http://www.w3.org/2000/svg", tag);
    for (var k in attrs) e.setAttribute(k, attrs[k]);
    return e;
  }
  function finite(x) { return typeof x === "number" && isFinite(x); }
  function fmt(v, digits) {
    if (!finite(v)) return "—";
    var d = digits != null ? digits : Math.abs(v) >= 100 ? 0 : Math.abs(v) >= 10 ? 1 : 2;
    return v.toLocaleString("en-GB", { minimumFractionDigits: d, maximumFractionDigits: d });
  }
  function utc(iso) {
    var t = Date.parse(iso);
    if (!isFinite(t)) return null;
    return new Date(t).toISOString().slice(0, 16).replace("T", " ") + " UTC";
  }
  function ago(iso, now) {
    var t = Date.parse(iso);
    if (!isFinite(t)) return "time unknown";
    var m = Math.round((now - t) / 60000);
    if (m < 0) return "scheduled " + utc(iso);
    if (m < 1) return "just now";
    if (m < 60) return m + " min ago";
    var h = Math.round(m / 60);
    if (h < 48) return h + " h ago";
    return Math.round(h / 24) + " days ago";
  }
  function freshness(spec, now) {
    var f = spec.fresh || {};
    var t = Date.parse(spec.observedAt);
    if (!isFinite(t)) return "archive";
    var h = (now - t) / 3600000;
    if (h <= (f.freshHours != null ? f.freshHours : 3)) return "fresh";
    if (h <= (f.oldHours != null ? f.oldHours : 48)) return "old";
    return "archive";
  }
  var FRESH_WORD = { fresh: "Fresh", old: "Delayed", archive: "Archive" };

  function freshChip(spec) {
    var s = el("span", "nk-fresh");
    s.append(el("span", "nk-dot"), el("span", "nkc-fresh-text"));
    function update() {
      var now = Date.now(), state = freshness(spec, now);
      s.dataset.fresh = state;
      s.lastChild.textContent = FRESH_WORD[state] + " · " + ago(spec.observedAt, now);
      var exact = utc(spec.observedAt);
      s.title = exact ? "Observed " + exact : "Observation time not supplied";
    }
    update();
    s._nkUpdate = update;
    tick();
    return s;
  }
  // One timer for every freshness chip on the page; paused while the tab is hidden.
  var ticking = false;
  function tick() {
    if (ticking) return;
    ticking = true;
    setInterval(function () {
      if (document.hidden) return;
      document.querySelectorAll(".nk-fresh").forEach(function (f) { if (f._nkUpdate) f._nkUpdate(); });
    }, 60000);
  }

  function spark(history, unit, digits) {
    var pts = (history || []).filter(function (p) { return finite(p.v) && isFinite(Date.parse(p.t)); });
    var box = el("div", "nkc-spark");
    if (pts.length < 2) return box;
    var W = 300, H = 64, lo = Infinity, hi = -Infinity;
    pts.forEach(function (p) { lo = Math.min(lo, p.v); hi = Math.max(hi, p.v); });
    var span = hi - lo || 1;
    var xy = pts.map(function (p, i) { return [i / (pts.length - 1) * W, H - 6 - (p.v - lo) / span * (H - 12)]; });
    var s = svg("svg", { viewBox: "0 0 " + W + " " + H, preserveAspectRatio: "none", role: "img",
      "aria-label": "History: " + pts.length + " values from " + pts[0].t.slice(0, 10) + " to " + pts[pts.length - 1].t.slice(0, 10) +
        ", low " + fmt(lo, digits) + ", high " + fmt(hi, digits) + " " + (unit || "") });
    var d = xy.map(function (p, i) { return (i ? "L" : "M") + p[0].toFixed(1) + " " + p[1].toFixed(1); }).join("");
    s.append(svg("path", { d: d + "L" + W + " " + H + "L0 " + H + "Z", class: "nkc-area" }),
      svg("path", { d: d, class: "nkc-line", "vector-effect": "non-scaling-stroke" }));
    var last = xy[xy.length - 1];
    var dot = svg("circle", { cx: last[0], cy: last[1], r: 3.5, class: "nkc-end" });
    var cross = svg("line", { x1: 0, x2: 0, y1: 0, y2: H, class: "nkc-cross", visibility: "hidden" });
    s.append(cross, dot);
    var tip = el("div", "nkc-tip");
    tip.hidden = true;
    box.append(s, tip);
    var range = el("div", "nkc-spark-range");
    range.append(el("span", null, "Low " + fmt(lo, digits)), el("span", null, "High " + fmt(hi, digits)));
    box.append(range);
    // Hover layer: hit area is the whole chart, not the line.
    s.addEventListener("pointermove", function (ev) {
      var r = s.getBoundingClientRect();
      var i = Math.max(0, Math.min(pts.length - 1, Math.round((ev.clientX - r.left) / r.width * (pts.length - 1))));
      cross.setAttribute("x1", xy[i][0]); cross.setAttribute("x2", xy[i][0]); cross.setAttribute("visibility", "visible");
      dot.setAttribute("cx", xy[i][0]); dot.setAttribute("cy", xy[i][1]);
      tip.hidden = false;
      tip.textContent = pts[i].t.slice(0, 16).replace("T", " ") + " · " + fmt(pts[i].v, digits) + " " + (unit || "");
      tip.style.left = Math.min(Math.max((ev.clientX - r.left), 40), r.width - 40) + "px";
    });
    s.addEventListener("pointerleave", function () {
      cross.setAttribute("visibility", "hidden"); tip.hidden = true;
      dot.setAttribute("cx", last[0]); dot.setAttribute("cy", last[1]);
    });
    return box;
  }

  function rangeBar(spec) {
    var r = spec.range || {}, box = el("div", "nkc-range");
    if (!finite(r.min) || !finite(r.max) || !finite(spec.value) || r.max <= r.min) return box;
    var pos = function (v) { return Math.max(0, Math.min(100, (v - r.min) / (r.max - r.min) * 100)); };
    var track = el("div", "nkc-range-track");
    track.setAttribute("role", "img");
    track.setAttribute("aria-label", "Value " + fmt(spec.value, spec.digits) + " on a scale from " + fmt(r.min, spec.digits) +
      " to " + fmt(r.max, spec.digits) + (finite(r.normal) ? "; normal " + fmt(r.normal, spec.digits) : ""));
    var fill = el("span", "nkc-range-fill");
    fill.style.width = pos(spec.value) + "%";
    track.append(fill);
    if (finite(r.normal)) {
      var n = el("span", "nkc-range-normal");
      n.style.left = pos(r.normal) + "%";
      n.title = "Normal " + fmt(r.normal, spec.digits);
      track.append(n);
    }
    var labels = el("div", "nkc-range-labels");
    labels.append(el("span", null, r.minLabel || fmt(r.min, spec.digits)),
      el("span", null, finite(r.normal) ? "▼ normal " + fmt(r.normal, spec.digits) : ""),
      el("span", null, r.maxLabel || fmt(r.max, spec.digits)));
    box.append(track, labels);
    return box;
  }

  function body(spec) {
    var wrap = document.createDocumentFragment();
    if (spec.type === "feed") {
      var ul = el("ul", "nkc-feed");
      (spec.items || []).forEach(function (it) {
        var li = el("li");
        var head = it.url ? el("a", null, it.title) : el("b", null, it.title);
        if (it.url) head.href = it.url;
        li.append(el("span", "nkc-when", it.when || ""), head);
        if (it.detail) li.append(el("p", null, it.detail));
        ul.append(li);
      });
      if (!ul.children.length) ul.append(el("li", "nkc-empty", spec.empty || "Nothing new."));
      wrap.append(ul);
      return wrap;
    }
    if (spec.type === "table") {
      var scroller = el("div", "nkc-table");
      var t = el("table"), tr = el("tr");
      (spec.columns || []).forEach(function (c) { tr.append(el("th", null, c)); });
      var thead = el("thead"); thead.append(tr); t.append(thead);
      var tb = el("tbody");
      (spec.rows || []).forEach(function (row) {
        var r = el("tr");
        row.forEach(function (c) { r.append(el("td", null, c)); });
        tb.append(r);
      });
      t.append(tb); scroller.append(t); wrap.append(scroller);
      return wrap;
    }
    var v = el("p", "nk-value");
    v.append(document.createTextNode(fmt(spec.value, spec.digits)));
    if (spec.unit) { v.append(" "); v.append(el("small", null, spec.unit)); }
    wrap.append(v);
    if (spec.change && (finite(spec.change.value) || spec.change.text)) {
      var c = el("p", "nkc-change", spec.change.text || ((spec.change.value > 0 ? "+" : "") + fmt(spec.change.value, spec.change.digits) + (spec.change.unit || "")));
      if (finite(spec.change.value)) c.dataset.dir = spec.change.value > 0 ? "up" : spec.change.value < 0 ? "down" : "flat";
      wrap.append(c);
    }
    if (spec.type === "range") wrap.append(rangeBar(spec));
    if (spec.type === "spark" || (spec.history && spec.type !== "range")) wrap.append(spark(spec.history, spec.unit, spec.digits));
    if (spec.meaning) wrap.append(el("p", "nk-meaning", spec.meaning));
    return wrap;
  }

  function card(spec, opts) {
    opts = opts || {};
    var a = el("article", "nk-card nkc-card");
    a.dataset.type = spec.type || "stat";
    var head = el("div", "nkc-head");
    head.append(el("p", "nk-label", spec.label || ""));
    if (spec.state && STATE[spec.state]) {
      var st = el("span", "nkc-state", STATE[spec.state][0] + " " + STATE[spec.state][1]);
      st.dataset.state = spec.state;
      head.append(st);
    }
    a.append(head, body(spec));
    var foot = el("div", "nkc-foot");
    foot.append(spec.observedAt ? freshChip(spec) : el("span", "nk-fresh", "No observation time"));
    var src = (spec.data || {});
    var srcText = src.source || (opts.sources && opts.sources[src.sourceId] || {}).source || "";
    if (srcText) foot.append(el("span", "nkc-src", srcText));
    var btn = el("button", "nkc-data", "Data");
    btn.type = "button";
    btn.setAttribute("aria-haspopup", "dialog");
    btn.setAttribute("aria-label", "Data behind " + (spec.label || "this card"));
    btn.addEventListener("click", function () { openData(spec, opts); });
    foot.append(btn);
    a.append(foot);
    return a;
  }

  function section(title) {
    var s = el("section", "nkc-sec");
    s.append(el("h3", null, title));
    return s;
  }
  function row(dl, k, v) {
    if (v == null || v === "") return;
    dl.append(el("dt", null, k));
    var dd = el("dd");
    if (v instanceof Node) dd.append(v); else dd.textContent = v;
    dl.append(dd);
  }
  function link(text, url) {
    if (!url || !/^https:\/\//.test(url)) return text || null;
    var a = el("a", null, (text || url) + " ↗");
    a.href = url; a.rel = "noopener"; a.target = "_blank";
    return a;
  }

  var dialog = null;
  function openData(spec, opts) {
    var src = spec.data || {}, reg = (opts.sources || {})[src.sourceId] || null;
    if (!dialog) {
      dialog = el("dialog", "nkc-drawer");
      dialog.setAttribute("aria-labelledby", "nkc-drawer-title");
      dialog.addEventListener("click", function (ev) { if (ev.target === dialog) dialog.close(); });
      document.body.append(dialog);
    }
    dialog.replaceChildren();
    var top = el("div", "nkc-drawer-top");
    var h = el("h2", null, spec.label || "Data");
    h.id = "nkc-drawer-title";
    var close = el("button", "nkc-close", "Close");
    close.type = "button";
    close.addEventListener("click", function () { dialog.close(); });
    top.append(el("p", "nk-label", "Data card"), h, close);
    dialog.append(top);

    var what = section("What this is"), dl = el("dl");
    if (spec.type !== "feed" && spec.type !== "table") row(dl, "Value", fmt(spec.value, spec.digits) + (spec.unit ? " " + spec.unit : ""));
    row(dl, "Observed", utc(spec.observedAt) || "Not supplied");
    row(dl, "Collected by Nordl", utc(spec.collectedAt) || "Not supplied");
    row(dl, "Freshness", spec.observedAt ? FRESH_WORD[freshness(spec, Date.now())] : null);
    if (src.object) row(dl, "About", link(src.object.name + " (" + src.object.type + ")", src.object.url) || src.object.name);
    row(dl, "Note", src.note);
    what.append(dl); dialog.append(what);

    var s2 = section("Source and terms"), dl2 = el("dl");
    row(dl2, "Source", link(src.source || (reg && reg.source), src.sourceUrl) || (reg && reg.source) || "Not supplied");
    row(dl2, "Terms", link(src.terms || "Terms of use", src.termsUrl || (reg && reg.termsUrl)) || "Not supplied");
    if (reg) { row(dl2, "Update rate", reg.frequency); row(dl2, "Register entry", reg.id + " · " + reg.name); }
    s2.append(dl2); dialog.append(s2);

    var s3 = section("Permissions (Nordl rights register)");
    if (reg && reg.permissions) {
      var ul = el("ul", "nkc-perms");
      PERMISSIONS.forEach(function (p) {
        var v = reg.permissions[p[0]] || { status: "unknown" }, s = STATUS[v.status] || STATUS.unknown;
        var li = el("li");
        li.dataset.status = STATUS[v.status] ? v.status : "unknown";
        li.append(el("span", "nkc-perm-icon", s[0]), el("b", null, p[1]), el("span", null, s[1] + (v.conditions ? ": " + v.conditions : "")));
        ul.append(li);
      });
      s3.append(ul, el("p", "nkc-fine", "Class: " + (reg.commercialClass || "unclassified").replace(/_/g, " ") + ". Unknown permissions are treated as restricted until verified."));
    } else {
      s3.append(el("p", "nkc-fine", "No register entry linked to this card; all permissions are treated as restricted."));
    }
    dialog.append(s3);

    var s4 = section("Archive and lineage"), dl4 = el("dl");
    row(dl4, "Archive", src.archive || (reg && reg.archive) || "Not stated");
    s4.append(dl4);
    if (src.lineage && src.lineage.length) {
      var ol = el("ol", "nkc-lineage");
      src.lineage.forEach(function (step) { ol.append(el("li", null, step)); });
      s4.append(ol);
    }
    dialog.append(s4);

    if (spec.history && spec.history.length) {
      var s5 = section("Values shown (" + spec.history.length + ")");
      var det = el("details"), sum = el("summary", null, "Show the values as a table");
      var tbl = el("table", "nkc-values"), tb = el("tbody");
      spec.history.slice().reverse().forEach(function (p) {
        var r = el("tr"); r.append(el("td", null, String(p.t).slice(0, 16).replace("T", " ")), el("td", null, fmt(p.v, spec.digits) + " " + (spec.unit || ""))); tb.append(r);
      });
      tbl.append(tb); det.append(sum, tbl); s5.append(det); dialog.append(s5);
    }
    dialog.showModal();
    close.focus();
  }

  function mount(container, specs, opts) {
    var frag = document.createDocumentFragment();
    (specs || []).forEach(function (s) { frag.append(card(s, opts)); });
    container.replaceChildren(frag);
    return container;
  }

  // For sites that keep their own card design: a Data button that loads the register projection on first click.
  var sourceCache = {};
  function dataButton(spec, opts) {
    opts = opts || {};
    var b = el("button", "nkc-data" + (opts.className ? " " + opts.className : ""), "Data");
    b.type = "button";
    b.setAttribute("aria-haspopup", "dialog");
    b.setAttribute("aria-label", "Data behind " + (spec.label || "this value"));
    b.addEventListener("click", function () {
      var url = opts.sourcesUrl;
      var p = !url ? Promise.resolve(opts.sources || {}) :
        (sourceCache[url] || (sourceCache[url] = loadSources(url).catch(function () { delete sourceCache[url]; return {}; })));
      p.then(function (src) { openData(spec, { sources: src }); });
    });
    return b;
  }

  function loadSources(url) {
    return fetch(url, { cache: "no-cache" }).then(function (r) {
      if (!r.ok) throw new Error("sources " + r.status);
      return r.json();
    }).then(function (d) {
      var map = {};
      (d.sources || []).forEach(function (s) { map[s.id] = s; });
      return map;
    });
  }

  window.NordlCards = { mount: mount, card: card, openData: openData, loadSources: loadSources,
    freshChip: freshChip, dataButton: dataButton, version: "2.1" };
})();
