"""Exact 47-row public projection, no production or external source calls."""
import functools,hashlib,http.server,json,subprocess,tempfile,threading
from pathlib import Path
from playwright.sync_api import sync_playwright
ROOT=Path(__file__).resolve().parents[1]
OUT=ROOT/"visual-audit"/"a0307-historical"
OUT.mkdir(parents=True,exist_ok=True)
raw=(ROOT/"data/commercial-evidence-a0307.json").read_bytes()
assert hashlib.sha1(b"blob "+str(len(raw)).encode()+b"\0"+raw).hexdigest()=="000110a7ab6488da6fb910259394cfddeb2a4bf8"
d=json.loads(raw)
allrows=[r for g in d["groups"] for r in g["rows"]]
assert len(allrows)==len({r["id"] for r in allrows})==47
receipt={"checkout":subprocess.check_output(["git","rev-parse","HEAD"],cwd=ROOT,text=True).strip(),"cases":[]}
with tempfile.TemporaryDirectory() as tmp:
    artifact=Path(tmp)/"public"
    subprocess.run(["python","scripts/build_public_pages_v122.py","--out",str(artifact)],cwd=ROOT,check=True)
    assert (artifact/"data/commercial-evidence-a0307.json").read_bytes()==raw
    assert not (artifact/"docs").exists()
    server=http.server.ThreadingHTTPServer(("127.0.0.1",0),functools.partial(http.server.SimpleHTTPRequestHandler,directory=str(artifact)))
    threading.Thread(target=server.serve_forever,daemon=True).start()
    base=f"http://127.0.0.1:{server.server_port}/"
    try:
        with sync_playwright() as p:
            browser=p.chromium.launch()
            for route,sector,prior in (("medicine-v2","medicine",12),("road-rail-v2","road_rail",9)):
                expected=[r for g in d["groups"] for r in g["rows"] if r.get("sector")==sector or ("sector" not in r and sector=="medicine")]
                for width in (1440,390,320):
                    for theme in ("light","dark"):
                        page=browser.new_page(viewport={"width":width,"height":900},color_scheme=theme,reduced_motion="reduce")
                        page.route("**/*",lambda r:r.continue_() if r.request.url.startswith(base) else r.abort())
                        errors=[];page.on("pageerror",lambda e:errors.append(str(e)))
                        page.goto(base+route+".html")
                        page.locator("#cr-content").wait_for(state="visible")
                        page.locator("#sx-content").wait_for(state="visible")
                        assert page.locator("#sx-rows tr").count()==prior
                        ids=page.locator("#cr-rows tr[data-record-id]").evaluate_all("(xs)=>xs.map(x=>x.dataset.recordId)")
                        assert set(ids)=={r["id"] for r in expected} and len(ids)==len(expected)
                        for r in expected:
                            got=page.evaluate("(id)=>Array.from(document.querySelectorAll('#cr-rows tr[data-record-id]')).find(x=>x.dataset.recordId===id).innerText",r["id"])
                            for key in ("metric","product","value","amount","unit","scope","application"):
                                if key in r and r[key] is not None:assert str(r[key]) in got,(r["id"],key,got)
                        page.locator("#cr-search").fill("NOT-A-REAL-METRIC")
                        assert page.locator("#cr-rows tr[data-record-id]").count()==0
                        page.locator("#cr-search").fill("")
                        assert page.locator("#cr-rows tr[data-record-id]").count()==len(expected)
                        page.locator("#historical-evidence").scroll_into_view_if_needed()
                        assert page.locator("#cr-rows th").evaluate_all("(els)=>els.every(e=>e.getBoundingClientRect().width>=90 && getComputedStyle(e).whiteSpace==='nowrap')")
                        assert page.locator("#cr-rows .sp-table").evaluate_all("(els)=>els.every(e=>e.scrollWidth>=e.clientWidth && getComputedStyle(e).overflowX==='auto')")
                        assert page.evaluate("document.documentElement.scrollWidth<=innerWidth+1")
                        shot=OUT/f"{route}-{width}-{theme}.png"
                        page.screenshot(path=str(shot),animations="disabled")
                        assert not errors,errors
                        receipt["cases"].append({"route":route,"width":width,"theme":theme,"rows":len(expected),"screenshot":shot.name,"sha256":hashlib.sha256(shot.read_bytes()).hexdigest()})
                        page.close()
            page=browser.new_page();page.goto(base+"aviation-v2.html");page.locator("#sx-content").wait_for(state="visible");assert page.locator("#sx-rows tr").count()==20;assert page.locator("#historical-evidence").count()==0;page.close()
            browser.close()
    finally:server.shutdown();server.server_close()
(OUT/"receipt.json").write_text(json.dumps(receipt,indent=2)+"\n")
print("A03-07 historical evidence: 47 exact approved rows, 12 browser cases, prior dashboards retained")
