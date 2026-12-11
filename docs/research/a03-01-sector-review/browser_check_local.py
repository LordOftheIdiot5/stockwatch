"""A03 local browser acceptance. Run from isolated repo checkout; no provider calls.
Requires playwright + Chromium; pinned input blobs must be present locally.
Held-data screenshots remain local only; never commit them to public GitHub.
"""
import functools, http.server, json, subprocess, tempfile, threading
from pathlib import Path
from playwright.sync_api import sync_playwright
ROOT=Path(__file__).resolve().parents[3]
REVIEW="docs/research/a03-01-sector-review/"
INPUTS={
 "road":("e330255d6eaf4f62268dc1b681c4b2c26e71e4ac","docs/research/road-rail/norway-transport-baseline-2026-12-10.json"),
 "index":("5ec2d0eb66bf4ac1f1f4f8395cd76cc97ff1c370","docs/research/road-rail/cross-sector-review-index-2026-12-11.json"),
 "medicine":("8ca10eb921f584243f26c9bc9b93215a735b6de5","docs/research/a01-17-medicine-intelligence/dataset.json"),
}
def pinned(key):
    ref,path=INPUTS[key]
    return subprocess.check_output(["git","show",ref+":"+path],cwd=ROOT)
def check_width(page):
    assert page.evaluate("document.documentElement.scrollWidth <= innerWidth+1"),page.url
def main():
    receipts=[]
    with tempfile.TemporaryDirectory(prefix="a03-review-") as tmp:
        directory=Path(tmp); files={}
        for key in INPUTS:
            target=directory/(key+".json");target.write_bytes(pinned(key));files[key]=str(target)
        bad=directory/"invalid.json";bad.write_text('{"publicationAuthorized":true}')
        server=http.server.ThreadingHTTPServer(("127.0.0.1",0),functools.partial(http.server.SimpleHTTPRequestHandler,directory=str(ROOT)))
        threading.Thread(target=server.serve_forever,daemon=True).start()
        base=f"http://127.0.0.1:{server.server_port}/"
        try:
            with sync_playwright() as p:
                browser=p.chromium.launch()
                for width in (1440,1024,768,390,375,320):
                    page=browser.new_page(viewport={"width":width,"height":1000},reduced_motion="reduce")
                    page.route("**/*",lambda r:r.continue_() if r.request.url.startswith(base) else r.abort())
                    errors=[];page.on("pageerror",lambda e:errors.append(str(e)))
                    for route,keys in (("road-rail-v2.html",["road","index"]),("medicine-v2.html",["medicine","index"])):
                        response=page.goto(base+REVIEW+route)
                        assert response and response.status==200
                        page.locator("#content h2").first.wait_for()
                        assert page.locator("#status").inner_text().startswith("No research")
                        nav=page.locator(".sw2-nav")
                        assert nav.locator("a").count()==32
                        assert nav.locator("a[aria-current=page]").get_attribute("href")==REVIEW+route
                        if page.locator(".sw2-menu").is_visible():
                            page.locator(".sw2-menu").click()
                            assert page.locator("#sw2-drawer a").count()==32
                            page.locator(".sw2-menu").click()
                        check_width(page)
                        page.locator("#input").set_input_files([files[k] for k in keys])
                        page.wait_for_function("document.getElementById('status').textContent.startsWith('Local review inputs loaded')")
                        check_width(page)
                        if route.startswith("road"):
                            assert "145 usable observations" in page.locator("#content").inner_text()
                            page.get_by_label("Historical period (calendar years)").select_option("1")
                            check_width(page)
                            page.get_by_label("Historical period (calendar years)").select_option("all")
                            assert "Nykirke" in page.locator("#content").inner_text()
                            assert "13.6" in page.locator("#content").inner_text()
                            assert "Comparable year-on-year change" in page.locator("#content").inner_text()
                        else:
                            assert "Current prices eligible for display: 0" in page.locator("#content").inner_text()
                            assert "10 distinct projects · 12 retained source versions" in page.locator("#content").inner_text()
                            assert page.get_by_label("Strength",exact=True).count()==1
                            assert "Reimbursement listing" in page.locator("#content").inner_text()
                            assert page.get_by_text("Undated — not current",exact=True).count()==12
                            for listing in ("EUZ.DE","EKTA-B.ST","IBAB.BR","TRMED.OL"):
                                assert page.locator(f"a[href='company-preview.html?id={listing}']").count()==1
                            page.get_by_label("Product",exact=True).select_option("Wegovy")
                            check_width(page)
                        page.locator("#input").set_input_files(str(bad))
                        page.wait_for_function("document.getElementById('status').textContent.startsWith('Input rejected')")
                        assert "Inputs loaded: none" in page.locator("#content").inner_text()
                        page.locator("#clear").click()
                        assert "Review data cleared" in page.locator("#status").inner_text()
                        assert not errors,errors
                        receipts.append({"width":width,"route":route,"passed":True})
                    page.close()
                browser.close()
        finally:server.shutdown();server.server_close()
    print(json.dumps(receipts,indent=2))
if __name__=="__main__":main()
