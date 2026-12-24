"""Reference layout, real navigation and accessibility at six sizes, two themes."""
import functools,http.server,json,threading
from pathlib import Path
from playwright.sync_api import sync_playwright
ROOT=Path(__file__).resolve().parents[1]
OUT=ROOT/"visual-audit"/"materials-n76"
WIDTHS=(320,390,768,1024,1440,1920,2560)
def main():
    OUT.mkdir(parents=True,exist_ok=True)
    server=http.server.ThreadingHTTPServer(("127.0.0.1",0),functools.partial(http.server.SimpleHTTPRequestHandler,directory=str(ROOT)))
    threading.Thread(target=server.serve_forever,daemon=True).start()
    base=f"http://127.0.0.1:{server.server_port}/"
    try:
        with sync_playwright() as p:
            b=p.chromium.launch(headless=True,args=["--no-sandbox"])
            for width in WIDTHS:
                for theme in ("dark","light"):
                    ctx=b.new_context(viewport={"width":width,"height":920},reduced_motion="reduce")
                    ctx.add_init_script("if (!localStorage.getItem('stockwatch-theme')) localStorage.setItem('stockwatch-theme',"+json.dumps(theme)+")")
                    page=ctx.new_page();errors=[];page.on("pageerror",lambda e:errors.append(str(e)))
                    page.goto(base+"commodities.html",wait_until="domcontentloaded")
                    nav=page.locator('.sw-side a[href="materials-v2.html"]') if width>1050 else page.locator('.sw-mobile-drawer a[href="materials-v2.html"]')
                    if width<=1050:page.locator(".sw-mobile-more summary").click()
                    nav.wait_for(state="visible");nav.click()
                    page.wait_for_url("**/materials-v2.html")
                    page.wait_for_function("document.querySelector('#re-status').textContent.startsWith('Existing public source snapshots loaded')")
                    assert page.locator(".sw2-nav a[href='materials-v2.html'][aria-current='page']").count()==1
                    # Keep every classic feature and theme regression assertion below.
                    rollback=page.locator(".sw2-side-foot a[href='materials.html']")
                    assert rollback.count()>0
                    page.goto(base+"materials.html",wait_until="domcontentloaded")
                    assert page.locator("body").get_attribute("data-theme")==theme
                    assert page.locator(".sw-side a[href='materials-v2.html'][aria-current='page']").count()==1
                    assert page.locator(".sw-mobile-drawer a[href='materials-v2.html'][aria-current='page']").count()==1
                    assert page.locator(".mat-module h3").all_text_contents()==["Global mineral atlas","Individual mine profiles","Processing intelligence","Commodity trade"]
                    assert page.locator(".mat-thumb svg").count()==4
                    assert page.locator(".mat-thumb > span").all_text_contents()==["Illustration"]*4
                    assert "precise locations not yet verified" in page.locator("#sources").inner_text()
                    page.locator("#ga-body tr").first.wait_for()
                    assert page.locator("#rs-overview-geo-count").inner_text()=="2,125"
                    assert page.locator(".rs-overview-nav a[href='#atlas']").is_visible()
                    assert page.locator("#materials-overview-heading").bounding_box()["y"]<600
                    assert page.locator("#ga-points circle").count()==2121
                    assert page.locator("#ga-polygons path").count()==4
                    assert page.locator("#ga-body tr").count()==50
                    page.locator("#ga-kind").select_option("POLYGON")
                    assert page.locator("#ga-body tr").count()==4
                    page.locator("#ga-body button").first.click()
                    assert "Bolivian antimony belt" in page.locator("#ga-detail").inner_text()
                    assert "current operator/status not established" in page.locator("#ga-detail").inner_text()
                    page.locator("#ga-kind").select_option("all")
                    page.locator("#ga-mineral").select_option("Lithium")
                    assert page.locator("#ga-points circle").count()>0
                    assert page.locator("#ga-polygons path").count()==0
                    page.locator("#ga-reset").click()
                    assert page.locator("#ga-map").get_attribute("viewBox")=="0 0 900 388"
                    page.locator("#mf-body tr").first.wait_for()
                    assert page.locator("#mf-summary strong").first.inner_text()=="849"
                    page.locator("#gf-body tr").first.wait_for()
                    assert page.locator("#gf-summary strong").first.inner_text()=="1,518"
                    assert "1,768 source records" in page.locator("#gf-result").inner_text()
                    page.locator("#gf-commodity").select_option("Lithium")
                    assert "124 source records" in page.locator("#gf-result").inner_text()
                    page.locator("#gf-search").fill("ARG0049")
                    assert page.locator("#gf-body tr").count()>=1
                    page.locator("#gf-body button").first.click()
                    assert "Minera Exar" in page.locator("#gf-detail").inner_text()
                    assert "46.7%" in page.locator("#gf-detail").inner_text()
                    assert "Not reported" in page.locator("#gf-detail").inner_text()
                    assert "No direct mine ownership" in page.locator("#gf-detail").inner_text()
                    assert "-999" not in page.locator("#gf-detail").inner_text()
                    if width in (390,1440,2560):page.locator("#mines").screenshot(path=str(OUT/f"international-facilities-{width}-{theme}.png"))
                    page.locator("#gf-search").fill("")
                    page.locator("#gf-commodity").select_option("all")
                    assert page.evaluate("document.documentElement.scrollWidth<=innerWidth+3"),(width,theme,"overflow")
                    if width in (390,1440,2560):page.screenshot(path=str(OUT/f"materials-{width}-{theme}.png"),animations="disabled")
                    for anchor in ("atlas","mines","processing","trade"):
                        page.locator(f'.mat-module[href="#{anchor}"]').click()
                        assert page.evaluate("location.hash")=="#"+anchor
                        assert page.locator("#"+anchor).is_visible()
                    page.locator("#swTheme").click()
                    assert page.locator("body").get_attribute("data-theme")!=theme
                    page.reload(wait_until="domcontentloaded")
                    assert page.locator("body").get_attribute("data-theme")!=theme
                    assert not errors,errors
                    ctx.close()
            b.close()
    finally:server.shutdown();server.server_close()
    print("N76_MATERIALS_BROWSER "+json.dumps({"views":len(WIDTHS)*2,"themes":2,"widths":WIDTHS,"moduleLinks":4,"passed":True}))
if __name__=="__main__":main()
