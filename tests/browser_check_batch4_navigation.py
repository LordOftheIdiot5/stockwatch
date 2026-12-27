"""Batch 4 shared navigation: 34 exact destinations (Intelligence map added 13 Dec 2026), all six new pages, classic access."""
import functools,http.server,threading
from pathlib import Path
from playwright.sync_api import sync_playwright
ROOT=Path(__file__).resolve().parents[1]
OUT=ROOT/"workspace-previews";OUT.mkdir(exist_ok=True)
routes={"news-desk-v2.html":("news.html","#newsGroups"),"calendar-v2.html":("calendar.html","#ca-events tr"),"data-products-v2.html":("data-products.html","#dpGrid .dp-product"),"research-v2.html":("research.html","#historyMetrics .tile"),"health-v2.html":("health.html","#dailyPriceCoverage .sw105-stat"),"about-v2.html":("welcome.html","#ab-title")}
expected={"index.html","intelligence-map/","workspace-v2.html","terminal-v2.html","index.html#heatmap","stocks-v2.html","unlisted-v2.html","spreads-v2.html","shorts-v2.html","company-preview.html","directory-v2.html","terminal-v2.html?tab=co","intelligence-v2.html","themes-v2.html#theme-sectors","themes-v2.html#theme-opportunity-radar","index.html#news","news-preview.html","index.html#economy","commodities-v2.html","materials-v2.html","housing-v2.html","shipping-v2.html","aviation-v2.html","road-rail-v2.html","medicine-v2.html","index.html#data","search-v2.html","briefings-v2.html"}|set(routes)
server=http.server.ThreadingHTTPServer(("127.0.0.1",0),functools.partial(http.server.SimpleHTTPRequestHandler,directory=str(ROOT)))
threading.Thread(target=server.serve_forever,daemon=True).start()
base=f"http://127.0.0.1:{server.server_port}/"
def menu(page,selector):
    links=page.locator(selector+" a").evaluate_all("(xs)=>xs.map(x=>x.getAttribute('href'))")
    assert len(links)==34 and set(links)==expected,(selector,links)
def all_tools(page):
    # The market homepage uses its drawer at every width. Classic pages
    # retain their desktop sidebar and phone menu.
    menu(page,".sw2-nav")
    toggle=page.locator(".sw2-menu")
    assert toggle.is_visible()
    if page.locator("#sw2-drawer").is_hidden():
        toggle.click()
    drawer="#sw2-drawer"
    menu(page,drawer)
    assert page.locator(drawer+" a:visible").count()==len(expected)
    return drawer
def check_research_pages(page, width):
    pages={url.split("#")[0].split("?")[0] for url in expected
           if "-v2.html" in url or url=="news-preview.html"}
    assert len(pages)==25
    for dest in sorted(pages):
        page.goto(base+dest)
        assert page.locator(".market-primary a").count()==5,dest
        assert page.locator(".market-primary").is_visible()==(width>760),dest
        assert page.locator(".sw2-side").is_hidden()
        assert page.locator(".sw2-global-search input:visible").count()==1
        assert page.locator(".sw2-global-search").get_attribute("action")=="search-v2.html"
        assert page.locator(".market-mode:visible").count()==1
        assert page.locator("html").get_attribute("data-theme")=="dark"
        page.locator(".market-mode").click()
        assert page.locator("html").get_attribute("data-theme")=="light"
        assert page.evaluate("document.documentElement.scrollWidth <= innerWidth+1"),dest
        assert page.locator(".sw2-top").evaluate("el=>el.scrollWidth<=el.clientWidth+1"),dest
        assert page.locator(".research-context .sw2-home:visible").count()==1
        for href in page.locator(".sw2-side-foot a").evaluate_all("aa=>aa.map(a=>a.getAttribute('href'))"):
            assert page.locator(f".research-context a[href='{href}']:visible").count()==1,(dest,href)
        toggle=page.locator(".sw2-menu")
        toggle.press("Enter")
        field=page.locator("#sw2-drawer .menu-filter input")
        assert field.evaluate("e=>document.activeElement===e"),dest
        assert toggle.get_attribute("aria-expanded")=="true"
        drawer=all_tools(page)
        assert page.locator(drawer+" a[aria-current]").count()==1,dest
        field.fill("heatmap")
        assert page.locator(drawer+" a:visible").count()==1
        field.press("Escape")
        assert page.locator(drawer+" a:visible").count()==34
        field.press("Escape")
        assert toggle.evaluate("e=>document.activeElement===e")
        assert toggle.get_attribute("aria-expanded")=="false"
        if dest=="stocks-v2.html":
            page.locator("#st-rows tr").first.wait_for()
            page.screenshot(path=str(OUT/f"stocks-light-{width}.png"))
            page.locator(".sw2-top-logo").click()
            page.wait_for_url(base+"index.html")
            # The homepage globe loads scripts in sequence, even after window.load.
            page.wait_for_function("document.querySelector('#sw2-globe-frame')?.contentWindow?.NORDL_MAP_READY === true")
            assert page.locator("html").get_attribute("data-theme")=="light"
            page.goto(base+dest)
            assert page.locator("html").get_attribute("data-theme")=="light"
        page.locator(".market-mode").click()
        assert page.locator("html").get_attribute("data-theme")=="dark"
    print(f"25 research pages, 34 destinations, {width}px passed",flush=True)
try:
    with sync_playwright() as p:
        browser=p.chromium.launch()
        for width in (1440,375):
            page=browser.new_page(viewport={"width":width,"height":1000},reduced_motion="reduce")
            page.route("**/*",lambda r:r.continue_() if r.request.url.startswith(base) else r.abort())
            errors=[]
            page.on("pageerror",lambda e:errors.append(str(e)))
            check_research_pages(page,width)
            page.goto(base+"index.html")
            # The homepage globe loads scripts in sequence, even after window.load.
            page.wait_for_function("document.querySelector('#sw2-globe-frame')?.contentWindow?.NORDL_MAP_READY === true")
            for dest,(classic,ready) in routes.items():
                nav=all_tools(page)
                page.locator(nav+" a[href='"+dest+"']").click()
                page.wait_for_url(base+dest)
                page.locator(ready).first.wait_for(state="attached")
                menu(page,".sw2-nav")
                assert page.locator(".sw2-nav a[aria-current=page]").count()==1
                assert page.locator(".sw2-nav a[aria-current=page]").get_attribute("href")==dest
                assert page.locator(".sw2-side-foot a[href='"+classic+"'],.sw2-preview a[href='"+classic+"'],.sw2-foot a[href='"+classic+"']").count()>=1
                assert page.locator(".sw2-top form.sw2-global-search").count()==1
                assert page.evaluate("document.documentElement.scrollWidth <= innerWidth+1"),dest
                page.evaluate("scrollTo(0,0)")
                page.screenshot(path=str(OUT/f"batch4-integrated-{dest.replace('.html','')}-{width}.png"))
                nav=all_tools(page)
                page.locator(nav+" a[href='index.html']").click()
                page.wait_for_url(base+"index.html")
                # The homepage globe loads scripts in sequence, even after window.load.
                page.wait_for_function("document.querySelector('#sw2-globe-frame')?.contentWindow?.NORDL_MAP_READY === true")
            nav=all_tools(page)
            page.locator(nav+" a[href='aviation-v2.html']").click()
            page.wait_for_url(base+"aviation-v2.html")
            menu(page,".sw2-nav")
            assert page.locator(".sw2-nav a[aria-current=page]").get_attribute("href")=="aviation-v2.html"
            assert page.locator("#fuel tbody tr").count()==23
            assert page.locator("#cargo").is_visible()
            page.locator("#av-range").wait_for(state="visible")
            for months,count in (("12",12),("36",36),("60",60),("120",120),("all",131),("23",23)):
                page.locator(f'#av-range button[data-months="{months}"]').click()
                assert page.locator("#fuel tbody tr").count()==count
                assert page.locator(f'#av-range button[data-months="{months}"]').get_attribute("aria-pressed")=="true"
                assert page.locator("#av-fuel-chart .sw2-line").count()==1
                assert page.evaluate("document.documentElement.scrollWidth <= innerWidth+1")
            page.route("**/data/aviation-av01.json",lambda r:r.abort())
            page.reload()
            page.wait_for_function("document.getElementById('av-fuel-status').textContent.includes('unavailable or inconsistent')")
            assert page.locator("#av-range").is_hidden()
            assert page.locator("#fuel tbody tr").count()==23
            page.unroute("**/data/aviation-av01.json")
            page.reload()
            page.locator("#av-range").wait_for(state="visible")
            assert page.evaluate("document.documentElement.scrollWidth <= innerWidth+1")
            page.screenshot(path=str(OUT/f"batch4-aviation-{width}.png"))
            assert not errors,errors
            for dest,(classic,_) in routes.items():
                response=page.goto(base+classic,wait_until="load")
                assert response and response.status==200
                for selector in (".sw-nav",".sw-mobile-drawer",".sw-brand-drawer"):
                    if page.locator(selector).count():menu(page,selector)
            page.close()
        # A03 local-only review pages: actual frontend, synthetic fixtures, no held source data.
        import runpy
        review=runpy.run_path(str(ROOT/"docs/research/a03-01-sector-review/browser_check_release_review.py"))
        review["run_review"](browser,base,OUT)
        registry=runpy.run_path(str(ROOT/"docs/research/a03-01-sector-review/browser_check_registry_count.py"))
        registry["run_registry"](browser,base)
        public_sector=runpy.run_path(str(ROOT/"docs/research/a03-01-sector-review/browser_check_public_sector.py"))
        public_sector["run_public_sector"](browser,base)
        browser.close()
finally:
    server.shutdown();server.server_close()

# Existing PR job only. Run exact held-input checks in a separate restrictive server
# AFTER the broad public/synthetic test server and browser have been closed.
# Child reports counts and fixed-stage outcomes only; no data-bearing screenshots.
import os,subprocess,sys
safe_env={k:v for k,v in os.environ.items() if k not in {"DEBUG","PWDEBUG","DEBUG_FILE","PLAYWRIGHT_DEBUG","NODE_DEBUG"}}
subprocess.run([sys.executable,str(ROOT/"docs/research/a03-01-sector-review/browser_check_public_sector.py")],cwd=ROOT,env=safe_env,check=True,timeout=180)
subprocess.run([sys.executable,str(ROOT/"docs/research/a03-01-sector-review/browser_check_consolidated.py"),"--hydrate-pins"],cwd=ROOT,env=safe_env,check=True,timeout=300)
