"""Batch 3: disclosed short records, no implied zero, filters, source isolation."""
import functools,http.server,json,threading
from pathlib import Path
from playwright.sync_api import sync_playwright
ROOT=Path(__file__).resolve().parents[1]
OUT=ROOT/"workspace-previews";OUT.mkdir(exist_ok=True)
watch=json.loads((ROOT/"watchlist.json").read_text())["tickers"]
ids={r["ticker"] for r in watch}
signals=json.loads((ROOT/"data/signals.json").read_text())
rows=[r for r in signals["companies"] if r["ticker"] in ids and isinstance(r.get("short",{}).get("percent"),(int,float))]
# Directory listings come from data/open-data.json, once a day. Fixed rows here, so the check does not
# depend on when the job last ran. The last one is already followed and must not be shown twice.
extra=[{"listingId":"registry:XOSL:BBG00P35HCT3","name":"NORBIT ASA","isin":"NO0010856511","percent":1.39,"previous":1.4,"date":"2026-12-04","holders":2,"largest":"FUND","largestPercent":0.8,"largestDate":"2026-05-19"},
       {"listingId":"registry:XOSL:BBG000GZMBS5","name":"ENDUR ASA","isin":"NO0012555459","percent":0.51,"previous":None,"date":"2026-10-14","holders":1,"largest":"FUND","largestPercent":0.51,"largestDate":"2026-10-14"}]
opendata=json.dumps({"sources":[{"id":"finanstilsynet","lastSuccessAt":"2026-12-24T11:56:00Z"}],
    "publicShorts":{"matchedByVerifiedIsin":extra+[{**extra[0],"listingId":rows[0]["ticker"],"isin":"NO0000000000"}]}})
rows+=[{"ticker":x["listingId"],"short":x} for x in extra]
positive=[r for r in rows if r["short"]["percent"]>0]
zero=[r for r in rows if r["short"]["percent"]==0]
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
            page.route("**/data/open-data.json",lambda r:r.fulfill(content_type="application/json",body=opendata))
            page.goto(base+"shorts-v2.html")
            page.wait_for_selector("#sh-rows [data-ticker]")
            assert page.locator("#sh-count").inner_text()==str(len(rows))
            assert page.locator("#sh-positive").inner_text()==str(len(positive))
            assert page.locator("#sh-rows [data-ticker]").count()==len(rows)
            assert page.locator("#sh-high").inner_text()==f"{max(r['short']['percent'] for r in rows):.2f}%"
            links=page.locator(".sw2-nav a").count();assert links>=29,links
            assert page.locator(".sw2-nav a[aria-current=page]").get_attribute("href")=="shorts-v2.html"
            norbit=page.locator('#sh-rows [data-ticker="registry:XOSL:BBG00P35HCT3"]')
            assert "2026-05-19" in norbit.inner_text() and "2026-12-04" in norbit.inner_text()
            assert norbit.locator("a").get_attribute("href")=="company-preview.html?id=registry%3AXOSL%3ABBG00P35HCT3"
            assert "0.5% of the share capital or more are public" in page.locator("main").inner_text()
            assert "2 from the company directory, read once a day (last 2026-12-24)" in page.locator("#sh-status").inner_text()
            if width==375:
                page.locator(".sw2-menu").click()
                assert page.locator("#sw2-drawer").is_visible()
                assert page.locator("#sw2-drawer a").count()==links
                page.locator(".sw2-menu").click()
            else:
                assert page.locator(".sw2-side").is_visible()
            page.screenshot(path=str(OUT/f"batch3-shorts-firstfold-{width}.png"))
            page.locator("#sh-state").select_option("zero")
            assert page.locator("#sh-rows [data-ticker]").count()==len(zero)
            page.locator("#sh-state").select_option("positive")
            assert page.locator("#sh-rows [data-ticker]").count()==len(positive)
            page.locator("#sh-sort").select_option("change")
            increases=[r for r in positive if isinstance(r["short"].get("previous"),(int,float))]
            greatest=max(increases,key=lambda r:r["short"]["percent"]-r["short"]["previous"])
            assert page.locator("#sh-rows [data-ticker]").first.get_attribute("data-ticker")==greatest["ticker"]
            page.locator("#sh-clear").click()
            page.locator("#sh-query").fill(rows[0]["ticker"])
            assert page.locator("#sh-rows [data-ticker]").count()==1
            assert page.locator("#sh-rows a").get_attribute("href")=="company-preview.html?id="+rows[0]["ticker"]
            page.locator("#sh-query").fill("no-such-listing-xyz")
            assert page.locator("#sh-rows [data-ticker]").count()==0
            assert "No matching" in page.locator("#sh-rows").inner_text()
            page.locator("#sh-clear").click()
            assert page.evaluate("document.documentElement.scrollWidth <= innerWidth+1")
            assert not errors,errors
            page.evaluate("scrollTo(0,0)")
            page.screenshot(path=str(OUT/f"batch3-shorts-{width}.png"),full_page=True)
            page.close()
        fail=browser.new_page(viewport={"width":375,"height":900})
        fail.route("**/*",lambda r:r.abort() if r.request.url.endswith("data/signals.json") or not r.request.url.startswith(base) else r.continue_())
        fail.goto(base+"shorts-v2.html")
        fail.wait_for_function("document.querySelector('#sh-status').textContent.includes('unavailable')")
        assert fail.locator("#sh-count").inner_text()=="—"
        assert fail.locator("#sh-rows [data-ticker]").count()==0
        assert "Finanstilsynet requests" in fail.locator("#sh-source").inner_text()
        fail.close();browser.close()
finally:
    server.shutdown();server.server_close()
