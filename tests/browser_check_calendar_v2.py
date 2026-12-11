"""Batch 4 calendar: real empty snapshot plus isolated future-event test cases."""
import functools,http.server,json,threading
from datetime import datetime,timezone,timedelta
from pathlib import Path
from playwright.sync_api import sync_playwright
ROOT=Path(__file__).resolve().parents[1]
OUT=ROOT/"workspace-previews";OUT.mkdir(exist_ok=True)
events=json.loads((ROOT/"data/events.json").read_text())
latest=json.loads((ROOT/"data/news-latest.json").read_text())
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
            page.goto(base+"calendar-v2.html")
            page.wait_for_function("document.querySelector('#ca-count').textContent.includes('matching')")
            allowed={r["id"] for r in latest["items"] if r.get("type")=="disclosure" and r.get("match")=="issuer_code" and r.get("sourceIssuer") and r.get("regulatory") is True and r.get("relevance")=="strong"}
            assert set(page.locator("#ca-filings [data-record-id]").evaluate_all("(xs)=>xs.map(x=>x.dataset.recordId)"))<=allowed
            if not events["items"]:assert page.locator("#ca-total").inner_text()=="0"
            assert page.locator(".sw2-nav a").count()==32
            assert page.locator(".sw2-nav a[href='aviation-v2.html']").count()==1
            assert page.locator(".sw2-nav a[href='road-rail-v2.html']").count()==1
            assert page.locator(".sw2-nav a[href='medicine-v2.html']").count()==1
            assert page.locator(".sw2-nav a[aria-current=page]").get_attribute("href")=="calendar-v2.html"
            assert page.locator(".sw2-nav a[href='news-desk-v2.html']").count()==1
            if width==375:
                page.locator(".sw2-menu").click()
                assert page.locator("#sw2-drawer a").count()==32
                assert page.locator("#sw2-drawer a[href='aviation-v2.html']").count()==1
                assert page.locator("#sw2-drawer a[href='road-rail-v2.html']").count()==1
                assert page.locator("#sw2-drawer a[href='medicine-v2.html']").count()==1
                page.locator(".sw2-menu").click()
            assert page.evaluate("document.documentElement.scrollWidth <= innerWidth+1")
            page.screenshot(path=str(OUT/f"batch4-calendar-firstfold-{width}.png"))
            page.screenshot(path=str(OUT/f"batch4-calendar-{width}.png"),full_page=True)
            now=datetime.now(timezone.utc)
            future=(now+timedelta(days=14)).date().isoformat()
            past=(now-timedelta(days=14)).date().isoformat()
            def item(ticker,date,verification,url,kind):
                return {"ticker":ticker,"name":ticker,"date":date,"verification":verification,"sourceUrl":url,"type":kind,"sector":"Testing"}
            fixture={"generated":now.isoformat(),"items":[item("VERIFIED.OL",future,"verified","https://example.org/verified","earnings"),item("PROVISIONAL.OL",future,"provisional","https://example.org/provisional","dividend"),item("EXPIRED.OL",past,"verified","https://example.org/past","earnings"),item("BAD.OL",future,"verified","javascript:alert(1)","earnings")]}
            page.route("**/data/events.json*",lambda r:r.fulfill(status=200,content_type="application/json",body=json.dumps(fixture)))
            page.reload()
            page.wait_for_function("document.querySelector('#ca-total').textContent==='2'")
            assert page.locator("#ca-verified").inner_text()=="1"
            assert page.locator("#ca-provisional").inner_text()=="1"
            assert "EXPIRED" not in page.locator("#ca-events").inner_text()
            assert "BAD.OL" not in page.locator("#ca-events").inner_text()
            page.locator("#ca-evidence").select_option("verified")
            assert page.locator("#ca-events [data-event-date]").count()==1
            assert "VERIFIED.OL" in page.locator("#ca-events").inner_text()
            page.locator("#ca-evidence").select_option("all")
            page.locator("#ca-type").select_option("dividend")
            assert "PROVISIONAL.OL" in page.locator("#ca-events").inner_text()
            assert not errors,errors
            page.close()
        fail=browser.new_page(viewport={"width":375,"height":900})
        fail.route("**/*",lambda r:r.abort() if "data/events.json" in r.request.url or not r.request.url.startswith(base) else r.continue_())
        fail.goto(base+"calendar-v2.html")
        fail.wait_for_function("document.querySelector('#ca-status').textContent.includes('unavailable')")
        assert fail.locator("#ca-total").inner_text()=="—"
        assert fail.locator("#ca-events [data-event-date]").count()==0
        fail.close();browser.close()
finally:
    server.shutdown();server.server_close()
