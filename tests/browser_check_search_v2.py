"""Batch 3 global search: same legacy engine, real index and partial-source isolation."""
import functools
import http.server
import json
import threading
from pathlib import Path
from playwright.sync_api import sync_playwright
ROOT=Path(__file__).resolve().parents[1]
OUT=ROOT/"workspace-previews";OUT.mkdir(exist_ok=True)
first=json.loads((ROOT/"data/instrument-directory.json").read_text())["records"][0]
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
            page.goto(base+"search-v2.html?q="+first["figi"]+"&kind=Instrument")
            page.wait_for_selector("#sr-sources [data-source=directory][data-state=loaded]")
            page.wait_for_selector(".sr-result")
            assert page.locator("#sr-sources article").count()==9
            assert page.locator("#sr-counts article").count()==6
            assert first["name"] in page.locator("#sr-results").inner_text()
            assert page.locator("#sr-results a").first.get_attribute("href")=="directory-v2.html?q="+first["figi"]
            assert page.locator(".sw2-nav a").count()==29
            assert page.locator(".sw2-nav a[aria-current=page]").get_attribute("href")=="search-v2.html"
            assert page.locator(".sw2-side-foot a[href='search.html']").count()==1
            if width==375:
                page.locator(".sw2-menu").click()
                assert page.locator("#sw2-drawer").is_visible()
                assert page.locator("#sw2-drawer a").count()==29
                page.locator(".sw2-menu").click()
            else:
                assert page.locator(".sw2-side").is_visible()
            page.screenshot(path=str(OUT/f"batch3-search-firstfold-{width}.png"))
            page.locator("#sr-clear").click()
            assert "Enter a search term" in page.locator("#sr-status").inner_text()
            page.locator("#sr-kind").select_option("Instrument")
            page.locator("#sr-q").fill(first["mic"])
            assert page.locator(".sr-result").count()>0
            assert page.locator(".sr-result").count()<=(10 if width==375 else 20)
            if page.locator("#sr-next").is_enabled():
                page.locator("#sr-next").click()
                assert page.locator("#sr-page").inner_text().startswith("11" if width==375 else "21")
            page.locator("#sr-q").fill("no-such-reference-zzzz")
            assert "No matching records" in page.locator("#sr-results").inner_text()
            page.locator("#sr-q").fill(first["figi"])
            page.locator("#sr-form button[type=submit]").click()
            assert "q="+first["figi"] in page.url
            assert page.evaluate("document.documentElement.scrollWidth <= innerWidth+1")
            assert not errors,errors
            page.evaluate("scrollTo(0,0)")
            page.screenshot(path=str(OUT/f"batch3-search-{width}.png"),full_page=True)
            page.close()
        fail=browser.new_page(viewport={"width":375,"height":900})
        fail.route("**/*",lambda r:r.abort() if r.request.url.endswith("instrument-directory.json") or not r.request.url.startswith(base) else r.continue_())
        fail.goto(base+"search-v2.html?q="+first["figi"]+"&kind=Instrument")
        fail.wait_for_selector("#sr-sources [data-source=directory][data-state=unavailable]")
        assert "Unavailable: Instrument directory" in fail.locator("#sr-status").inner_text()
        assert fail.locator("#sr-results a").count()==0
        assert fail.locator("#sr-sources [data-source=watchlist][data-state=loaded]").count()==1
        fail.close();browser.close()
finally:
    server.shutdown();server.server_close()
