"""Batch 4: actual historical audit, identity mapping and outage fallback."""
import functools,http.server,json,threading
from pathlib import Path
from playwright.sync_api import sync_playwright
ROOT=Path(__file__).resolve().parents[1]
OUT=ROOT/"workspace-previews";OUT.mkdir(exist_ok=True)
history=json.loads((ROOT/"data/history-coverage.json").read_text())
coverage=json.loads((ROOT/"data/research-coverage.json").read_text())
targets=json.loads((ROOT/"data/research-targets.json").read_text())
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
            page.goto(base+"research-v2.html")
            page.wait_for_selector("#historyMetrics .tile")
            assert page.locator("#historyMetrics .tile").count()==6
            h=history["licensedEquityHistory"]
            assert f"{h['series']:,} series / {h['observations']:,} dated closes" in page.locator("#historyMetrics").inner_text()
            page.wait_for_function("document.querySelector('#targetStatus').textContent.includes('research listings')")
            assert f"of {len(coverage['records'])} research listings" in page.locator("#targetStatus").inner_text()
            assert page.locator(".sw2-nav a").count()==34
            assert page.locator(".sw2-nav a[href='aviation-v2.html']").count()==1
            assert page.locator(".sw2-nav a[href='road-rail-v2.html']").count()==1
            assert page.locator(".sw2-nav a[href='medicine-v2.html']").count()==1
            assert page.locator(".sw2-nav a[aria-current=page]").get_attribute("href")=="research-v2.html"
            if width==375:
                page.locator(".sw2-menu").click()
                assert page.locator("#sw2-drawer a").count()==34
                assert page.locator("#sw2-drawer a[href='aviation-v2.html']").count()==1
                assert page.locator("#sw2-drawer a[href='road-rail-v2.html']").count()==1
                assert page.locator("#sw2-drawer a[href='medicine-v2.html']").count()==1
                page.locator(".sw2-menu").click()
            page.screenshot(path=str(OUT/f"batch4-research-firstfold-{width}.png"))
            # A failed provider refresh keeps older, unverified candidates separately.
            # Exercise each state in the actual snapshot without inventing a live mapping.
            states={}
            for r in coverage["records"]:
                state="current" if r.get("currentCandidate") else "retained" if r.get("lastCandidate") else "missing"
                states.setdefault(state,r)
            assert states
            for state,r in states.items():
                mapping=r.get("currentCandidate") or r.get("lastCandidate")
                query=mapping["figi"] if mapping else r["isin"]
                assert query
                page.locator("#targetQuery").fill(query)
                button=page.locator("#targetRows button[data-target='"+r["id"]+"']")
                assert button.count()==1
                row=button.locator("xpath=ancestor::tr").inner_text()
                button.click()
                detail=page.locator("#targetDetail").inner_text()
                assert "No connected quote feed" in detail
                if mapping:
                    assert mapping["figi"] in detail and mapping["figi"] in row
                    assert "unverified" in detail and "unverified" in row
                    if state=="retained":
                        assert "Retained" in row and "Earlier candidate retained" in detail
                        assert "Current mapping candidate" not in detail
                    else:
                        assert "Current mapping candidate" in detail
                else:
                    assert "No candidate" in row and "No candidate available" in detail
            page.locator("#targetQuery").fill("no-such-reference-xyz")
            assert "No matches" in page.locator("#targetRows").inner_text()
            page.locator("#targetQuery").fill("")
            page.locator("#targetNext").click()
            assert "Page 2" in page.locator("#targetPage").inner_text()
            assert page.evaluate("document.documentElement.scrollWidth <= innerWidth+1")
            assert not errors,errors
            page.evaluate("scrollTo(0,0)")
            page.screenshot(path=str(OUT/f"batch4-research-{width}.png"),full_page=True)
            page.close()
        fail=browser.new_page(viewport={"width":375,"height":900})
        fail.route("**/*",lambda r:r.abort() if not r.request.url.startswith(base) or any(x in r.request.url for x in ("data/history-coverage.json","data/research-coverage.json")) else r.continue_())
        fail.goto(base+"research-v2.html")
        fail.wait_for_function("document.querySelector('#targetStatus').textContent.includes('editorial targets only')")
        assert f"of {len(targets['targets'])} research listings" in fail.locator("#targetStatus").inner_text()
        assert "counts are not inferred" in fail.locator("#historyStatus").inner_text()
        fail.close();browser.close()
finally:
    server.shutdown();server.server_close()
