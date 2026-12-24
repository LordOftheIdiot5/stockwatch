"""Batch 3 preview: source fidelity, mobile navigation, filtering and failure isolation."""
import functools
import http.server
import json
import threading
from pathlib import Path
from playwright.sync_api import sync_playwright

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "workspace-previews"
OUT.mkdir(exist_ok=True)
server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), functools.partial(http.server.SimpleHTTPRequestHandler, directory=str(ROOT)))
threading.Thread(target=server.serve_forever, daemon=True).start()
base = f"http://127.0.0.1:{server.server_port}/"
reviewed = json.loads((ROOT / "data/unlisted-news-reviewed-n41.json").read_text())
try:
    with sync_playwright() as p:
        browser = p.chromium.launch()
        for width in (1440, 375):
            page = browser.new_page(viewport={"width": width, "height": 1000}, reduced_motion="reduce")
            errors = []
            page.on("pageerror", lambda e: errors.append(str(e)))
            page.route("**/*", lambda r: r.continue_() if r.request.url.startswith(base) else r.abort())
            page.goto(base+"unlisted-v2.html")
            page.wait_for_function("document.querySelector('#ul-news-status').textContent.includes('matching records')")
            assert page.locator(".ul-company").count() == len(reviewed["companies"])
            assert page.locator(".ul-event").count() == 5
            assert page.locator("#hasko-handoff").count() == 1
            assert "SE0021308566" in page.locator("#hasko-handoff").inner_text()
            assert page.locator("#grid-equipment-unlisted article").count() == 2
            assert page.locator("#prolec-ge").count() == 1
            assert page.locator(".sw2-nav a").count() == 29
            assert page.locator(".sw2-nav a[aria-current=page]").get_attribute("href") == "unlisted-v2.html"
            assert page.locator(".sw2-side-foot a[href='unlisted.html']").count() == 1
            if width == 1440:
                assert page.locator(".sw2-side").is_visible()
            else:
                page.locator(".sw2-menu").click()
                assert page.locator("#sw2-drawer").is_visible()
                assert page.locator("#sw2-drawer a").count() == 29
                page.locator(".sw2-menu").click()
            page.screenshot(path=str(OUT/f"batch3-unlisted-firstfold-{width}.png"))
            assert page.locator("#ul-reviewed").text_content() == str(len(reviewed["items"]))
            page.locator("#ul-news-tier").select_option("reviewed")
            assert page.locator(".ul-news-row").count() == 20
            page.locator("#ul-news-more").click()
            assert page.locator(".ul-news-row").count() == len(reviewed["items"])
            for key, count in (("reetec",1),("rocsys",1),("monumental",2),("mistral",2),("neura",2),("saga",1)):
                page.locator("#ul-news-company").select_option(key)
                assert page.locator(".ul-news-row").count() == count, key
            page.locator("#ul-query").fill("Monumental")
            assert page.locator(".ul-company:visible").count() == 1
            page.locator("#monumental").get_by_text("Read company news",exact=True).click()
            assert page.locator("#ul-news-company").input_value() == "monumental"
            assert page.locator(".ul-news-row").count() == 2
            page.locator("#ul-query").fill("")
            page.locator("#ul-company-next").click()
            assert f"of {len(reviewed['companies'])}" in page.locator("#ul-company-page").inner_text()
            page.locator("#ul-company-prev").click()
            page.locator("#ul-news-company").select_option("neura")
            page.locator("#ul-news-category").select_option("Partnerships")
            assert page.locator(".ul-news-row").count() == 2
            assert page.evaluate("document.documentElement.scrollWidth <= innerWidth+1")
            assert not errors, errors
            page.evaluate("scrollTo(0,0)")
            page.screenshot(path=str(OUT/f"batch3-unlisted-{width}.png"),full_page=True)
            page.close()
        # Failure of the scanner must not hide reviewed evidence.
        fail=browser.new_page(viewport={"width":375,"height":900})
        fail.route("**/*",lambda r:r.abort() if r.request.url.endswith("unlisted-news-latest-n41.json") or not r.request.url.startswith(base) else r.continue_())
        fail.goto(base+"unlisted-v2.html")
        fail.wait_for_function("document.querySelector('#ul-news-status').textContent.includes('one or more news sources unavailable')")
        assert fail.locator("#ul-reviewed").text_content()==str(len(reviewed["items"]))
        assert fail.locator("#ul-scanned").text_content()=="—"
        assert fail.locator(".ul-news-row").count()==20
        fail.close()
        browser.close()
finally:
    server.shutdown()
    server.server_close()
