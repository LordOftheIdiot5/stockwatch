/* Stockwatch menu v2: one grouped menu for every page, classic and new.
   - New pages: fills <nav data-sw2-menu> (styled by nordl-kit).
   - Classic pages with the old sidebar (.sw-side): replaces its logo and links.
   - Classic pages with a top header: adds the same sidebar on wide screens.
   - Every classic page: the phone menu drawer gets the same groups.
   Load it as a plain script after the page's own scripts. */
(function () {
  "use strict";
  var MENU = [
    ["Overview", [["Today", "overview-preview.html"], ["Classic overview", "index.html"], ["Intelligence graph", "intelligence.html"]]],
    ["Markets", [["Sector heatmap", "overview-preview.html#heatmap"], ["Stocks & sectors", "stocks.html"], ["Price history", "price-history.html"], ["A/B share spreads", "spreads.html"], ["Short positions", "shorts.html"], ["Research terminal", "terminal.html"]]],
    ["Companies", [["All companies", "company-preview.html"], ["Instrument directory", "directory.html"], ["Search", "search.html"], ["Compare", "compare.html"], ["Unlisted companies", "unlisted.html"], ["Investment themes", "investment-themes.html"], ["Opportunity radar", "investment-themes.html#theme-opportunity-radar"]]],
    ["News & filings", [["News today", "overview-preview.html#news", "badge"], ["All news", "news-preview.html"], ["Classic news & filings", "news.html"], ["Earnings calendar", "calendar.html"]]],
    ["Real economy", [["Macro", "overview-preview.html#economy"], ["Commodities", "commodities.html"], ["Shipping & freight", "shipping.html"], ["Materials", "materials.html"], ["Housing", "real-estate.html"]]],
    ["Data", [["Coverage & datasets", "overview-preview.html#data"], ["Data products", "data-products.html"], ["Research methodology", "research.html"], ["Data health", "health.html"], ["About Stockwatch", "welcome.html"]]],
  ];
  var LOGO = "brand/nordl-stockwatch-dark.svg";
  var page = (location.pathname.split("/").pop() || "index.html").toLowerCase();
  var esc = function (s) { return String(s).replace(/[&<>"']/g, function (c) { return { "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]; }); };
  // The current page: the first plain link to this file (anchors on the same page are sections, not pages).
  var current = null;
  MENU.forEach(function (g) { g[1].forEach(function (l) { if (!current && l[1].toLowerCase() === page) current = l[1]; }); });
  if (!current && page === "company.html") current = "company-preview.html";

  function groupsHtml(linkClass, titleTag, titleClass, groupClass) {
    return MENU.map(function (g) {
      return '<div class="' + groupClass + '"><' + titleTag + ' class="' + titleClass + '">' + esc(g[0]) + "</" + titleTag + ">"
        + g[1].map(function (l) {
          var here = l[1] === current;
          return '<a class="' + linkClass + (here ? " active" : "") + '" href="' + esc(l[1]) + '"' + (here ? ' aria-current="page"' : "") + "><span>" + esc(l[0]) + "</span>"
            + (l[2] === "badge" ? '<span class="sw2-badge" data-news-badge></span>' : "") + "</a>";
        }).join("") + "</div>";
    }).join("");
  }
  var sideHtml = function () {
    return '<a class="sw2m-logo" href="overview-preview.html" aria-label="Nordl Stockwatch overview"><img src="' + LOGO + '" alt="Nordl Stockwatch" width="200" height="67"></a>'
      + '<nav class="sw2m-nav" aria-label="Main navigation">' + groupsHtml("sw2m-link", "p", "sw2m-title", "sw2m-group") + "</nav>"
      + '<a class="sw2m-home" href="https://nordl.dev/">Part of Nordl Intelligence ↗</a>';
  };

  function apply() {
    // New pages.
    document.querySelectorAll("nav[data-sw2-menu]").forEach(function (nav) {
      nav.innerHTML = groupsHtml("", "p", "nk-side-title", "nk-side-group");
      nav.querySelectorAll("a").forEach(function (a) { a.removeAttribute("class"); });
    });
    if (document.querySelector("nav[data-sw2-menu]")) return;
    document.documentElement.classList.add("sw2m-on");
    // Classic pages with the old sidebar.
    var side = document.querySelector(".sw-layout > .sw-side");
    if (side && !side.dataset.sw2m) {
      // Swap only the logo and links: page scripts still write into the sidebar's status footer.
      side.dataset.sw2m = "1"; side.classList.add("sw2m");
      // Old logo and links stay in the page, hidden: older scripts still look them up.
      side.querySelectorAll(":scope > .sw-logo, :scope > .sw-nav").forEach(function (n) { n.hidden = true; n.setAttribute("aria-hidden", "true"); });
      side.querySelectorAll(":scope > .sw2m-logo, :scope > .sw2m-nav").forEach(function (n) { n.remove(); });
      var holder = document.createElement("div");
      holder.innerHTML = sideHtml();
      holder.querySelector(".sw2m-home").remove();
      side.insertBefore(holder.querySelector(".sw2m-nav"), side.firstChild);
      side.insertBefore(holder.querySelector(".sw2m-logo"), side.firstChild);
    }
    // Classic pages with a top header only.
    if (!side && !document.querySelector("aside.sw2m-fixed")) {
      var aside = document.createElement("aside");
      aside.className = "sw2m sw2m-fixed";
      aside.setAttribute("aria-label", "Stockwatch");
      aside.innerHTML = sideHtml();
      document.body.insertBefore(aside, document.body.firstChild);
      document.body.classList.add("sw2m-has-side");
    }
    // Phone menu drawer and its four shortcut buttons.
    document.querySelectorAll(".sw-mobile-drawer, .sw-brand-drawer").forEach(function (d) {
      d.innerHTML = MENU.map(function (g) {
        return "<section><p>" + esc(g[0].toUpperCase()) + "</p><div>" + g[1].map(function (l) {
          var here = l[1] === current;
          return '<a class="sw-mobile-drawer-link' + (here ? " active" : "") + '" href="' + esc(l[1]) + '"' + (here ? ' aria-current="page"' : "") + "><span>" + esc(l[0]) + "</span></a>";
        }).join("") + "</div></section>";
      }).join("");
    });
    var swap = { "index.html": "overview-preview.html", "news.html": "news-preview.html" };
    document.querySelectorAll(".sw-mobile-primary > a.sw-mobile-link").forEach(function (a) {
      var h = a.getAttribute("href");
      if (swap[h]) a.setAttribute("href", swap[h]);
    });
  }
  window.SW2_MENU = MENU;
  if (document.readyState === "loading") document.addEventListener("DOMContentLoaded", apply); else apply();
  // Older page scripts add links to the sidebar after load; rebuild once they are done.
  window.addEventListener("load", function () {
    var side = document.querySelector(".sw-layout > .sw-side");
    if (side && side.querySelector(".sw-nav")) { side.dataset.sw2m = ""; }
    apply();
  });
})();
