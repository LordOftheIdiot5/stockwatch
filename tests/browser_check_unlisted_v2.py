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
            assert page.locator(".sw2-nav a").count() == 34
            assert page.locator(".sw2-nav a[aria-current=page]").get_attribute("href") == "unlisted-v2.html"
            assert page.locator(".sw2-side-foot a[href='unlisted.html']").count() == 1
            menu=page.get_by_role("button",name="All tools",exact=True)
            menu.click()
            assert page.locator("#sw2-drawer").is_visible()
            assert page.locator("#sw2-drawer a").count() == 34
            assert page.locator("#sw2-drawer a[href='unlisted-v2.html']").is_visible()
            menu.click()
            assert not page.locator("#sw2-drawer").is_visible()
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
        for width in (320, 1440):
            page=browser.new_page(viewport={"width":width,"height":900})
            # Serve local assets directly for repeated replays, including styles and scripts.
            def offline(route):
                url=route.request.url
                path=(ROOT/url[len(base):].split("?")[0]).resolve()
                if url.startswith(base) and ROOT in path.parents and path.is_file():
                    return route.fulfill(path=path)
                route.abort()
            page.route("**/*",offline)
            scan="2026-12-29T22:27:04Z"
            fixture=dict(schema=1,items=[],attemptedAt=scan)
            page.route("**/unlisted-news-latest-n41.json",lambda r:r.fulfill(json=fixture))
            def replay(provider,coverage):
                fixture.update(provider=provider,coverage=coverage,items=[
                    dict(title=f"Retained {key} {i}",company=key,date="2026-12-27T12:00:00Z",
                         url=f"https://news.google.com/rss/articles/{key}-{i}",tier="named reference",category="Products")
                    for key,row in coverage.items() for i in range(row["retainedReferences"])])
                page.goto(base+"unlisted-v2.html")
                page.wait_for_function("document.querySelector('#ul-news-status').textContent.includes('matching records')")
                assert page.evaluate("document.documentElement.scrollWidth <= innerWidth+1")
                return page.locator("#ul-news-status").inner_text()
            held=dict(status="provider_skipped_after_error",freshNamedReferences=0,retainedReferences=2,
                      lastAttempt="2026-12-28T10:00:00Z",lastSuccess="2026-12-27T09:30:00Z")
            checked=dict(status="named_references_observed",freshNamedReferences=1,retainedReferences=2,lastAttempt=scan,lastSuccess=scan)
            status=replay(dict(status="cooldown",attempted=0,succeeded=0,deferred=1,httpStatus=429,resumeAfter="2026-12-30T01:08:04.125000+00:00"),{"neura":held})
            assert "0 checked · 1 deferred" in status and "Provider HTTP 429" in status
            assert "Retry eligible from 2026-12-30 01:08:04.125000 UTC" in status
            assert "Search paused at last scan" in page.locator("#pg-fresh").inner_text()
            link=page.locator('.ul-news-row').filter(has_text='Retained neura 0')
            assert "2026-12-27" in link.inner_text()
            assert link.locator("a").get_attribute("href")=="https://news.google.com/rss/articles/neura-0"
            page.locator("#ul-news-company").select_option("neura")
            status=page.locator("#ul-news-status").inner_text()
            assert "Deferred" in status and "Last attempt 2026-12-28" in status and "Last success 2026-12-27" in status
            assert "0 references seen this scan · 2 carried over" in status
            assert page.locator(".ul-news-row a:not([href*='news.google.com'])").first.get_attribute("href").startswith("https://")
            status=replay(dict(attempted=1,succeeded=1,deferred=1),{"neura":held,"saga":checked})
            assert "1 checked · 1 deferred" in status and "1 reference seen this scan · 3 carried over" in status
            status=replay(dict(attempted=1,succeeded=1,deferred=0),{"neura":checked})
            assert "1 checked · 0 deferred" in status and "Retry" not in status and "1 reference seen this scan · 1 carried over" in status
            status=replay(dict(attempted=1,succeeded=1,deferred=0),{"neura":dict(status="no_usable_results_or_unconfirmed",freshNamedReferences=0,retainedReferences=0)})
            assert "0 references seen this scan · 0 carried over" in status
            assert "Check totals unavailable" in replay(dict(attempted=0,succeeded=1,deferred=0),{"neura":held})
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
