"""Batch 3 themes: original research engines and data, new shell and radar-first navigation."""
import functools,http.server,json,threading
from pathlib import Path
from playwright.sync_api import sync_playwright
ROOT=Path(__file__).resolve().parents[1]
OUT=ROOT/"workspace-previews";OUT.mkdir(exist_ok=True)
inventory=set()
for name in ("listing-coverage-v1.json","grid-listing-expansion-v1.json","us-equity-seed.json"):
    inventory.update(r["id"] for r in json.loads((ROOT/"data"/name).read_text())["records"])
server=http.server.ThreadingHTTPServer(("127.0.0.1",0),functools.partial(http.server.SimpleHTTPRequestHandler,directory=str(ROOT)))
threading.Thread(target=server.serve_forever,daemon=True).start()
base=f"http://127.0.0.1:{server.server_port}/"
try:
    with sync_playwright() as p:
        browser=p.chromium.launch()
        for width in (1440,375):
            page=browser.new_page(viewport={"width":width,"height":1000},reduced_motion="reduce")
            errors=[]
            page.on("pageerror",lambda e:errors.append(str(e)))
            page.route("**/*",lambda r:r.continue_() if r.request.url.startswith(base) else r.abort())
            page.goto(base+"themes-v2.html")
            page.wait_for_selector("#n99-results article")
            assert page.locator("#theme-opportunity-radar").is_visible()
            assert not page.locator("#theme-sectors").is_visible()
            assert str(len(inventory))+" exact listing references" in page.locator("#n99-summary").inner_text()
            assert "0 with verified valuation" in page.locator("#n99-summary").inner_text()
            assert page.locator(".sw2-nav a").count()==29
            assert page.locator(".sw2-nav a[aria-current=location]").get_attribute("href")=="themes-v2.html#theme-opportunity-radar"
            if width==375:
                page.locator(".sw2-menu").click()
                assert page.locator("#sw2-drawer").is_visible()
                assert page.locator("#sw2-drawer a").count()==29
                page.locator(".sw2-menu").click()
            else:
                assert page.locator(".sw2-side").is_visible()
            page.screenshot(path=str(OUT/f"batch3-themes-firstfold-{width}.png"))
            page.locator("#n99-area").select_option("tech")
            page.locator("#n99-query").fill("NVIDIA")
            card=page.locator("#n99-results article[data-listing-id='XNAS:NVDA']")
            assert card.count()==1
            history=card.locator(".n101-history")
            history.locator("summary").click()
            history.locator("tbody tr").first.wait_for()
            history.locator("select").select_option("quarter")
            assert history.locator("tbody tr").count()>1
            assert "No estimated quarters or valuation" in history.inner_text()
            page.locator("[data-theme-view=sectors]").click()
            page.locator("#theme-sectors").wait_for(state="visible")
            assert page.locator("#theme-sectors .n91-sector-grid article").count()==12
            assert page.locator("#theme-sectors").is_visible()
            page.locator("[data-theme-view=companies]").click()
            page.locator("#theme-companies").wait_for(state="visible")
            page.wait_for_function("document.querySelectorAll('#n55-results article').length===28")
            page.locator("#n55-search").fill("NKT")
            assert page.locator("#n55-results article").count()==1
            page.locator("[data-theme-view=financials]").click()
            page.locator("#theme-financials").wait_for(state="visible")
            page.wait_for_selector("#n55-financial-rows tr")
            assert page.locator("#n55-financial-rows tr").count()==6
            assert page.locator("#theme-international-financials [data-evidence-id]").count()==7
            assert page.evaluate("document.documentElement.scrollWidth <= innerWidth+1")
            page.locator("[data-theme-view=drivers]").click()
            page.locator("#theme-drivers").wait_for(state="visible")
            assert page.locator("#theme-drivers").is_visible()
            page.locator("[data-theme-view=methodology]").click()
            page.locator("#theme-methodology").wait_for(state="visible")
            assert page.locator("#theme-methodology").is_visible()
            page.locator("[data-theme-view=radar]").click()
            page.locator("#theme-opportunity-radar").wait_for(state="visible")
            page.locator("#n86-stage").select_option("all")
            assert page.locator("#n86-results article").count()==8
            assert page.evaluate("document.documentElement.scrollWidth <= innerWidth+1")
            assert not errors,errors
            page.evaluate("scrollTo(0,0)")
            page.screenshot(path=str(OUT/f"batch3-themes-{width}.png"),full_page=True)
            page.close()
        fail=browser.new_page(viewport={"width":375,"height":900})
        fail.route("**/*",lambda r:r.abort() if r.request.url.endswith("listing-coverage-v1.json") or not r.request.url.startswith(base) else r.continue_())
        fail.goto(base+"themes-v2.html#theme-opportunity-radar")
        fail.wait_for_function("document.querySelector('#n99-summary').textContent.includes('unavailable')")
        fail.wait_for_selector("#n86-results article")
        assert fail.locator("#n99-results article").count()==0
        assert fail.locator("#n86-results article").count()==2
        fail.close();browser.close()
finally:
    server.shutdown();server.server_close()
