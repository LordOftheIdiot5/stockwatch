"""A03-02 exact-data private acceptance; run in authorized isolated checkout only.
Default is offline. --hydrate-pins permits bounded read-only fetch of fixed Git commits\nfrom the existing repository in the existing PR acceptance job. Never logs source bytes,\ncreates screenshots/traces, or exports held inputs. Prints counts/status only.
"""
import functools
import hashlib
import http.server
import json
import subprocess
import threading
import sys
import os
from pathlib import Path
from urllib.parse import unquote, urlsplit
from playwright.sync_api import sync_playwright

ROOT=Path(__file__).resolve().parents[3]
REVIEW="docs/research/a03-01-sector-review/"
INDEX_REF="225bf5286c4dc21f4104aeb7fcb666933691a38a"
INDEX_PATH="docs/research/lead-agent-integration-2026-12-11/review-index.json"
INDEX_BLOB="8b05044ec02be758b90c0173898253c7097bf05c"
KEYS={"prior","rr03","rr04","rr05","med","transport"}
# Fixed independently reviewed Git commit IDs, not arbitrary refs from uploaded data.
PIN_REFS={INDEX_REF,"a0ec89592ec4959ab1581ede5036181a9f81f905","f907cc77ef8b7c0911d14f5b20208f78a8abacee","0859eb4b612159ee815ca4bbe9f2bb8af1b86a8e","db971046c9567a6e2304fd050a1aa4fb8f3920f6","72eeec4236dabd03eceb84563a647b6d0851015c","ed4a200dad034a1a5afa8f940023640519c48902"}
STAGE="startup"
def hydrate_pins():
    global STAGE
    STAGE="hydrate-pinned-git-objects"
    origin=subprocess.check_output(["git","config","--local","--get","remote.origin.url"],cwd=ROOT,text=True,timeout=10).strip().rstrip("/").lower()
    assert origin in {"https://github.com/lordoftheidiot5/stockwatch","https://github.com/lordoftheidiot5/stockwatch.git"},"Unexpected configured origin"
    STAGE="fetch-missing-fixed-git-commits"
    env={**os.environ,"GIT_TERMINAL_PROMPT":"0","GIT_LFS_SKIP_SMUDGE":"1"}
    missing=[ref for ref in sorted(PIN_REFS) if subprocess.run(["git","cat-file","-e",ref+"^{commit}"],cwd=ROOT,stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL,timeout=10).returncode]
    if missing:
        subprocess.run(["git","fetch","--no-tags","--depth=1","--no-recurse-submodules","origin",*missing],cwd=ROOT,env=env,stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL,check=True,timeout=90)
    for ref in PIN_REFS:
        subprocess.run(["git","cat-file","-e",ref+"^{commit}"],cwd=ROOT,stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL,check=True,timeout=10)
    print(f"A03 fixed Git commits available: {len(PIN_REFS)}/{len(PIN_REFS)}",flush=True)
SUPPLEMENTS=[
    {"key":"ssb","ref":"72eeec4236dabd03eceb84563a647b6d0851015c","path":"docs/research/lead-release-projection-2026-12-11/ssb-transport-candidate.json","blob":"1f1c87962c1f4405f6127e6caa3c980827f0a4c2"},
    {"key":"geo","ref":"72eeec4236dabd03eceb84563a647b6d0851015c","path":"docs/research/lead-release-projection-2026-12-11/road-rail-coordinates.json","blob":"0c13e656f62a85ee3f3bb9841cfb9df9bda65f01"},
    {"key":"med19","ref":"ed4a200dad034a1a5afa8f940023640519c48902","path":"docs/research/a01-19-primary-medical-evidence/dataset.json","blob":"3442568f4b1085e40c4fbfab7b3eb03c923fcc7d"},
]
def git_bytes(ref,path,blob):
    assert ref in PIN_REFS,"Unexpected reference"
    data=subprocess.check_output(["git","show",ref+":"+path],cwd=ROOT,stderr=subprocess.DEVNULL,timeout=15)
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
    def permitted(self):
        path=unquote(urlsplit(self.path).path).lstrip("/")
        if path not in self.allow:
            return False
        target=ROOT/path
        return target.is_file() and target.resolve().is_relative_to(ROOT) and target.resolve()==target
    def do_GET(self):
        if not self.permitted():
            self.send_error(404);return
        super().do_GET()
    def do_HEAD(self):
        if not self.permitted():
            self.send_error(404);return
        super().do_HEAD()
    def log_message(self,*args):
        pass
def main():
    global STAGE
    STAGE="exact-input-hashes"
    bundle,pins=inputs()
    extended=bundle+[file(p["key"],git_bytes(p["ref"],p["path"],p["blob"])) for p in SUPPLEMENTS]
    assert all(not p.startswith(REVIEW) for p in Handler.manifest["files"])
    print("A03 exact data input blobs verified: 10/10",flush=True)
    STAGE="approved-ssb-projection-parity"
    ssb=json.loads(extended[len(bundle)]["buffer"])
    projection=json.loads((ROOT/"data/ssb-transport-public-v1.json").read_text())
    fields=("id","source","scope","metric","period","value","unit","status","priceBasis","periodFrequency")
    source_fields=("url","locator","license","licenseUrl","attribution","publisher","licenseEvidence","retrievedOn","published","transformation")
    assert projection["sourceBlob"]==SUPPLEMENTS[0]["blob"]
    assert projection["sourceCommit"]==SUPPLEMENTS[0]["ref"]
    assert projection["asOf"]==ssb["asOf"]
    assert projection["approval"]=="https://github.com/LordOfTheIdiot5/stockwatch/pull/539#issuecomment-7606886624"
    assert set(projection)=={"schemaVersion","kind","asOf","sourceCommit","sourceBlob","approval","sources","observations"}
    assert projection["observations"]==[{k:r[k] for k in fields} for r in ssb["observations"]]
    assert projection["sources"]=={k:{n:r[n] for n in source_fields} for k,r in ssb["sources"].items()}
    assert len(projection["observations"])==150
    assert "data/ssb-transport-public-v1.json" in Handler.manifest["files"]
    print("A03 approved SSB public projection: 150/150 row parity, 3/3 source metadata parity",flush=True)
    STAGE="approved-medicine-projection-parity"
    approval=json.loads(git_bytes("a0ec89592ec4959ab1581ede5036181a9f81f905","docs/research/lead-medicine-commercial-2026-12-11/medicine-approval.json","1b0a23d95dd4c2650ea147248b005640339a3ba6"))
    candidate=json.loads(git_bytes("f907cc77ef8b7c0911d14f5b20208f78a8abacee","docs/research/a01-21-public-medicine-commercial/public-medicine-candidate.json","6ce1a79c4b7e5c967e86f63bdb99e9a42eac4cec"))
    med=json.loads((ROOT/"data/medicine-public-v1.json").read_text())
    assert approval["publicationAuthorized"] is True
    assert set(med)=={"schemaVersion","kind","asOf","candidateCommit","candidateBlob","approvalCommit","approvalBlob","historicalPriceReferences","regulatoryEvents","currentPrices","sources"}
    assert med["candidateCommit"]==approval["candidate"]["commit"] and med["candidateBlob"]==approval["candidate"]["blob"]
    assert med["approvalCommit"]=="a0ec89592ec4959ab1581ede5036181a9f81f905" and med["approvalBlob"]=="1b0a23d95dd4c2650ea147248b005640339a3ba6"
    assert med["asOf"]==candidate["asOf"] and med["currentPrices"]==[]
    for k,n in (("historicalPriceReferences",19),("regulatoryEvents",2)):
        expected=[{f:r[f] for f in approval["approvedFieldsBySource"][r["sourceId"]]} for r in candidate[k] if r["id"] in approval["approvedRowIds"]]
        assert med[k]==expected and len(expected)==n
    assert {r["id"] for r in med["historicalPriceReferences"]+med["regulatoryEvents"]}==set(approval["approvedRowIds"])
    assert all(r["currentPriceEligible"] is False for r in med["historicalPriceReferences"])
    fields=("id","url","title","sourceDate","dateBasis","licence","attribution","locator","limitations","observedOn","policyUrl","licenceUrl")
    assert med["sources"]==[{f:r[f] for f in fields} for r in candidate["sources"] if r["id"] in approval["approvedFieldsBySource"]]
    assert len(med["sources"])==4
    assert "data/medicine-public-v1.json" in Handler.manifest["files"]
    print("A03 approved Medicine public projection: 21/21 row parity, 4/4 source metadata parity, zero current prices",flush=True)


    STAGE="isolated-loopback-browser"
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
                    STAGE=f"{route}:{width}:navigation"
                    result=page.goto(base+REVIEW+route)
                    assert result and result.status==200
                    assert page.locator(".sw2-nav a").count()==32
                    assert page.locator(".sw2-nav a[aria-current=page]").get_attribute("href")==REVIEW+route
                    if page.locator(".sw2-menu").is_visible():
                        page.locator(".sw2-menu").click()
                        assert page.locator("#sw2-drawer a").count()==32
                        page.locator(".sw2-menu").click()
                    STAGE=f"{route}:{width}:base-input-render"
                    page.get_by_label("Pinned consolidated input bundle").set_input_files(bundle)
                    page.get_by_text("Seven exact Git blobs accepted. Held research only.",exact=True).wait_for()
                    page.get_by_text(f"{sector_count} of {sector_count} exact project/programme scope IDs",exact=True).wait_for()
                    assert page.get_by_text("48 scopes · 34 procurement/issuer IDs · 43 price references · 145 transport observations · 137 financial versions",exact=True).count()==1
                    STAGE=f"{route}:{width}:historical-controls"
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
                    STAGE=f"{route}:{width}:supplement-render"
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
                    STAGE=f"{route}:{width}:private-http-exclusion"
                    for private in [INDEX_PATH]+[x["path"] for x in pins+SUPPLEMENTS]:
                        assert page.request.get(base+private).status==404
                        assert page.request.head(base+private).status==404
                    STAGE=f"{route}:{width}:clear-and-tamper"
                    page.get_by_role("button",name="Clear consolidated review").click()
                    assert page.get_by_role("heading",name="Consolidated review coverage").count()==0
                    tampered=[*bundle[:-1],file("tampered",bundle[-1]["buffer"]+b" ")]
                    page.get_by_label("Pinned consolidated input bundle").set_input_files(tampered)
                    page.get_by_text("Pinned bundle rejected. Check the original seven Git files; no consolidated data retained.",exact=True).wait_for()
                    assert page.get_by_role("heading",name="Consolidated review coverage").count()==0
                    assert not errors,"Browser exception detected"
                    receipts.append({"width":width,"route":route,"exact_inputs":True,"private_requests_denied":20,"passed":True})
                    print(f"A03 exact-data browser PASS {route} {width}px",flush=True)
                page.close()
            browser.close()
    finally:
        server.shutdown();server.server_close()
    print(json.dumps(receipts,indent=2))
if __name__=="__main__":
    try:
        if sys.argv[1:]==["--hydrate-pins"]:
            hydrate_pins()
        elif sys.argv[1:]:
            raise ValueError("Unknown argument")
        main()
    except Exception as exc:
        # Public CI receipts must never include assertion data, DOM, paths supplied by data,
        # browser call logs, source rows or exception messages.
        print(f"A03 exact-data acceptance FAILED at {STAGE} ({type(exc).__name__})",flush=True)
        sys.exit(1)
