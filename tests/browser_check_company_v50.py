"""Real company-page browser checks, including permitted history fixture in memory only."""
import functools,http.server,threading,json
from pathlib import Path
from playwright.sync_api import sync_playwright
ROOT=Path(__file__).resolve().parents[1]
server=http.server.ThreadingHTTPServer(("127.0.0.1",0),functools.partial(http.server.SimpleHTTPRequestHandler,directory=str(ROOT)))
threading.Thread(target=server.serve_forever,daemon=True).start()
base=f"http://127.0.0.1:{server.server_port}/"
out=ROOT/"workspace-previews";out.mkdir(exist_ok=True)
try:
    with sync_playwright() as p:
        browser=p.chromium.launch()
        for width,height in [(1440,1000),(390,844)]:
            page=browser.new_page(viewport={"width":width,"height":height},reduced_motion="reduce")
            page.route("**/*",lambda r:r.continue_() if r.request.url.startswith(base) else r.abort())
            errors=[];page.on("pageerror",lambda e:errors.append(str(e)))
            preview=base+"company-preview.html"
            page.goto(preview+"?id=registry%3AXOSL%3ABBG000QBN055")
            page.locator("#cp-price-detail").wait_for(timeout=10000)
            notice=page.locator("#cp-price-detail")
            assert "14 Dec 2026" in notice.inner_text() and "15 Dec 2026" in notice.inner_text()
            assert notice.locator("a").get_attribute("href")=="https://newsweb.oslobors.no/message/688789"
            assert "Delisted" in page.locator("#cp-lede").inner_text()
            page.goto(preview+"?id=unlisted%3A1x")
            page.locator("#cp-price-detail").wait_for()
            assert "Unlisted" in page.locator("#cp-lede").inner_text()
            page.goto(preview+"?id=INVE-B.ST")
            page.locator("a[aria-current=page][href^='?id=']").wait_for()
            nav=page.locator("nav[aria-label='Company tools']")
            assert "Class B" in nav.inner_text() and "Class A" in nav.inner_text()
            assert "registry:" not in nav.inner_text()
            assert page.evaluate("document.documentElement.scrollWidth<=innerWidth+2")
            nav.get_by_text("Class A",exact=False).click()
            page.locator("a[aria-current=page][href^='?id=registry']").wait_for()
            assert "Class A" in page.locator("#cp-lede").inner_text()
            for security,expected in [("XCSE:CARL%20B","Class B"),("XSTO:SEB%20C","Class C"),("XHEL:STERV","Class R")]:
                page.goto(preview+"?id=ref:"+security)
                selected=page.locator("nav[aria-label='Company tools'] a[aria-current=page]")
                selected.wait_for(timeout=7000)
                assert expected in selected.inner_text(),selected.inner_text()
            page.goto(preview)
            page.wait_for_function("document.querySelector('#cp-lede').textContent.includes('1 delisted')")
            page.goto(base+"company.html?ticker=NOVO-B.CO")
            page.locator("[data-company-tab=financials]").click()
            page.locator(".sw50-statement").wait_for(state="visible")
            assert "Q3 2026" in page.locator(".sw50-filing").first.inner_text()
            assert "Reported operating margin" in page.locator(".sw50-ratios").inner_text()
            assert "Adjusted operating margin" in page.locator(".sw50-ratios").inner_text()
            assert "DKK" in page.locator(".sw50-statement").inner_text()
            assert page.locator("[data-company-section=events]").count()==1
            assert page.locator("#individualChart").count()==1
            page.locator("[data-company-tab=financials]").click()
            page.screenshot(path=str(out/f"v50-financials-{width}.png"))
            page.goto(base+"company.html?ticker=SALM.OL")
            page.locator(".sw50-coverage").wait_for()
            page.locator("[data-company-tab=financials]").click()
            assert "No verified numeric statements" in page.locator("[data-company-section=financials]").inner_text()
            assert "does not mean" in page.locator("[data-company-section=events]").inner_text()
            page.wait_for_function("!document.querySelector('#companyHistorySource').innerText.includes('Checking')")
            page.evaluate("scrollTo(0,0)")
            page.screenshot(path=str(out/f"v50-nohistory-{width}.png"))
            fixture={"ticker":"SALM.OL","currency":"NOK","adjusted":False,"source":"ISOLATED TEST FIXTURE","sourceUrl":"https://example.com/test","licenseReference":"https://example.com/test-license","redistributionPermitted":True,"bars":[{"date":f"2026-10-{i:02d}","close":100+i,"open":99+i,"high":101+i,"low":98+i,"volume":1000+i} for i in range(1,26)]}
            # Serve a matching coverage record and history exclusively in this isolated browser.
            path="data/licensed-reference-history/"+"1"*32+".json"
            fixture.update(listingId="SALM.OL",priceType="end_of_day",publicDisplayPermitted=True)
            record={k:v for k,v in fixture.items() if k!="bars"}
            record["historyPath"]=path
            page.route("**/data/licensed-price-coverage.json*",lambda route:route.fulfill(json={"records":[record]}))
            page.route("**/"+path+"*",lambda route:route.fulfill(json=fixture))
            page.reload()
            page.locator("[data-company-tab=chart]").click()
            page.locator("#individualChart [data-candle]").first.wait_for(timeout=9000)
            assert page.locator("#individualChart [data-candle]").count()==25
            assert "ISOLATED TEST FIXTURE" in page.locator("#companyHistorySource").inner_text()
            page.locator("#individualChart [data-act=rsi]").click()
            assert page.locator("#individualChart .sw49-rsi svg").is_visible()
            page.locator("#individualChart").scroll_into_view_if_needed()
            page.screenshot(path=str(out/f"v50-fixture-{width}.png"))
            assert page.evaluate("document.documentElement.scrollWidth<=innerWidth+2"),width
            record["publicDisplayPermitted"]=False
            page.reload()
            page.wait_for_function("document.querySelector('#companyHistorySource').textContent.includes('not connected')")
            assert page.locator("#individualChart [data-candle]").count()==0
            assert not errors,errors
            page.close()
        browser.close()
finally:
    server.shutdown()
