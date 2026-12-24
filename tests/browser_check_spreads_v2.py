"""Batch 3 share-class source parity, dated chart and browser-local monitor."""
import functools,http.server,json,threading
from pathlib import Path
from playwright.sync_api import sync_playwright
ROOT=Path(__file__).resolve().parents[1]
OUT=ROOT/"workspace-previews";OUT.mkdir(exist_ok=True)
context=json.loads((ROOT/"data/context.json").read_text())
obs=json.loads((ROOT/"data/spread-observations.json").read_text())
candidates=json.loads((ROOT/"data/ab-research-candidates.json").read_text())
p0=context["shareClasses"][0];key=p0["a"]+"/"+p0["b"]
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
            page.goto(base+"spreads-v2.html")
            page.wait_for_selector("#ab-rows tr")
            assert page.locator("#ab-count").inner_text()==str(len(context["shareClasses"]))
            assert page.locator("#ab-rows tr").count()==len(context["shareClasses"])
            assert page.locator("#ab-candidate-count").inner_text()==str(len(candidates["records"]))
            assert page.locator(".sw2-nav a").count()==29
            assert page.locator(".sw2-nav a[aria-current=page]").get_attribute("href")=="spreads-v2.html"
            if width==375:
                page.locator(".sw2-menu").click()
                assert page.locator("#sw2-drawer").is_visible()
                assert page.locator("#sw2-drawer a").count()==29
                page.locator(".sw2-menu").click()
            else:
                assert page.locator(".sw2-side").is_visible()
            page.screenshot(path=str(OUT/f"batch3-spreads-firstfold-{width}.png"))
            page.locator("#ab-pair").select_option(key)
            page.locator("[data-days='0']").click()
            assert str(len(obs["sessionPairs"][key]))+" observations" in page.locator("#ab-history-status").inner_text()
            assert "Legacy scan-date snapshots excluded" in page.locator("#ab-history-status").inner_text()
            page.locator("#ab-chart svg").wait_for()
            page.locator("#ab-inspect input").fill("0")
            assert obs["sessionPairs"][key][0]["date"] in page.locator("#ab-inspect output").inner_text()
            page.locator("#abFee").fill("0")
            page.locator("#abSlippage").fill("0")
            page.locator("#abHoldings").fill("100")
            expected=int(100*p0["aPrice"]/p0["bPrice"])
            assert page.locator("#abCalcResult strong").first.inner_text()==str(expected)
            page.locator("#abHoldings").fill("0")
            assert "Enter positive prices" in page.locator("#abCalcResult").inner_text()
            page.locator("#abHoldings").fill("100")
            page.locator("#abFollow").check()
            page.locator("#abThreshold").select_option("1.5")
            assert page.evaluate("(k)=>JSON.parse(localStorage.getItem('stockwatch-final-pair-watches'))[k].threshold",key)==1.5
            assert page.evaluate("document.documentElement.scrollWidth <= innerWidth+1")
            assert not errors,errors
            page.evaluate("scrollTo(0,0)")
            page.screenshot(path=str(OUT/f"batch3-spreads-{width}.png"),full_page=True)
            page.close()
        fail=browser.new_page(viewport={"width":375,"height":900})
        fail.route("**/*",lambda r:r.abort() if r.request.url.endswith("data/context.json") or not r.request.url.startswith(base) else r.continue_())
        fail.goto(base+"spreads-v2.html")
        fail.wait_for_function("document.querySelector('#ab-status').textContent.includes('unavailable')")
        assert fail.locator("#ab-rows tr").count()==0
        assert fail.locator("#ab-candidates article").count()==len(candidates["records"])
        fail.close();browser.close()
finally:
    server.shutdown();server.server_close()
