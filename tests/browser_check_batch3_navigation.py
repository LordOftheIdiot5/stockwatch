"""Batch 3 integrated navigation, global search and retained classic access."""
import functools,http.server,threading
from pathlib import Path
from playwright.sync_api import sync_playwright
ROOT=Path(__file__).resolve().parents[1]
OUT=ROOT/"workspace-previews";OUT.mkdir(exist_ok=True)
routes={"unlisted-v2.html":"unlisted.html","directory-v2.html":"directory.html","search-v2.html":"search.html","intelligence-v2.html":"intelligence.html","themes-v2.html#theme-sectors":"investment-themes.html","themes-v2.html#theme-opportunity-radar":"investment-themes.html","spreads-v2.html":"spreads.html","shorts-v2.html":"shorts.html"}
server=http.server.ThreadingHTTPServer(("127.0.0.1",0),functools.partial(http.server.SimpleHTTPRequestHandler,directory=str(ROOT)))
threading.Thread(target=server.serve_forever,daemon=True).start()
base=f"http://127.0.0.1:{server.server_port}/"
try:
    with sync_playwright() as p:
        browser=p.chromium.launch()
        for width in (1440,375):
            page=browser.new_page(viewport={"width":width,"height":1000},reduced_motion="reduce")
            page.route("**/*",lambda r:r.continue_() if r.request.url.startswith(base) else r.abort())
            errors=[]
            page.on("pageerror",lambda e:errors.append(str(e)))
            page.goto(base+"index.html")
            # The homepage globe loads scripts in sequence, even after window.load.
            page.wait_for_function("document.querySelector('#sw2-globe-frame')?.contentWindow?.NORDL_MAP_READY === true")
            page.wait_for_selector(".sw2-nav a",state="attached")
            shortcuts=page.locator("#research-links")
            archive=page.locator(".archive-links")
            assert not archive.locator("#classic-pages").is_visible()
            modern=shortcuts.locator("a").evaluate_all("xs=>xs.map(a=>a.getAttribute('href'))")
            tools=page.locator(".sw2-nav a").evaluate_all("xs=>xs.map(a=>a.getAttribute('href'))")
            assert len(set(modern))==15 and set(modern)-set(tools)=={"price-history.html"}
            assert "terminal-v2.html?tab=co" in modern
            assert page.locator(".sw2-foot a[href='workspace-v2.html']:visible").count()==1
            archive.locator("summary").press("Enter")
            assert archive.locator("#classic-pages a:visible").count()==15
            assert archive.locator("a[href='workspace.html']:visible").count()==1
            archive.locator("summary").press("Enter")
            page.evaluate("scrollTo(0,0)")
            for dest,classic in routes.items():
                nav=page.locator(".sw2-nav")
                assert nav.locator("a").count()==34
                assert nav.locator("a[href='"+dest+"']").count()==1
                page.locator(".sw2-menu").click()
                target=page.locator("#sw2-drawer a[href='"+dest+"']")
                target.click()
                page.wait_for_url(base+dest)
                page.locator("#sw2-drawer a").first.wait_for(state="attached")
                page.wait_for_function("(dest)=>Array.from(document.querySelectorAll('.sw2-nav a[aria-current]')).some(a=>a.getAttribute('href')===dest)",arg=dest)
                assert page.locator(".sw2-nav a[aria-current]").count()==1
                assert page.locator(".sw2-side-foot a[href='"+classic+"'],.sw2-preview a[href='"+classic+"'],.sw2-foot a[href='"+classic+"']").count()>=1
                if dest.startswith("themes-v2"):
                    target_panel=dest.split("#")[1]
                    page.locator("#"+target_panel).wait_for(state="visible")
                assert page.evaluate("document.documentElement.scrollWidth <= innerWidth+1"),dest
                if width==375:
                    bounded={"unlisted-v2.html":"#ul-news-items","intelligence-v2.html":"#ig-records","themes-v2.html#theme-opportunity-radar":"#n99-results","spreads-v2.html":"#ab-candidates"}.get(dest)
                    if bounded:
                        panel=page.locator(bounded)
                        assert panel.get_attribute("tabindex")=="0"
                        assert panel.evaluate("(e)=>getComputedStyle(e).overflowY")== "auto"
                page.evaluate("scrollTo(0,0)")
                page.screenshot(path=str(OUT/f"batch3-integrated-{dest.replace('.html','').replace('#','-')}-{width}.png"))
                page.locator(".sw2-menu").click()
                page.locator("#sw2-drawer a[href='index.html']").click()
                page.wait_for_url(base+"index.html")
                # The homepage globe loads scripts in sequence, even after window.load.
                page.wait_for_function("document.querySelector('#sw2-globe-frame')?.contentWindow?.NORDL_MAP_READY === true")
            form=page.locator(".sw2-top form.sw2-global-search")
            form.locator("input").fill("NVIDIA")
            form.locator("button").click()
            page.wait_for_url("**/search-v2.html?q=NVIDIA")
            assert page.locator("#sr-q").input_value()=="NVIDIA"
            assert not errors,errors
            for classic in set(routes.values()):
                page.goto(base+classic,wait_until="load")
                assert page.locator(".sw2-nav a[href='search-v2.html'],.sw-links a[href='search-v2.html'],.sw-brand-drawer a[href='search-v2.html']").count()>=1
            page.close()
        browser.close()
finally:
    server.shutdown();server.server_close()
