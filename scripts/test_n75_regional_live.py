"""Actual Energy production verification; read-only, no credentials or provider calls."""
import json
from pathlib import Path
from playwright.sync_api import sync_playwright
base="https://energy.nordl.dev/"
out=Path("visual-audit/n75-regional-live");out.mkdir(parents=True,exist_ok=True)
results=[]
with sync_playwright() as pw:
    browser=pw.chromium.launch()
    try:
        for width in (1440,390):
            p=browser.new_page(viewport={"width":width,"height":900});errors=[]
            p.on("pageerror",lambda e:errors.append(str(e)))
            responses=[]
            p.on("response",lambda r:responses.append({"status":r.status,"url":r.url}) if "energy.nordl.dev/" in r.url and ("renewables" in r.url or "ssb-14093" in r.url or "solar-wind.html" in r.url) else None)
            try:
                response=p.goto(base+"solar-wind.html",wait_until="domcontentloaded");assert response.ok
                info={}
                for path in ("solar-wind.html","eia-state-renewables.js","norway-renewables.js","data/eia-state-renewables-v1.json","data/eia-state-renewables-v1.json?v=n70","data/eia-state-renewables-v1.json?revision=20261204","data/eia-state-renewables-delivery-v1.json","data/ssb-14093-v1.json"):
                    rr=p.request.get(base+path,timeout=15000,headers={"Cache-Control":"no-cache"})
                    info[path]={"status":rr.status,"type":rr.headers.get("content-type"),"etag":rr.headers.get("etag"),"bytes":len(rr.body()),"cache":{k:rr.headers.get(k) for k in ("cf-cache-status","age","cache-control","x-cache","last-modified")}}
                print("N75_REGIONAL_RESOURCES "+json.dumps(info),flush=True)
                assert p.locator("#state-period").count()==1,"US state panel missing from deployed HTML"
                assert p.locator("#no-renew-area").count()==1,"Norway panel missing from deployed HTML"
                p.wait_for_function("()=>!document.querySelector('#state-period').disabled",timeout=30000)
                p.wait_for_function("()=>!document.querySelector('#no-renew-area').disabled",timeout=30000)
                canonical=p.request.get(base+"data/eia-state-renewables-v1.json")
                alternate=p.request.get(base+"data/eia-state-renewables-delivery-v1.json")
                assert canonical.ok or (canonical.status in (404,410) and alternate.ok),"Neither accepted state delivery path is available"
                if canonical.ok and alternate.ok:assert canonical.body()==alternate.body(),"Public aliases differ"
                if not canonical.ok:
                    assert any(r["url"].endswith("data/eia-state-renewables-delivery-v1.json") and r["status"]==200 for r in responses),"Browser did not load validated fallback"
                d=(canonical if canonical.ok else alternate).json()
                print("N75_STATE_DELIVERY "+json.dumps({"canonical":canonical.status,"alternate":alternate.status,"collectedAt":d["collectedAt"]}),flush=True)
                ssb=p.request.get(base+"data/ssb-14093-v1.json");assert ssb.ok;n=ssb.json()
            except Exception:
                detail={"width":width,"responses":responses,"errors":errors,"stateStatus":p.locator("#state-status").all_text_contents(),"norwayStatus":p.locator("#no-renew-status").all_text_contents()}
                print("N75_REGIONAL_FAILURE "+json.dumps(detail),flush=True)
                (out/f"failure-{width}.json").write_text(json.dumps(detail,indent=2))
                p.screenshot(path=str(out/f"failure-{width}.png"))
                raise
            counts={}
            for mode in ("annual","monthly","capacity"):
                p.locator("#state-period").select_option(mode)
                assert p.locator("#state-area option").count()==len(d[mode]["areas"])==52
                for state in ("TX","CA","NY","US-TOTAL"):
                    p.locator("#state-area").select_option(state)
                    rows=d[mode]["areas"][state]
                    assert p.locator("#state-rows tr").count()==len(rows)
                    for key in (("nameplateMw","summerMw") if mode=="capacity" else ("mwh",)):
                        if mode=="capacity":p.locator("#state-capacity").select_option(key)
                        for i,f in enumerate(("solar","wind")):
                            assert p.locator("#state-chart article").nth(i).locator("svg rect").count()==sum(r[f] is not None and r[f][key] is not None for r in rows)
                counts[mode]=len(d[mode]["areas"])
            p.locator("#state-renewables").scroll_into_view_if_needed();p.screenshot(path=str(out/f"us-{width}.png"))
            assert p.locator("#no-renew-area option").count()==6
            p.locator("#norway-renewables details summary").click()
            for area in ("NO","NO1","NO2","NO3","NO4","NO5"):
                p.locator("#no-renew-area").select_option(area)
                for i,f in enumerate(("SolKraft","VindKraft")):
                    rows=[r for r in n["rows"] if r["measure"]==f and r["dimensions"]["Prisomraade"]==area]
                    assert rows
                    assert p.locator("#no-renew-chart article").nth(i).locator("svg rect").count()==sum(r["value"] is not None for r in rows)
                    actual=p.locator("#no-renew-rows tr").first.locator("td").nth(i+1).inner_text()
                    latest=max(rows,key=lambda r:r["period"])["value"]
                    if latest is None:assert actual=="Unavailable"
                    else:assert abs(float(actual.replace(",",""))-latest/1000)<0.00051
            p.locator("#no-renew-area").select_option("NO3");p.locator("#norway-renewables").scroll_into_view_if_needed()
            p.screenshot(path=str(out/f"norway-{width}.png"))
            assert p.evaluate("document.documentElement.scrollWidth<=innerWidth+1")
            assert not errors,errors
            results.append({"width":width,"stateAreas":counts,"norwayAreas":6,"stateCollectedAt":d["collectedAt"],"passed":True})
            p.close()
    finally:browser.close()
(out/"report.json").write_text(json.dumps(results,indent=2))
print("N75_LIVE_REGIONAL "+json.dumps(results),flush=True)
