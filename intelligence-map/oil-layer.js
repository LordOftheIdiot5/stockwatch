/* Stockwatch Intelligence map: oil routes layer (full workspace only, not the Today globe).
   Reads Nordl Energy's public oil summary (https://energy.nordl.dev/data/oil-summary-v1.json):
   tanker transits through the main chokepoints and exports from the Gulf and bypass terminals, from IMF
   PortWatch (estimates from AIS ship positions, about a week behind), plus EIA Brent.
   Positions are PortWatch's own published coordinates; an entry without one is listed but not drawn.
   No company is linked to a route: the only connection to companies is the sector filter the map
   already has. Nothing here is a forecast. If the file cannot be read, the layer stays off and says so. */
(function () {
  "use strict";
  if (typeof HOME === "undefined" || HOME || typeof project !== "function" || typeof svgEl !== "function") return;
  var URL_SUMMARY = "https://energy.nordl.dev/data/oil-summary-v1.json";
  var PAGE = "https://energy.nordl.dev/oil.html";
  var map = document.getElementById("map");
  var anchor = document.getElementById("mineralLayer");
  if (!map || !anchor) return;
  var css = document.createElement("style");
  css.textContent = "#oilLayer .oil-point{fill:#e29345;stroke:#0b1524;stroke-width:.6}#oilLayer .oil-halo{fill:#e2934526;stroke:#e2934599;stroke-width:.4}" +
    "#oilLayer .sharp .oil-halo{stroke:#ff8f7a;stroke-dasharray:2 1.4}#oilLayer .oil-port{fill:#f6d38a;stroke:#0b1524;stroke-width:.5}" +
    "#oilLayer .oil-label{fill:#eef5ff;paint-order:stroke;stroke:#070f1c;stroke-width:.25em;font-weight:650}#oilLayer{pointer-events:visiblePainted}" +
    ".oilpanel .oilbody{padding:0 16px 14px}.oilprice{margin:4px 0 10px}.oilcontrols{display:flex;gap:8px;flex-wrap:wrap;margin-bottom:10px}" +
    ".oiltable{width:100%;border-collapse:collapse;font-size:12px;margin:6px 0 12px}.oiltable caption{text-align:left;color:var(--muted);font-size:11px;padding-bottom:4px}" +
    ".oiltable th,.oiltable td{padding:5px 6px;border-bottom:1px solid var(--line);text-align:right}.oiltable th:first-child,.oiltable td:first-child{text-align:left}" +
    ".oil-sharp{color:#ff9d8a;font-weight:700}.oilnote{font-size:11px;line-height:1.45}";
  document.head.appendChild(css);
  var layer = svgEl("g", { id: "oilLayer", "aria-label": "Oil chokepoints and terminals" });
  anchor.parentNode.insertBefore(layer, anchor.nextSibling);
  var on = !/[?&]oil=0\b/.test(location.search), doc = null;

  function num(v, d) { return typeof v === "number" && isFinite(v) ? v.toLocaleString("en-GB", { maximumFractionDigits: d, minimumFractionDigits: d }) : "—"; }
  function change(now, then) {
    if (typeof now !== "number" || typeof then !== "number" || !isFinite(now) || !isFinite(then) || then === 0) return null;
    return (now - then) / then * 100;
  }
  function pct(c) { return c === null ? "—" : (c >= 0 ? "+" : "−") + Math.abs(c).toFixed(0) + "%"; }
  function day(s) { var t = new Date(String(s) + "T00:00:00Z"); return isNaN(t) ? "—" : t.getUTCDate() + " " + t.toLocaleString("en-GB", { month: "short", timeZone: "UTC" }) + " " + t.getUTCFullYear(); }
  function pos(e) {
    var p = e && e.position;
    return Array.isArray(p) && p.length === 2 && typeof p[0] === "number" && typeof p[1] === "number" && Math.abs(p[0]) <= 90 && Math.abs(p[1]) <= 180 ? p : null;
  }
  function esc(s) { return String(s).replace(/[&<>"']/g, function (c) { return { "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]; }); }
  function valid(d) {
    return d && d.schemaVersion === 1 && Array.isArray(d.chokepoints) && d.chokepoints.every(function (c) { return c && typeof c.name === "string"; }) &&
      (d.ports === undefined || Array.isArray(d.ports));
  }

  function draw() {
    layer.replaceChildren();
    if (!on || !doc) return;
    var scale = Math.max(0.27, state.view[2] / 1000), labels = state.view[2] < 420, px = state.view[2] / Math.max(1, map.clientWidth || 1000);
    doc.chokepoints.forEach(function (c) {
      var p = pos(c); if (!p) return;
      var xy = project(p[1], p[0]), r = 6 * scale, ch = change(c.tankersPerDay7d, c.yearEarlier7d);
      var g = svgEl("g", { class: "oilnode choke" + (ch !== null && ch <= -50 ? " sharp" : ""), transform: "translate(" + xy[0] + " " + xy[1] + ")" });
      g.append(svgEl("circle", { r: r * 1.9, class: "oil-halo" }), svgEl("circle", { r: r, class: "oil-point" }));
      var t = svgEl("title", {}); t.textContent = c.name + ": " + num(c.tankersPerDay7d, 1) + " tankers a day (7-day average to " + day(c.date) + "), " + num(c.yearEarlier7d, 1) + " a year earlier. IMF PortWatch, AIS-based estimate.";
      g.append(t);
      if (labels) { var l = svgEl("text", { x: r * 1.6, y: 4 * px, class: "oil-label", "font-size": 12 * px }); l.textContent = c.name.replace(/ Strait$/, "").replace(/^Strait of /, "") + " " + num(c.tankersPerDay7d, 1); g.append(l); }
      layer.append(g);
    });
    (doc.ports || []).forEach(function (q) {
      var p = pos(q); if (!p) return;
      var xy = project(p[1], p[0]), r = 3.6 * scale;
      var g = svgEl("g", { class: "oilnode port", transform: "translate(" + xy[0] + " " + xy[1] + ")" });
      g.append(svgEl("rect", { x: -r, y: -r, width: 2 * r, height: 2 * r, rx: r * 0.3, class: "oil-port" }));
      var t = svgEl("title", {}); t.textContent = q.name + " (" + q.group + "): about " + num(q.exportsTonnesPerDay7d, 0) + " t of tanker exports a day (7-day average to " + day(q.date) + "), " + num(q.yearEarlier7d, 0) + " a year earlier. IMF PortWatch, AIS-based estimate.";
      g.append(t);
      layer.append(g);
    });
  }

  function panel() {
    var host = document.getElementById("materialPanel");
    if (!host) return null;
    var sec = document.createElement("section");
    sec.className = "panel oilpanel"; sec.id = "oilPanel";
    host.parentNode.insertBefore(sec, host);
    return sec;
  }
  var box = panel();

  function render(err) {
    if (!box) return;
    if (err || !doc) {
      box.innerHTML = '<div class="panelhead"><div><div class="label">Energy intelligence</div><h2>Oil routes</h2></div><a href="' + PAGE + '" rel="noopener" target="_blank">Oil flow page ↗</a></div>' +
        '<p class="muted oilnote">The oil routes file from Nordl Energy could not be read, so the layer is off.</p>';
      return;
    }
    var b = doc.prices && doc.prices.brent, w = doc.prices && doc.prices.wti;
    var price = b ? '<p class="oilprice"><b>Brent $' + num(b.usdPerBarrel, 2) + '</b> per barrel on ' + day(b.date) + (typeof b.yearEarlier === "number" ? ' (' + pct(change(b.usdPerBarrel, b.yearEarlier)) + ' on a year earlier)' : "") +
      (w ? ' · WTI $' + num(w.usdPerBarrel, 2) : "") + ' · EIA</p>' : "";
    var rows = doc.chokepoints.slice().sort(function (a, c) { return (c.yearEarlier7d || 0) - (a.yearEarlier7d || 0); }).map(function (c) {
      var ch = change(c.tankersPerDay7d, c.yearEarlier7d);
      return "<tr><td>" + esc(c.name) + (pos(c) ? "" : ' <span class="muted">(not on map)</span>') + "</td><td>" + num(c.tankersPerDay7d, 1) + "</td><td>" + num(c.yearEarlier7d, 1) + '</td><td class="' + (ch !== null && ch <= -50 ? "oil-sharp" : "") + '">' + pct(ch) + "</td></tr>";
    }).join("");
    var ports = (doc.ports || []).filter(function (q) { return q.group === "Bypass outlet" || q.group === "Inside the Gulf"; }).sort(function (a, c) { return (c.yearEarlier7d || 0) - (a.yearEarlier7d || 0); }).map(function (q) {
      return "<tr><td>" + esc(q.name) + ' <span class="muted">' + esc(q.group) + "</span></td><td>" + num(q.exportsTonnesPerDay7d, 0) + "</td><td>" + num(q.yearEarlier7d, 0) + "</td><td>" + pct(change(q.exportsTonnesPerDay7d, q.yearEarlier7d)) + "</td></tr>";
    }).join("");
    var fam = typeof FAMILIES !== "undefined" && Array.isArray(FAMILIES) ? FAMILIES.filter(function (f) { return f && f[0] === "Energy producers"; })[0] : null;
    var famName = fam ? fam[0] : null;
    box.innerHTML = '<div class="panelhead"><div><div class="label">Energy intelligence</div><h2>Oil routes</h2></div><a href="' + PAGE + '" rel="noopener" target="_blank">Oil flow page ↗</a></div>' +
      '<div class="oilbody">' + price +
      '<div class="oilcontrols"><button class="smallbtn" id="oilToggle" aria-pressed="' + on + '"></button>' +
      (famName ? '<button class="smallbtn" id="oilFamily">Show ' + esc(famName.toLowerCase()) + "</button>" : "") + "</div>" +
      '<table class="oiltable"><caption>Tankers a day through chokepoints, 7-day average</caption><thead><tr><th>Chokepoint</th><th>Now</th><th>A year earlier</th><th>Change</th></tr></thead><tbody>' + rows + "</tbody></table>" +
      (ports ? '<table class="oiltable"><caption>Gulf and bypass terminals: tanker exports, tonnes a day, 7-day average</caption><thead><tr><th>Terminal</th><th>Now</th><th>A year earlier</th><th>Change</th></tr></thead><tbody>' + ports + "</tbody></table>" : "") +
      '<p class="muted oilnote">IMF PortWatch estimates from AIS ship positions, about a week behind; ships with transponders off are not counted. Positions are PortWatch\'s. ' +
      "The layer is drawn on the flat atlas (the 3D globe keeps its own markers). Shown for context: this does not link any company to a route, and nothing here is a forecast. Data from Nordl Energy, generated " + esc(String(doc.generated || "").slice(0, 10)) + ".</p></div>";
    var tg = document.getElementById("oilToggle"), proj = document.getElementById("projectionMode");
    function globe() { return !!proj && proj.value === "globe"; }
    function label() {
      tg.setAttribute("aria-pressed", on && !globe());
      tg.textContent = globe() ? "Show oil routes on the flat atlas" : (on ? "Hide" : "Show") + " oil routes on map";
    }
    tg.addEventListener("click", function () {
      if (globe()) { on = true; proj.value = "flat"; proj.dispatchEvent(new Event("change", { bubbles: true })); map.scrollIntoView({ behavior: "smooth", block: "center" }); }
      else on = !on;
      label(); draw();
    });
    if (proj) proj.addEventListener("change", label);
    label();
    var fb = document.getElementById("oilFamily");
    if (fb && typeof setFamily === "function") fb.addEventListener("click", function () { setFamily(famName); map.scrollIntoView({ behavior: "smooth", block: "center" }); });
  }

  // Redraw with the map (pan, zoom and filters all end in drawMap).
  var base = drawMap;
  drawMap = function () { base.apply(this, arguments); draw(); };

  fetch(URL_SUMMARY, { cache: "no-cache" }).then(function (r) { if (!r.ok) throw new Error(r.status); return r.json(); }).then(function (d) {
    if (!valid(d)) throw new Error("schema");
    doc = d; render(); draw();
  }).catch(function () { doc = null; render(true); draw(); });
})();
