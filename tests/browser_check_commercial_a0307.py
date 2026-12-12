"""Exact 47-row public projection, no production or external source calls."""
import functools,hashlib,http.server,json,subprocess,tempfile,threading
from pathlib import Path
from playwright.sync_api import sync_playwright
ROOT=Path(__file__).resolve().parents[1]
# MC-08: exact retained release data/asset inventory, not an archive hash.
ARTIFACT_REFERENCE=(423,58771798,30649,"11a229449b763e054cb53156f8a88e361268a5553d2439a610dcc8c85d9c2d79")


def measure_artifact(root):
    if root.is_symlink() or not root.is_dir():
        raise ValueError("Invalid artifact root")
    rows=[]
    for p in root.rglob("*"):
        if p.is_symlink():
            raise ValueError(f"Symlink in artifact: {p}")
        if p.is_dir():
            continue
        if not p.is_file():
            raise ValueError(f"Non-regular artifact entry: {p}")
        rel=p.relative_to(root).as_posix()
        if not rel.isascii() or any(c in rel for c in "\t\r\n"):
            raise ValueError(f"Invalid artifact path: {rel!r}")
        b=p.read_bytes()
        oid=hashlib.sha1(b"blob "+str(len(b)).encode("ascii")+b"\0"+b).hexdigest()
        rows.append((rel,oid,len(b)))
    rows.sort()
    manifest="".join(f"{oid}\t{n}\t{rel}\n" for rel,oid,n in rows).encode("ascii")
    return manifest, (len(rows),sum(n for _,_,n in rows),len(manifest),hashlib.sha256(manifest).hexdigest())


def verify_artifact(root):
    manifest,actual=measure_artifact(root)
    if actual!=ARTIFACT_REFERENCE:
        raise ValueError(f"MC-08 artifact mismatch: {actual!r}")
    return manifest,actual


def new_isolated_page(browser,base,**options):
    # Request interception is not whole-process network isolation.
    page=browser.new_page(service_workers="block",**options)
    page.route("**/*",lambda r:r.continue_() if r.request.url.startswith(base) else r.abort())
    return page


OUT=ROOT/"visual-audit"/"a0307-historical"
OUT.mkdir(parents=True,exist_ok=True)
raw=(ROOT/"data/commercial-evidence-a0307.json").read_bytes()
assert hashlib.sha1(b"blob "+str(len(raw)).encode()+b"\0"+raw).hexdigest()=="000110a7ab6488da6fb910259394cfddeb2a4bf8"
d=json.loads(raw)
allrows=[r for g in d["groups"] for r in g["rows"]]
assert len(allrows)==len({r["id"] for r in allrows})==47
receipt={"checkout":subprocess.check_output(["git","rev-parse","HEAD"],cwd=ROOT,text=True).strip(),"cases":[]}
with tempfile.TemporaryDirectory() as tmp:
    artifact=Path(tmp).resolve()/"public"
    subprocess.run(["python","scripts/build_public_pages_v122.py","--out",str(artifact)],cwd=ROOT,check=True)
    assert (artifact/"data/commercial-evidence-a0307.json").read_bytes()==raw
    assert not (artifact/"docs").exists()
    manifest,inventory=verify_artifact(artifact)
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
                        page=new_isolated_page(browser,base,viewport={"width":width,"height":900},color_scheme=theme,reduced_motion="reduce")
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
            page=new_isolated_page(browser,base);page.goto(base+"aviation-v2.html");page.locator("#sx-content").wait_for(state="visible")
            aviation_rows=page.locator("#sx-rows tr").count();aviation_historical=page.locator("#historical-evidence").count()
            assert aviation_rows==20;assert aviation_historical==0;page.close()
            receipt["aviation"]={"rows":aviation_rows,"historical_sections":aviation_historical,"loopback_guard":True}
            browser.close()
    finally:server.shutdown();server.server_close()
    post_manifest,post_inventory=verify_artifact(artifact)
    if post_manifest!=manifest or post_inventory!=inventory:
        raise ValueError("Browser-served artifact changed during acceptance")
    files,total,manifest_bytes,digest=inventory
    manifest_path=OUT/"artifact-git-blobs.tsv"
    manifest_path.write_bytes(manifest)
    receipt["artifact"]={"served_root":str(artifact),"origin":base,"files":files,"bytes":total,"manifest_bytes":manifest_bytes,"manifest_sha256":digest,"manifest":manifest_path.name,"post_browser_match":True,"request_isolation":"same loopback origin; service workers blocked; not whole-process isolation"}
(OUT/"receipt.json").write_text(json.dumps(receipt,indent=2)+"\n")
print("A03-07 historical evidence: 47 exact approved rows, 12 browser cases, prior dashboards retained")
