"""A03-02 exact-data private acceptance; run in authorized isolated checkout only.
No network fetch, no source bytes or screenshots in CI artifacts. Prints counts/status only.
"""
import functools
import hashlib
import http.server
import json
import subprocess
import threading
from pathlib import Path
from urllib.parse import unquote, urlsplit
from playwright.sync_api import sync_playwright

ROOT=Path(__file__).resolve().parents[3]
REVIEW="docs/research/a03-01-sector-review/"
INDEX_REF="225bf5286c4dc21f4104aeb7fcb666933691a38a"
INDEX_PATH="docs/research/lead-agent-integration-2026-12-11/review-index.json"
INDEX_BLOB="8b05044ec02be758b90c0173898253c7097bf05c"
KEYS={"prior","rr03","rr04","rr05","med","transport"}
SUPPLEMENTS=[
    {"key":"ssb","ref":"72eeec4236dabd03eceb84563a647b6d0851015c","path":"docs/research/lead-release-projection-2026-12-11/ssb-transport-candidate.json","blob":"1f1c87962c1f4405f6127e6caa3c980827f0a4c2"},
    {"key":"geo","ref":"72eeec4236dabd03eceb84563a647b6d0851015c","path":"docs/research/lead-release-projection-2026-12-11/road-rail-coordinates.json","blob":"0c13e656f62a85ee3f3bb9841cfb9df9bda65f01"},
    {"key":"med19","ref":"ed4a200dad034a1a5afa8f940023640519c48902","path":"docs/research/a01-19-primary-medical-evidence/dataset.json","blob":"3442568f4b1085e40c4fbfab7b3eb03c923fcc7d"},
]
def git_bytes(ref,path,blob):
    data=subprocess.check_output(["git","show",ref+":"+path],cwd=ROOT)
    actual=hashlib.sha1(b"blob "+str(len(data)).encode()+b"\0"+data).hexdigest()
    assert actual==blob,"Pinned Git blob mismatch"
    return data
def file(name,data):
    return {"name":name+".json","mimeType":"application/json","buffer":data}
def inputs():
    raw=git_bytes(INDEX_REF,INDEX_PATH,INDEX_BLOB)
    idx=json.loads(raw)
    pins=[p for p in idx["pins"] if p["key"] in KEYS]
    assert len(pins)==6
    return [file("review-index",raw)]+[file(p["key"],git_bytes(p["ref"],p["path"],p["blob"])) for p in pins],pins
class Handler(http.server.SimpleHTTPRequestHandler):
    # Review code plus existing shared UI assets only. No held inputs served over HTTP.
    manifest=json.loads((ROOT/"scripts/public-pages-manifest-v122.json").read_text())
    allow={p for p in manifest["files"] if p.startswith(("sw2/","kit/","brand/"))}
    allow|={REVIEW+p for p in ("road-rail-v2.html","medicine-v2.html","sector-review.css","sector-review.js","review-model.mjs","project-geo.mjs","commercial-evidence.mjs","handoff-adapters.mjs","consolidated-model.mjs","consolidated-view.mjs","supplement-model.mjs")}
    def do_GET(self):
        path=unquote(urlsplit(self.path).path).lstrip("/")
        if path not in self.allow:
            self.send_error(404);return
        super().do_GET()
    def log_message(self,*args):
        pass
def main():
    bundle,pins=inputs()
    extended=bundle+[file(p["key"],git_bytes(p["ref"],p["path"],p["blob"])) for p in SUPPLEMENTS]
    assert all(not p.startswith(REVIEW) for p in Handler.manifest["files"])
    server=http.server.ThreadingHTTPServer(("127.0.0.1",0),functools.partial(Handler,directory=str(ROOT)))
    threading.Thread(target=server.serve_forever,daemon=True).start()
    base=f"http://127.0.0.1:{server.server_port}/"
    receipts=[]
    try:
        with sync_playwright() as p:
            browser=p.chromium.launch()
            for width in (1440,1024,768,390,375,320):
                page=browser.new_page(viewport={"width":width,"height":1000},reduced_motion="reduce")
                page.route("**/*",lambda r:r.continue_() if r.request.url.startswith(base) else r.abort())
                errors=[];page.on("pageerror",lambda e:errors.append(str(e)))
                for route,sector_count in (("road-rail-v2.html",21),("medicine-v2.html",27)):
                    result=page.goto(base+REVIEW+route)
                    assert result and result.status==200
                    assert page.locator(".sw2-nav a").count()==32
                    assert page.locator(".sw2-nav a[aria-current=page]").get_attribute("href")==REVIEW+route
                    if page.locator(".sw2-menu").is_visible():
                        page.locator(".sw2-menu").click()
                        assert page.locator("#sw2-drawer a").count()==32
                        page.locator(".sw2-menu").click()
                    page.get_by_label("Pinned consolidated input bundle").set_input_files(bundle)
                    page.get_by_text("Seven exact Git blobs accepted. Held research only.",exact=True).wait_for()
                    page.get_by_text(f"{sector_count} of {sector_count} exact project/programme scope IDs",exact=True).wait_for()
                    assert page.get_by_text("48 scopes · 34 procurement/issuer IDs · 43 price references · 145 transport observations · 137 financial versions",exact=True).count()==1
                    if sector_count==21:
                        selector=page.get_by_label("Comparable financial series")
                        options=selector.locator("option").evaluate_all("(xs)=>xs.map(x=>x.value)")
                        chosen=next(k for k in options if json.loads(k)[0]=="peab" and json.loads(k)[1]=="backlog" and json.loads(k)[-1]=="12")
                        selector.select_option(chosen)
                        assert page.locator("section").filter(has=page.get_by_role("heading",name="Infrastructure financials and order backlog",exact=True)).locator("svg.sw2-line").count()==1
                        page.get_by_label("Financial period").select_option("3")
                        page.get_by_label("Transport period").select_option("1")
                    else:
                        page.get_by_label("Consolidated price market").select_option("DK")
                        assert page.get_by_text("6 of 43 price references · current prices unavailable",exact=True).count()==1
                    assert page.evaluate("document.documentElement.scrollWidth <= innerWidth+1")
                    page.get_by_label("Pinned consolidated input bundle").set_input_files(extended)
                    page.get_by_text("10 exact Git blobs accepted. Held research only.",exact=True).wait_for()
                    if sector_count==21:
                        page.get_by_text("110 retained observations matched · 40 additional official quarterly observations · 150 candidate rows",exact=True).wait_for()
                        assert page.get_by_text("Horten station (route reference, not project centroid)",exact=True).count()==1
                        page.get_by_label("SSB candidate period").select_option("1")
                    else:
                        page.get_by_text("27 project IDs reviewed · 2 reported addresses · zero verified coordinate pairs",exact=True).wait_for()
                        assert page.get_by_role("heading",name="Additional package references",exact=True).count()==1
                    assert page.evaluate("document.documentElement.scrollWidth <= innerWidth+1")
                    for private in [INDEX_PATH]+[x["path"] for x in pins+SUPPLEMENTS]:
                        assert page.request.get(base+private).status==404
                    page.get_by_role("button",name="Clear consolidated review").click()
                    assert page.get_by_role("heading",name="Consolidated review coverage").count()==0
                    tampered=[*bundle[:-1],file("tampered",bundle[-1]["buffer"]+b" ")]
                    page.get_by_label("Pinned consolidated input bundle").set_input_files(tampered)
                    page.get_by_text("Pinned bundle rejected. Check the original seven Git files; no consolidated data retained.",exact=True).wait_for()
                    assert page.get_by_role("heading",name="Consolidated review coverage").count()==0
                    assert not errors,errors
                    receipts.append({"width":width,"route":route,"exact_inputs":True,"private_requests_denied":10,"passed":True})
                page.close()
            browser.close()
    finally:
        server.shutdown();server.server_close()
    print(json.dumps(receipts,indent=2))
if __name__=="__main__":
    main()
