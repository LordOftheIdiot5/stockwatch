"""Static first paint + independent per-feed outage recovery."""
import functools,http.server,threading,json
from pathlib import Path
from playwright.sync_api import sync_playwright
ROOT=Path(__file__).resolve().parents[1]
def main():
 server=http.server.ThreadingHTTPServer(("127.0.0.1",0),functools.partial(http.server.SimpleHTTPRequestHandler,directory=str(ROOT)))
 threading.Thread(target=server.serve_forever,daemon=True).start()
 results=[]
 try:
  with sync_playwright() as p:
   browser=p.chromium.launch(headless=True)
   for width in (320,390,768,1440,1920):
    page=browser.new_page(viewport={"width":width,"height":900},java_script_enabled=False)
    page.goto(f"http://127.0.0.1:{server.server_port}/workspace.html",wait_until="domcontentloaded")
    cards=page.locator("#globalIndexData [data-q03-key]")
    assert cards.count()==3
    for card in cards.all():
     assert "2026-12-04" in card.inner_text() and "Embedded closing snapshot" in card.inner_text()
     assert card.locator("a").count()==2
    assert page.evaluate("document.documentElement.scrollWidth<=innerWidth+2")
    results.append({"width":width,"staticCards":cards.count(),"js":False})
    page.close()
   for theme in ("light","dark"):
    page=browser.new_page(viewport={"width":1440,"height":900})
    page.add_init_script("localStorage.setItem('stockwatch-theme',"+json.dumps(theme)+")")
    for path in ("global-indices-v1.json","global-index-tpex.json","global-index-formosa.json"):
     page.route("**/data/"+path,lambda route:route.fulfill(status=503,content_type="text/plain",body="test outage"))
    page.goto(f"http://127.0.0.1:{server.server_port}/workspace.html",wait_until="domcontentloaded")
    page.wait_for_function("document.querySelectorAll('#globalIndexData small').length===3 && [...document.querySelectorAll('#globalIndexData small')].every(e=>e.textContent.includes('refresh unavailable'))")
    assert page.locator("#globalIndexData [data-q03-key]").count()==3
    assert page.locator("#globalIndexData").inner_text().count("2026-12-04")==3
    assert page.evaluate("document.documentElement.scrollWidth<=innerWidth+2")
    results.append({"theme":theme,"retained":3,"forcedOutage":True})
    page.close()
   browser.close()
 finally:server.shutdown();server.server_close()
 print("Q03_FIRST_PAINT "+json.dumps(results),flush=True)
if __name__=="__main__":main()
