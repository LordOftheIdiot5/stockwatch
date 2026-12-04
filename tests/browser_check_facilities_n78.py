import functools,http.server,threading,json
from pathlib import Path
from playwright.sync_api import sync_playwright
ROOT=Path(__file__).resolve().parents[1]
OUT=ROOT/"visual-audit"/"facilities-n78"
def main():
 OUT.mkdir(parents=True,exist_ok=True)
 s=http.server.ThreadingHTTPServer(("127.0.0.1",0),functools.partial(http.server.SimpleHTTPRequestHandler,directory=str(ROOT)))
 threading.Thread(target=s.serve_forever,daemon=True).start()
 base=f"http://127.0.0.1:{s.server_port}/"
 try:
  with sync_playwright() as p:
   b=p.chromium.launch(headless=True,args=["--no-sandbox"])
   for width in (320,390,768,1024,1440,1920):
    for theme in ("dark","light"):
     c=b.new_context(viewport={"width":width,"height":920},reduced_motion="reduce")
     c.add_init_script("if (!localStorage.getItem('stockwatch-theme')) localStorage.setItem('stockwatch-theme',"+json.dumps(theme)+")")
     page=c.new_page();errors=[];page.on("pageerror",lambda e:errors.append(str(e)))
     page.goto(base+"materials.html");page.locator("#mf-body tr").first.wait_for()
     assert page.locator("#mf-summary strong").all_text_contents()==["849","1,289","61"]
     assert page.locator("#mf-body tr").count()==49
     assert "Nevada" in page.locator("#mf-body tr").first.inner_text()
     page.locator("#mf-group").select_option("commodity")
     assert page.locator("#mf-body tr").count()==61
     page.locator("#mf-filter").fill("copper")
     assert page.locator("#mf-body tr").count()==1
     assert page.locator("#mf-body td").all_text_contents()==["Copper","90"]
     page.locator("#mf-filter").fill("")
     page.locator("#mf-group").select_option("status")
     assert "Assumed active" in page.locator("#mf-body").inner_text()
     assert "not additive" in page.locator("#mf-status").inner_text()
     assert page.evaluate("document.documentElement.scrollWidth<=innerWidth+3")
     if width in (390,1440):
      page.locator("#facility-explorer").scroll_into_view_if_needed()
      page.screenshot(path=str(OUT/f"facilities-{width}-{theme}.png"),animations="disabled")
     assert not errors,errors
     c.close()
   page=b.new_page();page.route("**/data/mineral-facility-summary-n78.json*",lambda route:route.abort())
   page.goto(base+"materials.html");page.get_by_text("Reviewed facility snapshot unavailable",exact=False).wait_for()
   assert page.locator("#mf-body tr").count()==0
   b.close()
 finally:s.shutdown();s.server_close()
 print("N78_FACILITY_BROWSER "+json.dumps({"views":12,"distinctIds":849,"sourceRows":1289,"failureFallback":True}))
if __name__=="__main__":main()
