"""Reference-only directory preview acceptance on the exact retained source snapshot."""
import functools
import http.server
import json
import threading
from pathlib import Path
from playwright.sync_api import sync_playwright
ROOT=Path(__file__).resolve().parents[1]
OUT=ROOT/"workspace-previews";OUT.mkdir(exist_ok=True)
data=json.loads((ROOT/"data/instrument-directory.json").read_text())
records=data["records"]; first=records[0]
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
            page.goto(base+"directory-v2.html")
            page.wait_for_function("document.querySelector('#dir-status').textContent.includes('Reference snapshot loaded.')")
            assert page.locator("#dir-records").text_content()==f"{len(records):,}"
            assert page.locator("#dir-venues").text_content()==str(len({r['mic'] for r in records}))
            assert page.locator("#dir-complete").text_content()==str(sum(v.get('status')=='ok' and v.get('complete') is True for v in data['venues'].values()))
            assert page.locator("#dir-partial").text_content()==str(sum(v.get('status')=='partial' for v in data['venues'].values()))
            assert page.locator(".sw2-nav a").count()==29
            assert page.locator(".sw2-nav a[aria-current=page]").get_attribute("href")=="directory-v2.html"
            assert page.locator(".sw2-side-foot a[href='directory.html']").count()==1
            if width==375:
                page.locator(".sw2-menu").click()
                assert page.locator("#sw2-drawer").is_visible()
                assert page.locator("#sw2-drawer a").count()==29
                page.locator(".sw2-menu").click()
            else:
                assert page.locator(".sw2-side").is_visible()
            page.screenshot(path=str(OUT/f"batch3-directory-firstfold-{width}.png"))
            assert page.locator("#dir-rows tr").count()==(15 if width==375 else 30)
            page.locator("#dir-next").click()
            assert page.locator("#dir-page").inner_text().startswith("16" if width==375 else "31")
            page.locator("#dir-query").fill(first["figi"])
            assert first["name"] in page.locator("#dir-rows").inner_text()
            assert first["figi"] in page.locator("#dir-rows").inner_text()
            assert "identity not matched" in page.locator("#dir-rows").inner_text()
            assert page.locator("#dir-rows a").first.get_attribute("href").startswith("stocks-v2.html?q=")
            page.locator("#dir-clear").click()
            page.locator("#dir-venue").select_option(first["mic"])
            assert page.locator("#dir-matches").inner_text()==f"{sum(r['mic']==first['mic'] for r in records):,} matching records"
            for mic,v in data["venues"].items():
                assert page.locator(f".dir-venue-card[data-mic='{mic}']").get_attribute("data-status")==v["status"]
            page.locator("#dir-query").fill("no-such-reference-zzzz")
            assert "No matching reference records" in page.locator("#dir-rows").inner_text()
            page.locator("#dir-clear").click()
            assert page.evaluate("document.documentElement.scrollWidth <= innerWidth+1")
            assert not errors,errors
            page.evaluate("scrollTo(0,0)")
            page.screenshot(path=str(OUT/f"batch3-directory-{width}.png"),full_page=True)
            page.close()
        fail=browser.new_page(viewport={"width":375,"height":900})
        fail.route("**/*",lambda r:r.abort() if r.request.url.endswith("instrument-directory.json") or not r.request.url.startswith(base) else r.continue_())
        fail.goto(base+"directory-v2.html")
        fail.wait_for_function("document.querySelector('#dir-status').textContent.includes('no records inferred')")
        assert fail.locator("#dir-records").text_content()=="—"
        assert fail.locator("#dir-rows a").count()==0
        fail.close();browser.close()
finally:
    server.shutdown();server.server_close()
