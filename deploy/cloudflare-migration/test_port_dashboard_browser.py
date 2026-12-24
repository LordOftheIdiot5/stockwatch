"""Local rendered Shipping parity only. Never modifies the checkout or deploys."""
import functools, http.server, json, shutil, tempfile, threading
from pathlib import Path
from playwright.sync_api import sync_playwright
import sys
ROOT=Path(__file__).resolve().parents[2]
sys.path.insert(0,str(ROOT/"scripts"))
from build_public_pages_v122 import build, MANIFEST

def main():
    with tempfile.TemporaryDirectory(prefix="port-browser-") as tmp:
        out=Path(tmp)/"site"
        build(ROOT,out,json.loads(MANIFEST.read_text()))
        data=json.loads((out/"data/shipping-ports.json").read_text())
        # Temporary artifact only: enable candidate at the real Shipping data boundary.
        module=out/"sw2/real-economy-v2.js"
        original=module.read_text()
        anchor=" shippingMap(d);"
        assert original.count(anchor)==1
        shutil.copyfile(ROOT/"deploy/cloudflare-migration/port-throughput-dashboard-client.mjs",out/"sw2/port-browser-fixture.mjs")
        module.write_text('import {loadPortDashboardCandidate} from "./port-browser-fixture.mjs";\n'+original.replace(anchor,' const selectedPort=await loadPortDashboardCandidate({enabled:globalThis.__PORT_TEST_ENABLED__===true,staticData:d.ports});\n d.ports=selectedPort.data;document.body.dataset.portFixtureMode=selectedPort.mode;\n'+anchor))
        class Handler(http.server.SimpleHTTPRequestHandler):
            def log_message(self,*args):pass
        server=http.server.ThreadingHTTPServer(("127.0.0.1",0),functools.partial(Handler,directory=str(out)))
        threading.Thread(target=server.serve_forever,daemon=True).start()
        origin=f"http://127.0.0.1:{server.server_port}"
        try:
            with sync_playwright() as pw:
                browser=pw.chromium.launch(headless=True,args=["--no-sandbox"])
                try:
                    for width in (1440,390):
                        baseline=None
                        for mode in ("disabled","verified","invalid","unavailable"):
                            page=browser.new_page(viewport={"width":width,"height":900},reduced_motion="reduce")
                            errors=[];calls=[]
                            page.on("pageerror",lambda e:errors.append(str(e)))
                            page.add_init_script("globalThis.__PORT_TEST_ENABLED__="+("false" if mode=="disabled" else "true"))
                            def route(r):
                                if not r.request.url.startswith(origin+"/"):return r.abort()
                                if r.request.url.split("?")[0]==origin+"/api/research/port-throughput":
                                    calls.append(r.request.method)
                                    if mode=="unavailable":return r.fulfill(status=503,body="unavailable")
                                    candidate=json.loads(json.dumps(data))
                                    stamp="2026-12-09T02:00:00.000Z"
                                    candidate["generated"]=stamp;candidate["source"]["lastSuccessAt"]=stamp
                                    for s in candidate["series"]:s["observedAt"]=stamp
                                    if mode=="invalid":candidate["source"]["observations"]-=1
                                    return r.fulfill(status=200,headers={"content-type":"application/json","x-nordl-data-mode":"verified-archive"},body=json.dumps(candidate))
                                return r.continue_()
                            page.route("**/*",route)
                            response=page.goto(origin+"/shipping-v2.html",wait_until="domcontentloaded",timeout=30000)
                            assert response and response.ok
                            page.wait_for_function("()=>document.querySelector('#re-content .re-section-nav')!==null",timeout=30000)
                            assert page.locator("body").get_attribute("data-port-fixture-mode")==("verified-archive" if mode=="verified" else "existing-static")
                            assert calls==([] if mode=="disabled" else ["GET"]),calls
                            card=page.locator("#re-content section.nk-card").filter(has=page.get_by_role("heading",name="Container port throughput",exact=True))
                            assert card.count()==1
                            assert card.locator("[data-series] option").count()==15
                            assert card.locator("[data-chart] svg").count()>0
                            assert card.locator("[data-source] a").first.get_attribute("href")=="https://data.worldbank.org/indicator/IS.SHP.GOOD.TU"
                            card.locator("[data-series]").select_option("1")
                            card.locator("[data-range]").select_option("10")
                            card.locator("summary").click()
                            rows=card.locator("[data-rows] tbody tr").all_inner_texts()
                            assert rows
                            atlas=page.locator("#re-content section.nk-card").filter(has=page.get_by_role("heading",name="Global maritime atlas",exact=True))
                            assert atlas.count()==1
                            layer=atlas.locator("select").filter(has=atlas.locator("option",has_text="Container throughput (country)"))
                            # Select the map's actual layer using its option label.
                            if layer.count()!=1:layer=atlas.locator("select").filter(has=page.locator("option",has_text="Container throughput (country)"))
                            assert layer.count()==1
                            layer.select_option(label="Container throughput (country)")
                            assert atlas.locator("svg").count()>0
                            rendered={"rows":rows,"latest":card.locator("[data-latest]").inner_text(),"atlas":atlas.inner_text()}
                            if baseline is None:baseline=rendered
                            else:assert rendered==baseline,(width,mode,"rendered parity")
                            assert not errors,errors
                            print(f"CF_M05_PORT_BROWSER PASS {width} {mode}",flush=True)
                            page.close()
                finally:browser.close()
        finally:server.shutdown();server.server_close()
if __name__=="__main__":main()
