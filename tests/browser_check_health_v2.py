"""Batch 4: actual source scopes, missing-source isolation and on-demand endpoint probes."""
import functools,http.server,json,threading
from pathlib import Path
from playwright.sync_api import sync_playwright
ROOT=Path(__file__).resolve().parents[1]
OUT=ROOT/"workspace-previews";OUT.mkdir(exist_ok=True)
h=json.loads((ROOT/"data/source-health.json").read_text())
daily=json.loads((ROOT/"data/daily-price-coverage-v105.json").read_text())
index=json.loads((ROOT/"data/research-index.json").read_text())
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
            page.goto(base+"health-v2.html")
            page.wait_for_function("document.querySelector('#dh-status').textContent.startsWith('Scanner health:')")
            assert page.locator("#dh-scan").inner_text()==f"{h['priced']:,} / {h['tracked']:,}"
            f=h["priceFreshness"]
            assert page.locator("#dh-session").inner_text()==f"{f['equities']['comparable']:,} / {f['total']:,}"
            assert page.locator("#dh-index").inner_text()==f"{len(index['datasets']):,}"
            assert page.locator("#dh-failures").inner_text()==str(sum(r["failed"]>0 for r in h["sourceRequests"].values()))
            page.locator("#dailyPriceCoverage .sw105-stat").first.wait_for()
            assert page.locator("#dailyPriceCoverage .sw105-stat").count()==6
            assert str(daily["summary"]["listings"]) in page.locator("#dh-daily-stamp").inner_text()
            page.locator("#venuePriceEvidence .sw-v97-table").wait_for()
            page.wait_for_function("document.querySelector('#venuePriceEvidence .sw-v97-scroll').tabIndex===0")
            assert page.locator("#dailyPriceCoverage .sw105-table-wrap").get_attribute("tabindex")=="0"
            page.wait_for_function("!document.querySelector('#officialStatusBody').textContent.includes('Loading')")
            assert page.locator(".sw2-nav a").count()==32
            assert page.locator(".sw2-nav a[href='aviation-v2.html']").count()==1
            assert page.locator(".sw2-nav a[href='road-rail-v2.html']").count()==1
            assert page.locator(".sw2-nav a[href='medicine-v2.html']").count()==1
            assert page.locator(".sw2-nav a[aria-current=page]").get_attribute("href")=="health-v2.html"
            if width==375:
                page.locator(".sw2-menu").click()
                assert page.locator("#sw2-drawer a").count()==32
                assert page.locator("#sw2-drawer a[href='aviation-v2.html']").count()==1
                assert page.locator("#sw2-drawer a[href='road-rail-v2.html']").count()==1
                assert page.locator("#sw2-drawer a[href='medicine-v2.html']").count()==1
                page.locator(".sw2-menu").click()
            assert "Not checked" in page.locator("#d1ArchiveStatus").inner_text()
            assert "Not checked" in page.locator("#dh-coverage-result").inner_text()
            page.screenshot(path=str(OUT/f"batch4-health-firstfold-{width}.png"))
            page.locator("#dh-coverage-check").click()
            page.wait_for_function("document.querySelector('#dh-coverage-result').textContent.includes('unavailable')")
            page.route("**/api/health",lambda r:r.fulfill(status=200,content_type="application/json",body=json.dumps({"status":"ok","articles":123})))
            page.locator("#dh-d1-check").click()
            page.wait_for_function("document.querySelector('#d1ArchiveStatus').textContent.includes('123 archived articles')")
            page.unroute("**/api/health")
            page.locator("#dh-d1-check").click()
            page.wait_for_function("document.querySelector('#d1ArchiveStatus').textContent.includes('unavailable')")
            assert page.evaluate("document.documentElement.scrollWidth <= innerWidth+1")
            assert not errors,errors
            page.evaluate("scrollTo(0,0)")
            page.screenshot(path=str(OUT/f"batch4-health-{width}.png"),full_page=True)
            page.close()
        fail=browser.new_page(viewport={"width":375,"height":900})
        fail.route("**/*",lambda r:r.abort() if "data/source-health.json" in r.request.url or not r.request.url.startswith(base) else r.continue_())
        fail.goto(base+"health-v2.html")
        fail.wait_for_function("document.querySelector('#dh-status').textContent.startsWith('Scanner health:')")
        assert fail.locator("#dh-scan").inner_text()=="— / —"
        assert "snapshot unavailable" in fail.locator("#app").inner_text()
        assert fail.locator("#dh-index").inner_text()==f"{len(index['datasets']):,}"
        fail.close();browser.close()
finally:
    server.shutdown();server.server_close()
