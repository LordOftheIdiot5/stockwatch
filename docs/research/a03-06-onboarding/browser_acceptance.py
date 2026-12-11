"""Actual page consumers using the verified A02 scratch projection; no public file mutation."""
import functools, hashlib, http.server, json, subprocess, threading
from pathlib import Path
from playwright.sync_api import sync_playwright
ROOT=Path(__file__).resolve().parents[3]
DIR=Path(__file__).resolve().parent
OUT=ROOT/"visual-audit"/"a0306-onboarding"
OUT.mkdir(parents=True,exist_ok=True)
b=json.loads(subprocess.check_output(["node",str(DIR/"verify-fixture.cjs"),str(DIR/"scratch-fixture.json")],text=True))
scoped=json.loads(subprocess.check_output(["node",str(DIR/"verify-scoped.cjs"),str(DIR/"a03-revision-snapshots.json")],text=True))
listing=json.loads((ROOT/"data/listing-coverage-v1.json").read_text())
grid=json.loads((ROOT/"data/grid-listing-expansion-v1.json").read_text())
assert len({r["id"] for r in listing["records"]+grid["records"]})==521
assert not ({r["id"] for r in b["delta"]["listings"]}&{r["id"] for r in listing["records"]+grid["records"]})
class Handler(http.server.SimpleHTTPRequestHandler):
    def do_GET(self):
        if self.path in ("/__a0306_verified_scratch","/__a0308_verified_scoped"):
            body=json.dumps(b if self.path=="/__a0306_verified_scratch" else scoped).encode()
            self.send_response(200);self.send_header("Content-Type","application/json");self.send_header("Cache-Control","no-store");self.send_header("Content-Length",str(len(body)));self.end_headers();self.wfile.write(body);return
        super().do_GET()
server=http.server.ThreadingHTTPServer(("127.0.0.1",0),functools.partial(Handler,directory=str(ROOT)))
threading.Thread(target=server.serve_forever,daemon=True).start()
base=f"http://127.0.0.1:{server.server_port}/"
from urllib.parse import quote
cases=[]
try:
    with sync_playwright() as p:
        browser=p.chromium.launch()
        for width in (1440,390):
            for theme in ("dark","light"):
                page=browser.new_page(viewport={"width":width,"height":1000},color_scheme=theme,reduced_motion="reduce")
                page.route("**/*",lambda r:r.continue_() if r.request.url.startswith(base) else r.abort())
                page.route("**/data/grid-listing-expansion-v1.json",lambda r:r.fulfill(json={**grid,"records":grid["records"]+b["delta"]["listings"]}))
                page.route("**/data/company-registry-unlisted-v1.json",lambda r:r.fulfill(json={"records":b["delta"]["unlisted"]}))
                errors=[];page.on("pageerror",lambda e:errors.append(str(e)))
                for r in b["delta"]["listings"]+b["delta"]["unlisted"]:
                    page.goto(base+"search-v2.html?q="+quote(r["id"]))
                    page.locator("#sr-results a[href='company-preview.html?id="+quote(r["id"],safe="")+"']").wait_for()
                    page.locator("#sr-results a[href='company-preview.html?id="+quote(r["id"],safe="")+"']").click()
                    page.wait_for_function("name=>document.getElementById('cp-title').textContent.toLowerCase()===name.toLowerCase()",arg=r["name"])
                    assert "fictional" in page.locator("#cp-title").inner_text().lower()
                    assert page.locator(".cp-capability-list [data-capability]").count()==13
                    assert "Registry classification loaded" in page.locator("[data-capability=sector]").inner_text()
                    if r.get("kind")=="unlisted":
                        for key in ("price","historical_prices","corporate_actions","earnings_dividends"):
                            assert "Not applicable" in page.locator(f"[data-capability={key}]").inner_text()
                    else:
                        assert "Unavailable" in page.locator("[data-capability=price]").inner_text()
                        assert "Not applicable" not in page.locator("[data-capability=historical_prices]").inner_text()
                    if r.get("kind")=="unlisted":assert "unlisted entity" in page.locator("#cp-view").inner_text()
                    else:assert "No dated market price available" in page.locator("#cp-view").inner_text()
                page.goto(base+"aviation-v2.html")
                page.wait_for_function("document.getElementById('sp-count').textContent !== '–'")
                assert page.locator("#sp-coverage").is_visible()
                page.goto(base+"medicine-v2.html")
                page.locator("#sp-list tbody tr").first.wait_for()
                page.locator("#sp-search").fill(b["delta"]["listings"][0]["name"])
                page.locator("#sp-list tbody tr").first.wait_for()
                assert page.locator("#sp-list tbody tr").count()>=2
                page.goto(base+"unlisted-v2.html?q="+quote(b["delta"]["unlisted"][0]["name"]))
                page.get_by_role("heading", name=b["delta"]["unlisted"][0]["name"], exact=True, level=3).wait_for()
                page.goto(base+"stocks-v2.html?q="+quote(b["delta"]["listings"][0]["id"]))
                page.locator("#st-rows").get_by_text("Unavailable",exact=True).wait_for()
                page.goto(base+"directory-v2.html?q="+quote(b["delta"]["listings"][0]["symbol"]))
                page.wait_for_function("document.getElementById('dir-matches').textContent.includes('0 matching records')")
                assert "No matching reference records" in page.locator("#dir-rows").inner_text()
                page.goto(base+"docs/research/a03-06-onboarding/operator.html")
                page.get_by_text("Verified A02 scratch generation",exact=False).wait_for()
                page.locator("#on-query").fill(b["delta"]["listings"][0]["id"])
                page.get_by_role("button",name="Resolve identity").click()
                assert page.locator("#on-tasks tr").count()==13
                assert "rights revoked" in page.locator("#on-tasks").inner_text()
                assert "retained review ready" in page.locator("#on-tasks").inner_text()
                assert "Existing queue review cycles: 2" in page.locator("#on-cycle").inner_text()
                assert page.locator("#on-approve").is_disabled()
                assert page.evaluate("document.documentElement.scrollWidth <= innerWidth+1")
                page.locator("#on-stages").wait_for(state="visible")
                for i in range(3):
                    page.locator("#on-stage").select_option(str(i))
                    assert f"Generation {i+3}" in page.locator("#on-stage-status").inner_text()
                    assert page.locator("#on-stage-rows tr").count()==13
                    assert "26 canonical work groups" in page.locator("#on-group-status").inner_text()
                    assert f"{184 if i==2 else 0} retained metadata revisions" in page.locator("#on-revisions").inner_text()
                assert "151 changed coverage records" in page.locator("#on-stage-status").inner_text()
                assert "rights revoked" in page.locator("#on-stage-rows").inner_text()
                shot=OUT/f"operator-{width}-{theme}.png";page.screenshot(path=str(shot),full_page=True,animations="disabled")
                cases.append({"width":width,"theme":theme,"screenshot":shot.name,"sha256":hashlib.sha256(shot.read_bytes()).hexdigest()})
                assert not errors,errors
                page.close()
        browser.close()
finally:
    server.shutdown();server.server_close()
(OUT/"receipt.json").write_text(json.dumps({"checkout":subprocess.check_output(["git","rev-parse","HEAD"],cwd=ROOT,text=True).strip(),"fixture":"4d809369d417eb29e48b5a1e63492b6e306f7bc5","scopedFixture":"3c05fc00bf729e9031491038273cb96f9075e461","signedStages":3,"cases":cases,"limitations":"Two retained cycles viewed, not run from UI; no real approval or provider, no instrument inferred."},indent=2)+"\n")
print("A03-06 scratch consumer browser: 4 theme/width cases, signed missing-price/cross-venue/unlisted fixture",flush=True)
