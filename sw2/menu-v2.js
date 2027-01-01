/* Stockwatch menu v2: one grouped menu for every page, classic and new.
   - New pages: fills <nav data-sw2-menu> (styled by nordl-kit).
   - Classic pages: rewrites the sidebar links and the phone/"All research tools" drawers in the
     classic markup (.sw-nav-group / .sw-links / .sw-link, .sw-mobile-drawer section>div), so the
     classic scripts (shell-v47.js, workspace-navigation-v112.js) and their browser checks keep working.
   Classic pages load this synchronously, just before shell-v47.js, so those scripts see these links.
   Grouping rules the classic scripts rely on (otherwise they add duplicate links):
     Commodities + Materials + Housing, Intelligence graph + Investment themes + Opportunity radar,
     Stocks + Unlisted share a group; the last group holds Search and Data products; in the drawers the
     third (last) section holds both. This file sets <html data-sw-menu>, which tells v4.js not to add
     its own Research terminal / About / Directory / Methodology / Intelligence links. */
(function () {
  "use strict";
  var MENU = [
    ["Overview", [["Today", "index.html"], ["Intelligence map", "intelligence-map/"], ["Market workspace", "workspace-v2.html"], ["Research terminal", "terminal-v2.html"]]],
    ["Markets", [["Sector heatmap", "index.html#heatmap"], ["Stocks & sectors", "stocks-v2.html"], ["Unlisted companies", "unlisted.html"], ["A/B share spreads", "spreads.html"], ["Short positions", "shorts.html"]]],
    ["Companies", [["All companies", "company-preview.html"], ["Instrument directory", "directory.html"], ["Compare companies", "terminal-v2.html?tab=co"], ["Intelligence graph", "intelligence.html"], ["Investment themes", "investment-themes.html"], ["Opportunity radar", "investment-themes.html#theme-opportunity-radar"]]],
    ["News & filings", [["Latest news", "index.html#news", "badge"], ["All news", "news-preview.html"], ["News & filings desk", "news.html"], ["Earnings calendar", "calendar.html"], ["Intelligence briefings", "briefings-v2.html"]]],
    ["Real economy", [["Macro", "index.html#economy"], ["Commodities", "commodities-v2.html"], ["Materials", "materials-v2.html"], ["Housing", "housing-v2.html"], ["Shipping & freight", "shipping-v2.html"], ["Aviation & air freight", "aviation-v2.html"], ["Road & Railroads", "road-rail-v2.html"], ["Medicine", "medicine-v2.html"]]],
    ["Data", [["Coverage & datasets", "index.html#data"], ["Search", "search.html"], ["Data products", "data-products.html"], ["Research methodology", "research.html"], ["Data health", "health.html"], ["About Stockwatch", "welcome.html"]]],
  ];
  // The phone drawer keeps three sections, as the classic scripts expect.
  var DRAWER = [["Markets & companies", [0, 1, 2]], ["News & real economy", [3, 4]], ["Data & tools", [5]]];
  // Shown on hover (title), so a name never has to explain everything.
  var DESC = {
    "commodities-v2.html": "Dated commodity references and source-linked company research",
    "materials-v2.html": "Mineral geography, facilities, production and reserves",
    "housing-v2.html": "European housing prices, financing, affordability and construction",
    "shipping-v2.html": "Maritime atlas, cargo, freight and charter scenarios",
    "aviation-v2.html": "Airline economics, air cargo, aircraft manufacturing, materials and fuel",
    "road-rail-v2.html": "Transport and construction research, existing sector listings and infrastructure evidence coverage",
    "medicine-v2.html": "Healthcare, pharmaceuticals, medical technology and evidence coverage",
    "index.html": "Today's market: map of every tracked company, the day's headline, news and the sector heatmap",
    "workspace-v2.html": "Your watchlist, the day in numbers, biggest movers, sectors, Taiwan indices, economic charts and new filings",
    "stocks-v2.html": "Screener over every tracked listing: filter by exchange, sector and price source, sort by move, surprise or volume",
    "terminal-v2.html": "Put up to four companies or official economic series on one chart and compare them side by side",
    "terminal-v2.html?tab=co": "Compare up to four companies: 30-day price lines, daily swing, volume, news and annual revenue",
    "news-desk-v2.html": "Monitored-company news, issuer disclosures and local, monthly and D1 archives",
    "calendar-v2.html": "Source-backed future event dates and separately published filings",
    "briefings-v2.html": "Daily and weekly Nordl Intelligence briefings to read or download as PDF",
    "data-products-v2.html": "Research inventory, source rights and metadata-only schemas",
    "research-v2.html": "Historical coverage, instrument identities and evidence rules",
    "health-v2.html": "Operational coverage, freshness, source and archive diagnostics",
    "about-v2.html": "Platform guide and connected Nordl research tools",
    "news-preview.html": "Every headline and filing for all tracked companies, searchable by company, exchange, sector and type",
    "company-preview.html": "All tracked companies: identity, price where we may show it, news, annual figures"
  };
  var LOGO = "brand/nordl-stockwatch-dark.svg";
  var page = (location.pathname.split("/").pop() || "index.html").toLowerCase();
  document.documentElement.setAttribute("data-sw-menu", "v2");
  var esc = function (s) { return String(s).replace(/[&<>"']/g, function (c) { return { "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]; }); };
  var current = null;
  MENU.forEach(function (g) { g[1].forEach(function (l) { if (!current && l[1].toLowerCase() === page) current = l[1]; }); });
  var classicRealEconomy = {"commodities.html":"commodities-v2.html","materials.html":"materials-v2.html","real-estate.html":"housing-v2.html","shipping.html":"shipping-v2.html"};
  if (!current && classicRealEconomy[page]) current = classicRealEconomy[page];
  if (!current && page === "company.html") current = "company-preview.html";
  if (!current && page === "workspace.html") current = "workspace-v2.html";
  if (!current && page === "stocks.html") current = "stocks-v2.html";
  if (!current && (page === "terminal.html" || page === "compare.html")) current = "terminal-v2.html";
  var link = function (l, cls, classic) {
    var here = l[1] === current;
    return '<a class="' + cls + (here ? " active" : "") + '" href="' + esc(l[1]) + '"' + (here ? ' aria-current="page"' : "") + (DESC[l[1]] ? ' title="' + esc(DESC[l[1]]) + '"' : "") + ">"
      + (classic ? '<span class="sw-link-icon" aria-hidden="true">·</span>' : "") + "<span>" + esc(l[0]) + "</span>"
      + (l[2] === "badge" ? '<span class="sw2-badge" data-news-badge></span>' : "") + (classic ? '<span class="sw-link-arr" aria-hidden="true">›</span>' : "") + "</a>";
  };

  // Batch 3 and 4 canonical routes. Classic scripts initialize against retained legacy
  // menu identifiers before the navigation-only migration, avoiding duplicates.
  var successors={"unlisted.html":"unlisted-v2.html","directory.html":"directory-v2.html","search.html":"search-v2.html","intelligence.html":"intelligence-v2.html","investment-themes.html":"themes-v2.html#theme-sectors","investment-themes.html#theme-opportunity-radar":"themes-v2.html#theme-opportunity-radar","spreads.html":"spreads-v2.html","shorts.html":"shorts-v2.html","news.html":"news-desk-v2.html","calendar.html":"calendar-v2.html","data-products.html":"data-products-v2.html","research.html":"research-v2.html","health.html":"health-v2.html","welcome.html":"about-v2.html"};
  function canonicalizeMenu(){MENU.forEach(function(g){g[1].forEach(function(l){if(successors[l[1]])l[1]=successors[l[1]];});});}
  function classicCutover(){
    var selector=".sw-nav a[href],.sw-mobile-drawer a[href],.sw-brand-drawer a[href],header nav[aria-label='Main navigation'] > a[href]";
    document.querySelectorAll(selector).forEach(function(a){var dest=successors[a.getAttribute("href")];if(dest)a.setAttribute("href",dest);});
    canonicalizeMenu();
  }
  // Keep the archive crawlable and usable without scripts. Reuse the same
  // destinations in the visible footer as in All tools and the phone drawer.
  function researchFooter() {
    const links = document.getElementById("research-links");
    const archive = document.getElementById("classic-pages");
    if (!links || !archive) return;
    const routes = new Map(MENU.flatMap(group => group[1]).map(([label,href]) => [href,label]));
    const aliases = {
      "stocks.html":"stocks-v2.html",
      "compare.html":"terminal-v2.html?tab=co",
      "terminal.html":"terminal-v2.html"
    };
    const groups = archive.cloneNode(true);
    groups.querySelectorAll("a").forEach(a => {
      const old = a.getAttribute("href");
      const href = successors[old] || classicRealEconomy[old] || aliases[old] || old;
      // Price history has no equivalent in the modern tools.
      if (routes.has(href)) {
        a.setAttribute("href",href);
        a.textContent = routes.get(href);
      }
    });
    links.replaceChildren(...groups.children);
  }
  function globalSearch(){
    var top=document.querySelector(".sw2-top");if(!top||top.querySelector(".sw2-global-search"))return;
    var form=document.createElement("form");form.className="sw2-global-search";form.action="search-v2.html";form.method="get";form.setAttribute("role","search");form.setAttribute("aria-label","Global research search");
    var input=document.createElement("input");input.type="search";input.name="q";input.maxLength=180;input.required=true;input.placeholder="Search companies, news, data…";input.setAttribute("aria-label","Search all research indexes");
    var submit=document.createElement("button");submit.type="submit";submit.textContent="Search";form.append(input,submit);top.append(form);
  }
  // The research pages share the overview shell. Keep their live timestamp
  // nodes and their own drawer controller, including on slow data loads.
  function researchHeader() {
    if (!page.endsWith("-v2.html") && page !== "news-preview.html") return;
    const top = document.querySelector(".sw2-top");
    const drawer = document.getElementById("sw2-drawer");
    const toggle = top?.querySelector(".sw2-menu");
    if (!toggle || !drawer || top.querySelector(".market-mode")) return;
    document.body.classList.add("market-home", "research-page");
    const frame = document.createElement("div");
    frame.className = "desk-nav";
    top.before(frame);
    frame.append(top,drawer);
    toggle.textContent = "All tools";
    drawer.setAttribute("aria-label", "All research tools");
    const primary = document.createElement("nav");
    primary.className = "market-primary";
    primary.setAttribute("aria-label", "Market shortcuts");
    const shortcuts = [
      ["Overview", "index.html"], ["Markets", "stocks-v2.html"],
      ["Companies", "company-preview.html"], ["Intelligence map", "intelligence-map/"],
      ["News & filings", "news-desk-v2.html"]
    ];
    const section = MENU.find(group => group[1].some(item => item[1] === current))?.[0];
    for (const [label, href] of shortcuts) {
      const a = document.createElement("a");
      a.href = href;
      a.textContent = label;
      if (page === href) a.setAttribute("aria-current", "page");
      else if (section === label) a.setAttribute("aria-current", "location");
      primary.append(a);
    }
    const mode = document.createElement("button");
    mode.type = "button";
    mode.className = "market-mode";
    mode.hidden = true;
    const context = document.createElement("div");
    context.className = "research-context";
    context.append(...top.querySelectorAll(".sw2-preview, .nk-fresh"));
    const home = document.querySelector(".sw2-side-foot .sw2-home");
    if (home) context.append(home.cloneNode(true));
    const logo = top.querySelector(".sw2-top-logo");
    const search = top.querySelector(".sw2-global-search");
    top.append(...[logo, primary, search, toggle, mode, context].filter(Boolean));
  }
  // New pages.
  var fresh = document.querySelectorAll("nav[data-sw2-menu]");
  if(fresh.length){
    canonicalizeMenu();
    if(successors[page])current=successors[page];
    else if(page==="themes-v2.html")current=location.hash==="#theme-sectors"?"themes-v2.html#theme-sectors":"themes-v2.html#theme-opportunity-radar";
    else if(MENU.some(function(g){return g[1].some(function(l){return l[1]===page;});}))current=page;
    globalSearch();
    researchHeader();
    researchFooter();
    // Keep the 34 tools stable. Investors is a separate destination next
    // to Search, still reachable when the primary strip hides on phones.
    const search = document.querySelector(".sw2-top .sw2-global-search");
    if (search && document.body.classList.contains("market-home")) {
      const investor = document.createElement("a");
      investor.href = "investors.html";
      investor.textContent = "Investors";
      investor.className = "market-investors";
      investor.style.cssText = "display:inline-flex;align-items:center;min-height:44px;padding-inline:5px;font-size:14px;font-weight:600;white-space:nowrap;color:var(--nk-accent)";
      if (page === "investors.html") investor.setAttribute("aria-current","page");
      search.append(investor);
    }
    const mode = document.querySelector(".market-mode");
    if (mode) {
      function theme(light) {
        document.documentElement.dataset.theme = light ? "light" : "dark";
        mode.textContent = light ? "Dark" : "Light";
        mode.setAttribute("aria-label", "Switch to " + mode.textContent.toLowerCase() + " theme");
        mode.hidden = false;
      }
      let saved;
      try { saved = localStorage.getItem("nordl.theme"); } catch {}
      theme(saved === "light");
      mode.onclick = function () {
        theme(document.documentElement.dataset.theme !== "light");
        try { localStorage.setItem("nordl.theme", document.documentElement.dataset.theme); } catch {}
      };
      const box = document.querySelector(".sw2-global-search input");
      box.placeholder = "Company, ticker or news";
      box.setAttribute("aria-label", "Search by company, ticker or news");
    }
  }
  fresh.forEach(function (nav) {
    nav.innerHTML = MENU.map(function (g) {
      return '<div class="nk-side-group"><p class="nk-side-title">' + esc(g[0]) + "</p>" + g[1].map(function (l) { return link(l, "", false); }).join("") + "</div>";
    }).join("");
    nav.querySelectorAll("a").forEach(function (a) { if (!a.className.trim()) a.removeAttribute("class"); else a.className = a.className.replace(/^\s+/, ""); });
  });
  // The page modules copy the desktop links into the phone drawer.
  // Delegate events so both menus stay usable even after the copy.
  function menuTools() {
    var button=document.querySelector(".sw2-menu"), drawer=document.getElementById("sw2-drawer");
    var selector=".sw2-nav, .sw2-drawer";
    function filter(input) {
      var nav=input.closest(selector), query=input.value.trim().toLowerCase(), count=0;
      nav.querySelectorAll(".nk-side-group").forEach(function(group){
        var any=false, section=group.querySelector(".nk-side-title").textContent.toLowerCase();
        group.querySelectorAll("a").forEach(function(a){
          // Local sector review links use plain text instead of the standard span.
          var label=(a.querySelector("span") || a).textContent.toLowerCase();
          a.hidden=!(section+" "+label).includes(query);
          if(!a.hidden){count++;any=true;}
        });
        group.hidden=!any;
      });
      nav.querySelector(".menu-feedback").textContent=count?"":"No matching tools. Try another name.";
    }
    function reset(nav) {
      var input=nav.querySelector(".menu-filter input");
      if(input){input.value="";filter(input);}
    }
    function highlight() {
      if(page!=="index.html" && page!=="terminal-v2.html")return;
      var key=page;
      if(page==="index.html" && ["#news","#heatmap","#economy","#data"].includes(location.hash))key+=location.hash;
      if(page==="terminal-v2.html" && new URLSearchParams(location.search).get("tab")==="co")key+="?tab=co";
      document.querySelectorAll(".sw2-nav a,.sw2-drawer a").forEach(function(a){
        var active=a.getAttribute("href")===key;
        a.classList.toggle("active",active);
        if(active)a.setAttribute("aria-current","page");else a.removeAttribute("aria-current");
      });
    }
    fresh.forEach(function(nav){
      nav.insertAdjacentHTML("afterbegin",'<div class="menu-filter"><input type="search" placeholder="Find a menu item…" aria-label="Filter menu items"><span class="menu-feedback" role="status"></span></div>');
    });
    document.addEventListener("input",function(e){if(e.target.matches(".menu-filter input"))filter(e.target);});
    document.addEventListener("keydown",function(e){
      if(e.key!=="Escape")return;
      if(e.target.matches(".menu-filter input") && e.target.value){
        e.preventDefault();reset(e.target.closest(selector));return;
      }
      if(button && drawer && !drawer.hidden){
        drawer.hidden=true;button.setAttribute("aria-expanded","false");reset(drawer);button.focus();
      }
    });
    // Each page owns its toggle. Keep the shared overlay inside the visible
    // viewport even when the phone keyboard opens or the header wraps.
    if (button && drawer && drawer.closest(".desk-nav")) {
      const close = (focus) => {
        drawer.hidden = true;
        button.setAttribute("aria-expanded", "false");
        reset(drawer);
        if (focus) button.focus();
      };
      function fitTools() {
        if (drawer.hidden) return;
        const view = window.visualViewport;
        const top = view ? view.offsetTop : 0;
        const bottom = top + (view ? view.height : window.innerHeight);
        const anchor = drawer.closest(".desk-nav").getBoundingClientRect().bottom;
        // In landscape or with the on-screen keyboard, allow the panel to
        // cover the header while keeping its own Close control in view.
        const start = Math.max(top, Math.min(anchor, bottom - 220));
        drawer.style.marginTop = (start - anchor) + "px";
        drawer.style.setProperty("--tools-height", Math.max(0, Math.floor(bottom - start - 8)) + "px");
      }
      document.addEventListener("click", e => {
        if (button.contains(e.target) && !drawer.hidden) {
          const bar = drawer.querySelector(".menu-filter");
          if (bar && !bar.querySelector(".tools-close")) {
            const dismiss = document.createElement("button");
            dismiss.type = "button";
            dismiss.className = "tools-close";
            dismiss.textContent = "Close";
            dismiss.addEventListener("click", () => close(true));
            bar.appendChild(dismiss);
          }
          drawer.scrollTop = 0;
          fitTools();
        } else if (!button.contains(e.target) && !drawer.contains(e.target)) {
          if (!drawer.hidden) close(false);
          else if (drawer.querySelector(".menu-filter input")?.value) reset(drawer);
        }
      });
      document.addEventListener("focusin", e => {
        if (!drawer.hidden && !drawer.contains(e.target) && !button.contains(e.target)) close(false);
      });
      // A delayed timestamp or font change can wrap the header without a window resize.
      if (window.ResizeObserver) {
        new ResizeObserver(fitTools).observe(drawer.closest(".desk-nav"), {box:"border-box"});
      }
      window.addEventListener("resize", fitTools);
      window.visualViewport?.addEventListener("resize", fitTools);
    }
    // Page modules own opening and closing. Observe their completed toggle
    // without adding a second handler that would reverse it.
    if(button && drawer)document.addEventListener("click",function(e){
      if(!button.contains(e.target))return;
      if(drawer.hidden)reset(drawer);
      else if(e.detail===0)drawer.querySelector(".menu-filter input")?.focus({preventScroll:true});
    });
    if(drawer)drawer.addEventListener("click",function(e){
      if(!e.target.closest("a"))return;
      drawer.hidden=true;button?.setAttribute("aria-expanded","false");reset(drawer);
    });
    highlight();
    window.addEventListener("hashchange",highlight);
    window.addEventListener("popstate",highlight);
  }
  // Counts refer to unique companies, regardless of available prices.
  if (typeof fetch==="function") fetch("data/onboarding-registry.json",{cache:"no-cache"}).then(r=>r.ok?r.json():null).then(d=>{
    const c=d?.companyCoverage;
    if(!d?.signed||!c||c.generation!==d.generation||!Number.isSafeInteger(c.total)||c.listed+c.unlisted!==c.total)return;
    document.querySelectorAll('a[href="company-preview.html"]').forEach(a=>{
      if(a.textContent.trim()==="All companies")a.append(" · "+c.total.toLocaleString("en-GB"));
    });
    const archive=document.getElementById("br-status");
    if(archive){
      const a=document.createElement("a");a.href="company-preview.html";a.className="sw2-more";
      a.textContent="Current directory · "+c.listed+" listed + "+c.unlisted+" unlisted = "+c.total+" companies →";
      archive.before(a);
    }
  }).catch(()=>{});

  if (fresh.length) { menuTools(); return; }

  document.documentElement.classList.add("sw2m-on");
  // Classic sidebar: new logo in front of the old one (kept, hidden: v4.js reads it) and the grouped links in classic markup.
  var side = document.querySelector(".sw-layout > .sw-side");
  if (side) {
    var nav = side.querySelector(":scope > .sw-nav");
    if (nav) nav.innerHTML = MENU.map(function (g) {
      return '<div class="sw-nav-group"><div class="sw-nav-label">' + esc(g[0].toUpperCase()) + '</div><nav class="sw-links" aria-label="' + esc(g[0].toLowerCase()) + '">'
        + g[1].map(function (l) { return link(l, "sw-link", true); }).join("") + "</nav></div>";
    }).join("");
    var old = side.querySelector(":scope > .sw-logo");
    if (old && !side.querySelector(":scope > .sw2m-logo")) {
      var a = document.createElement("a");
      a.className = "sw2m-logo"; a.href = "index.html"; a.setAttribute("aria-label", "Nordl Stockwatch overview");
      a.innerHTML = '<img src="' + LOGO + '" alt="Nordl Stockwatch" width="200" height="67">';
      side.insertBefore(a, old);
      old.hidden = true;
    }
    side.classList.add("sw2m-side");
  }
  // Phone drawer and the header "All research tools" drawer: the same links in three sections.
  document.querySelectorAll(".sw-mobile-drawer, .sw-brand-drawer").forEach(function (d) {
    d.innerHTML = DRAWER.map(function (s) {
      return "<section><p>" + esc(s[0].toUpperCase()) + "</p><div>" + s[1].map(function (i) { return MENU[i][1].map(function (l) { return link(l, "sw-mobile-drawer-link", true); }).join(""); }).join("") + "</div></section>";
    }).join("");
  });
  window.SW2_MENU = MENU;
  if(document.readyState==="loading")document.addEventListener("DOMContentLoaded",classicCutover,{once:true});else classicCutover();
})();
