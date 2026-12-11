"""Prepared for subsequent release only; exact 60 observations, existing 47 retained."""
import functools,hashlib,http.server,json,subprocess,tempfile,threading
from pathlib import Path
from playwright.sync_api import sync_playwright
ROOT=Path(__file__).resolve().parents[1]
OUT=ROOT/"visual-audit"/"a0310-rail"
OUT.mkdir(parents=True,exist_ok=True)
def blob(raw):return hashlib.sha1(b"blob "+str(len(raw)).encode()+b"\0"+raw).hexdigest()
raw=(ROOT/"data/commercial-evidence-a0310-rail.json").read_bytes()
assert blob(raw)=="124fc6b42d592bd1ab45856cdbac5f50e2c6e654"
assert blob((ROOT/"data/commercial-evidence-a0307.json").read_bytes())=="000110a7ab6488da6fb910259394cfddeb2a4bf8"
d=json.loads(raw);rows=d["groups"][0]["rows"]
receipt={"checkout":subprocess.check_output(["git","rev-parse","HEAD"],cwd=ROOT,text=True).strip(),"cases":[]}
with tempfile.TemporaryDirectory() as tmp:
    artifact=Path(tmp)/"public"
    subprocess.run(["python","scripts/build_public_pages_v122.py","--out",str(artifact)],cwd=ROOT,check=True)
    assert (artifact/"data/commercial-evidence-a0310-rail.json").read_bytes()==raw
    assert not (artifact/"docs").exists()
    server=http.server.ThreadingHTTPServer(("127.0.0.1",0),functools.partial(http.server.SimpleHTTPRequestHandler,directory=str(artifact)))
    threading.Thread(target=server.serve_forever,daemon=True).start()
    base=f"http://127.0.0.1:{server.server_port}/"
    try:
        with sync_playwright() as p:
            browser=p.chromium.launch()
            for width in (1440,390,320):
                for theme in ("light","dark"):
                    page=browser.new_page(viewport={"width":width,"height":900},color_scheme=theme,reduced_motion="reduce")
                    page.route("**/*",lambda r:r.continue_() if r.request.url.startswith(base) else r.abort())
                    errors=[];page.on("pageerror",lambda e:errors.append(str(e)))
                    page.goto(base+"road-rail-v2.html")
                    page.locator("#gr-content").wait_for(state="visible")
                    page.locator("#cr-content").wait_for(state="visible")
                    assert page.locator("#cr-rows tr[data-record-id]").count()==7
                    actual=page.locator("#gr-rows tr[data-record-id]").evaluate_all("(xs)=>xs.map(x=>x.dataset.recordId)")
                    assert actual==[r["id"] for r in rows]
                    for r in rows:
                        row=page.locator("#gr-rows tr[data-record-id='"+r["id"]+"']")
                        assert row.locator("td").nth(3).inner_text()==str(r["value"])
                        assert row.locator("td").nth(4).inner_text()==r["unit"]
                        assert row.locator("td").nth(6).inner_text()=="annual"
                    page.locator("#gr-metric").select_option("total")
                    assert page.locator("#gr-rows tr[data-record-id]").count()==10
                    page.locator("#gr-period").select_option("2025")
                    assert page.locator("#gr-rows tr[data-record-id]").count()==1
                    page.locator("#gr-rows summary").click()
                    assert page.locator("#gr-rows details a").first.is_visible()
                    page.locator("#gr-metric").select_option("all")
                    page.locator("#gr-period").select_option("all")
                    assert page.locator("#gr-rows tr[data-record-id]").count()==60
                    page.locator("#german-rail-evidence").scroll_into_view_if_needed()
                    assert page.evaluate("document.documentElement.scrollWidth<=innerWidth+1")
                    shot=OUT/f"rail-{width}-{theme}.png";page.screenshot(path=str(shot),animations="disabled")
                    assert not errors,errors
                    receipt["cases"].append({"width":width,"theme":theme,"rows":60,"sha256":hashlib.sha256(shot.read_bytes()).hexdigest(),"screenshot":shot.name})
                    page.close()
            browser.close()
    finally:server.shutdown();server.server_close()
(OUT/"receipt.json").write_text(json.dumps(receipt,indent=2)+"\n")
print("A03-10 railway follow-up: 60 exact approved records, 6 isolated browser cases")
