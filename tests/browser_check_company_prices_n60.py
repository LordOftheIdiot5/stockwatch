"""Browser fixture for exact-listing company source links; no external quote ingestion."""
import http.server, threading, functools, pathlib, urllib.parse
from playwright.sync_api import sync_playwright
ROOT=pathlib.Path(__file__).resolve().parents[1]
OUT=ROOT/"visual-audit"/"n58"
OUT.mkdir(parents=True,exist_ok=True)
class Handler(http.server.SimpleHTTPRequestHandler):
    def log_message(self,*args): pass
with http.server.ThreadingHTTPServer(("127.0.0.1",0),functools.partial(Handler,directory=str(ROOT))) as server:
    threading.Thread(target=server.serve_forever,daemon=True).start()
    base="http://127.0.0.1:"+str(server.server_port)+"/"
    with sync_playwright() as p:
        browser=p.chromium.launch()
        for width in (1440,390):
            page=browser.new_page(viewport={"width":width,"height":900})
            page.route("https://stockwatch-nasdaq-display.gauchovidar.workers.dev/**",lambda route:route.fulfill(status=200,content_type="text/html",body="<html><body>Source display fixture — no real price</body></html>"))
            for ident in ("grid:XETR:ENR","ref:XLON:BP/"):
                page.goto(base+"company.html?ticker="+urllib.parse.quote(ident,safe=""),wait_until="domcontentloaded")
                panel=page.locator(".sw-company-delayed")
                try:
                    panel.wait_for(timeout=20000)
                except Exception:
                    print("PROFILE",ident,page.locator("#v4app").inner_text()[:1000])
                    raise
                assert panel.locator("iframe").count()==0
                page.wait_for_function("document.querySelector('.sw-company-research')?.dataset.sw113Ready==='true'",timeout=20000)
                actions=page.locator(".sw113-research-action")
                assert actions.count()==4
                actual=page.locator("#stockDetail").get_attribute("data-current-ticker")
                assert actual==ident,(actual,ident)
                assert {urllib.parse.parse_qs(urllib.parse.urlparse(u).query).get("ticker",urllib.parse.parse_qs(urllib.parse.urlparse(u).query).get("q"))[0] for u in actions.evaluate_all("(els)=>els.map(e=>e.getAttribute('href'))")}=={ident}
                assert "Price & activity" in page.locator(".sw110c-hint").inner_text()
                panel.get_by_role("button",name="Load source price").click()
                frame=panel.locator("iframe")
                assert frame.get_attribute("sandbox")==""
                for source in ("cboe","lseg","tradecho","euronext","aquis",""):
                    panel.locator("select").select_option(source)
                    u=urllib.parse.urlparse(frame.get_attribute("src"))
                    assert u.hostname=="stockwatch-nasdaq-display.gauchovidar.workers.dev"
                    assert u.path=="/"+source
                    assert urllib.parse.parse_qs(u.query)=={"listing":[ident]}
                assert page.evaluate("document.documentElement.scrollWidth <= innerWidth+1")
                page.screenshot(path=str(OUT/("company-delayed-"+str(width)+"-"+ident.replace(":","-").replace("/","")+".png")),full_page=True)
            page.close()
        browser.close()
    server.shutdown()
