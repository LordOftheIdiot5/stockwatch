"""Batch 3: disclosed edges, unverified leads, curated graph and independent energy source."""
import functools,http.server,json,threading
from pathlib import Path
from playwright.sync_api import sync_playwright
ROOT=Path(__file__).resolve().parents[1]
OUT=ROOT/"workspace-previews";OUT.mkdir(exist_ok=True)
data=json.loads((ROOT/"data/company-relationships.json").read_text())
review=json.loads((ROOT/"data/relationship-review.json").read_text())
energy=json.loads((ROOT/"data/shared-energy-context.json").read_text())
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
            page.goto(base+"intelligence-v2.html?entity=nvidia&ticker=WWI.OL")
            page.wait_for_selector("#ig-records [data-edge]")
            assert page.locator("#ig-entities").inner_text()==f"{len(data['entities']):,}"
            assert page.locator("#ig-edges").inner_text()==f"{len(data['relationships']):,}"
            assert page.locator("#ig-leads").inner_text()==f"{len(review['candidates']):,}"
            assert "NVIDIA" in page.locator(".ig-network .ig-center").inner_text()
            assert "TSMC" in page.locator("#ig-records").inner_text() or "Taiwan Semiconductor" in page.locator("#ig-records").inner_text()
            assert all(e in {r["id"] for r in data["relationships"]} for e in page.locator("#ig-records [data-edge]").evaluate_all("(els)=>els.map(x=>x.dataset.edge)"))
            # The shared menu grows independently of the commercial graph.
            hrefs="nodes => nodes.map(a => a.getAttribute('href'))"
            routes=page.locator(".sw2-nav a").evaluate_all(hrefs)
            assert all(routes) and len(routes)==len(set(routes))
            required=set("""index.html intelligence-map/ workspace-v2.html terminal-v2.html
                index.html#heatmap stocks-v2.html unlisted-v2.html spreads-v2.html shorts-v2.html
                company-preview.html directory-v2.html terminal-v2.html?tab=co intelligence-v2.html
                themes-v2.html#theme-sectors themes-v2.html#theme-opportunity-radar index.html#news
                news-preview.html news-desk-v2.html calendar-v2.html briefings-v2.html index.html#economy
                commodities-v2.html materials-v2.html housing-v2.html shipping-v2.html aviation-v2.html
                road-rail-v2.html medicine-v2.html index.html#data search-v2.html data-products-v2.html
                research-v2.html health-v2.html about-v2.html""".split())
            assert required.issubset(routes),required.difference(routes)
            assert page.locator(".sw2-nav a[aria-current=page]").get_attribute("href")=="intelligence-v2.html"
            if width==375:
                page.locator(".sw2-menu").click()
                assert page.locator("#sw2-drawer").is_visible()
                assert page.locator("#sw2-drawer a").evaluate_all(hrefs)==routes
                page.locator(".sw2-menu").click()
            else:
                assert page.locator(".sw2-side").is_visible()
            page.screenshot(path=str(OUT/f"batch3-intelligence-firstfold-{width}.png"))
            page.locator("#ig-hops").select_option("2")
            page.locator("#ig-kind").select_option("supplies")
            assert page.locator("#ig-records [data-edge]").count()>0
            assert "37.04% ownership" in page.locator("#ig-ownership").inner_text()
            assert "64.400 USD/m³ · 2026-09-30" in page.locator("#ig-ownership").inner_text()
            page.locator("#ig-query").fill("no-such-listing-zzzz")
            assert "No matching listings" in page.locator("#ig-instrument").inner_text()
            page.locator("#ig-query").fill("Frontline")
            assert page.locator("#ig-listing option").count()>0
            assert "Selected instrument record" in page.locator("#ig-instrument").inner_text()
            page.wait_for_selector("#sharedEnergyRows meter")
            assert page.locator("#sharedEnergyRows meter").count()==len(energy["zones"])
            assert page.locator("#ig-us .ig-card").count()>0
            assert page.evaluate("document.documentElement.scrollWidth <= innerWidth+1")
            assert not errors,errors
            page.evaluate("scrollTo(0,0)")
            page.screenshot(path=str(OUT/f"batch3-intelligence-{width}.png"),full_page=True)
            page.close()
        fail=browser.new_page(viewport={"width":375,"height":900})
        fail.route("**/*",lambda r:r.abort() if r.request.url.endswith("company-relationships.json") or not r.request.url.startswith(base) else r.continue_())
        fail.goto(base+"intelligence-v2.html")
        fail.wait_for_function("document.querySelector('#ig-commercial-status').textContent.includes('unavailable')")
        assert fail.locator("#ig-records [data-edge]").count()==0
        fail.wait_for_selector("#sharedEnergyRows meter")
        fail.close();browser.close()
finally:
    server.shutdown();server.server_close()
