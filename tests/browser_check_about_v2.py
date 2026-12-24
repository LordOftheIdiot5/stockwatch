"""Batch 4 platform guide: real links, navigation, evidence caveats and responsive layout."""
import functools,http.server,threading
from pathlib import Path
from urllib.parse import urlsplit
from playwright.sync_api import sync_playwright
ROOT=Path(__file__).resolve().parents[1]
OUT=ROOT/"workspace-previews";OUT.mkdir(exist_ok=True)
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
            response=page.goto(base+"about-v2.html")
            assert response.status==200
            assert page.locator(".sw2-nav a").count()==34
            assert page.locator(".sw2-nav a[href='aviation-v2.html']").count()==1
            assert page.locator(".sw2-nav a[href='road-rail-v2.html']").count()==1
            assert page.locator(".sw2-nav a[href='medicine-v2.html']").count()==1
            assert page.locator(".sw2-nav a[aria-current=page]").get_attribute("href")=="about-v2.html"
            assert page.locator(".sw2-main h1").count()==1
            assert page.locator("main .tile[href]").count()==12
            for href in page.locator("main a[href]").evaluate_all("(xs)=>xs.map(x=>x.getAttribute('href'))"):
                u=urlsplit(href)
                if not u.scheme and u.path:
                    target=ROOT/u.path/"index.html" if u.path.endswith("/") else ROOT/u.path
                    assert target.is_file(),href
            assert page.locator("main a[href='https://nordl.dev/']").count()>=1
            assert page.locator("main a[href='https://energy.nordl.dev/']").count()==1
            assert page.locator("main a[href='https://leivro.com/']").count()==1
            assert page.locator("main a[href='mailto:vidar@nordl.dev']").count()==1
            assert "does not establish a Bloomberg market-data licence" in page.locator("#openfigi-facilitator").inner_text()
            assert "not a live price chart" in page.locator(".art-caption").inner_text()
            assert page.locator(".sw2-preview a[href='welcome.html']").count()==1
            if width==375:
                page.locator(".sw2-menu").click()
                assert page.locator("#sw2-drawer a").count()==34
                assert page.locator("#sw2-drawer a[href='aviation-v2.html']").count()==1
                assert page.locator("#sw2-drawer a[href='road-rail-v2.html']").count()==1
                assert page.locator("#sw2-drawer a[href='medicine-v2.html']").count()==1
                assert page.locator("#sw2-drawer a[href='health-v2.html']").count()==1
                page.locator(".sw2-menu").click()
            assert page.evaluate("document.documentElement.scrollWidth <= innerWidth+1")
            assert not errors,errors
            page.screenshot(path=str(OUT/f"batch4-about-firstfold-{width}.png"))
            page.screenshot(path=str(OUT/f"batch4-about-{width}.png"),full_page=True)
            page.close()
        browser.close()
finally:
    server.shutdown();server.server_close()
