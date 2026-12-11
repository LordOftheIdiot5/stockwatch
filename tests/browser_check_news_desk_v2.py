"""Batch 4: preserve monitored latest 100, local/monthly/cloud archives and source panels."""
import functools,http.server,json,threading
from pathlib import Path
from playwright.sync_api import sync_playwright
ROOT=Path(__file__).resolve().parents[1]
OUT=ROOT/"workspace-previews";OUT.mkdir(exist_ok=True)
recent=json.loads((ROOT/"data/news-latest.json").read_text())
archive=json.loads((ROOT/"data/news-archive.json").read_text())
quality=json.loads((ROOT/"data/news-quality.json").read_text())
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
            page.goto(base+"news-desk-v2.html?grid=grid%3AXZAG%3AKOEI")
            page.wait_for_selector("#newsGroups")
            assert page.locator("#nd-latest").inner_text()==str(len(recent["items"]))
            assert page.locator("#nd-total").inner_text()==f"{recent['totalStored']:,}"
            assert page.locator("#nd-verified").inner_text()==f"{quality['identityTiers']['issuer_verified']:,}"
            assert page.locator(".sw2-nav a").count()==32
            assert page.locator(".sw2-nav a[href='aviation-v2.html']").count()==1
            assert page.locator(".sw2-nav a[href='road-rail-v2.html']").count()==1
            assert page.locator(".sw2-nav a[href='medicine-v2.html']").count()==1
            assert page.locator(".sw2-nav a[aria-current=page]").get_attribute("href")=="news-desk-v2.html"
            if width==375:
                page.locator(".sw2-menu").click()
                assert page.locator("#sw2-drawer a").count()==32
                assert page.locator("#sw2-drawer a[href='aviation-v2.html']").count()==1
                assert page.locator("#sw2-drawer a[href='road-rail-v2.html']").count()==1
                assert page.locator("#sw2-drawer a[href='medicine-v2.html']").count()==1
                page.locator(".sw2-menu").click()
            page.screenshot(path=str(OUT/f"batch4-news-desk-firstfold-{width}.png"))
            page.locator("#relevance").select_option("all")
            assert f"{len(recent['items'])} available" in page.locator("#newsCount").inner_text()
            page.locator("#newsScope").click()
            page.wait_for_function("document.querySelector('#newsScope').getAttribute('aria-pressed')==='true'")
            assert f"{len(archive['items'])} available" in page.locator("#newsCount").inner_text()
            page.locator("#relevance").select_option("strong")
            allowed={r["id"]:r for r in archive["items"] if r.get("match")=="issuer_code" and r.get("sourceIssuer") and r.get("regulatory") is True and r.get("relevance")=="strong"}
            displayed=page.locator("#newsGroups .news-item")
            assert displayed.count()>0
            for item in displayed.all():
                rid=item.get_attribute("data-record-id")
                assert rid in allowed and item.get_attribute("data-evidence")=="strong",rid
                source=allowed[rid]
                assert " ".join(item.locator(".news-item-title").inner_text().removesuffix(" ↗").split())==" ".join((source.get("headline") or source.get("english")).split()),rid
                assert item.locator(".news-item-title a").get_attribute("href")==source["url"],rid
            page.locator("#q").fill("no-such-headline-xyz")
            assert "No articles" in page.locator("#newsGroups").inner_text()
            page.locator("#q").fill("")
            page.locator("#relevance").select_option("all")
            page.locator("#d1Ticker").fill("NOVO-B.CO")
            page.locator("#d1Search").click()
            page.wait_for_function("document.querySelector('#d1Results').textContent.includes('Cloud archive search unavailable')")
            page.locator("#archiveMonth option").nth(1).wait_for(state="attached")
            month=page.locator("#archiveMonth option").nth(1).get_attribute("value")
            page.locator("#archiveMonth").select_option(month)
            page.locator("#loadArchive").click()
            page.wait_for_selector("#archivedResults .news-item")
            sel=page.get_by_role("combobox",name="Grid company",exact=True)
            assert sel.input_value()=="grid:XZAG:KOEI"
            assert "Port of Rijeka" in page.locator("#grid-issuer-news").inner_text()
            page.locator("#catalystPanel summary").click()
            page.wait_for_selector("#catalystEvidence select")
            assert page.locator("#newsGroups .nd-result-list").get_attribute("tabindex")=="0"
            assert page.locator("#newsGroups > .sw-v48-pager").count()==1
            assert page.locator("#newsGroups .nd-result-list").evaluate("(e)=>getComputedStyle(e).overflowY")== "auto"
            assert page.evaluate("document.documentElement.scrollWidth <= innerWidth+1")
            assert not errors,errors
            page.evaluate("scrollTo(0,0)")
            page.screenshot(path=str(OUT/f"batch4-news-desk-{width}.png"),full_page=True)
            page.close()
        browser.close()
finally:
    server.shutdown();server.server_close()
