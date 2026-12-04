"""N58b: source display tab stays in the terminal shell; deterministic mock only."""
import functools,http.server,json,threading
from datetime import datetime,timezone
from pathlib import Path
from playwright.sync_api import sync_playwright
ROOT=Path(__file__).resolve().parents[1]
OUT=Path("visual-audit/n58")
BASE="https://stockwatch-nasdaq-display.gauchovidar.workers.dev"
def main():
    OUT.mkdir(parents=True,exist_ok=True)
    server=http.server.ThreadingHTTPServer(("127.0.0.1",0),functools.partial(http.server.SimpleHTTPRequestHandler,directory=str(ROOT)))
    threading.Thread(target=server.serve_forever,daemon=True).start()
    try:
        with sync_playwright() as p:
            browser=p.chromium.launch(headless=True,args=["--no-sandbox"])
            try:
                for width in (1440,390):
                    page=browser.new_page(viewport={"width":width,"height":900})
                    failures=[];requests=[];state={"fail":False}
                    page.on("pageerror",lambda e:failures.append(str(e)))
                    def fixture(route):
                        url=route.request.url;requests.append(url)
                        if url==BASE+"/coverage-summary-v2":
                            if state["fail"]:route.fulfill(status=503,body="Fixture unavailable",headers={"access-control-allow-origin":"*"});return
                            route.fulfill(json={"schemaVersion":2,"cohort":"expanded-research","universe":521,"covered":447,"baseline":152,"additional":295,"remaining":74,"original":{"universe":500,"covered":447,"remaining":53},"expansion":{"listings":21,"covered":0,"remaining":21},"checkedAt":datetime.now(timezone.utc).isoformat()},headers={"access-control-allow-origin":"*"});return
                        route.fulfill(content_type="text/html",body="<html><body><h1>Test fixture — not market data</h1><p>"+url+"</p></body></html>")
                    page.route(BASE+"/**",fixture)
                    url=f"http://127.0.0.1:{server.server_port}/terminal.html?research=prices"
                    page.goto(url,wait_until="domcontentloaded")
                    page.locator("#labDelayedCoverage").wait_for()
                    page.wait_for_function("document.querySelector('#labDelayedCoverage').textContent.includes('447 / 521')")
                    assert page.locator("#labDelayedFrame").get_attribute("sandbox")==""
                    assert page.locator("#labDelayedFrame").get_attribute("src")==BASE+"/coverage-expanded"
                    page.frame_locator("#labDelayedFrame").locator("h1").wait_for()
                    for value in ("cboe","aquis","euronext",""):
                        page.locator("#labDelayedSource").select_option(value)
                        assert page.locator("#labDelayedFrame").get_attribute("src")==BASE+"/"+value
                        assert page.locator("#labDelayedDirect").get_attribute("href")==BASE+"/"+value
                        assert page.url==url
                    assert page.locator(".sw-side").count()==1
                    state["fail"]=True
                    page.locator("#labDelayedReload").click()
                    page.wait_for_function("document.querySelector('#labDelayedCoverage').textContent.startsWith('Warning:')")
                    assert "447 / 521" not in page.locator("#labDelayedCoverage").inner_text()
                    page.locator("#labDelayedFrame").scroll_into_view_if_needed()
                    page.screenshot(path=str(OUT/f"delayed-prices-{width}-fixture.png"))
                    page.locator("[data-lab-tab='0']").click()
                    page.locator("#labHeat .sw-lab-tiles a").first.wait_for()
                    assert page.locator("#labDelayedFrame").count()==0
                    assert page.evaluate("document.documentElement.scrollWidth<=innerWidth+4")
                    assert not failures,failures
                    assert all(x in [BASE+"/coverage-summary-v2",BASE+"/coverage-expanded",BASE+"/cboe",BASE+"/aquis",BASE+"/euronext",BASE+"/"] for x in requests)
                    print("PASS N58b source view",width,"fixture, sidebar, fallback warning, heatmap navigation")
                    page.close()
            finally:browser.close()
    finally:server.shutdown();server.server_close()
if __name__=="__main__":main()
