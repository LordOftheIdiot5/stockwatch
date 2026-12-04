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
            assert p.goto(base+"solar-wind.html",wait_until="domcontentloaded").ok
            p.wait_for_function("()=>document.querySelector('#state-period')&&!document.querySelector('#state-period').disabled",timeout=30000)
            p.wait_for_function("()=>document.querySelector('#no-renew-area')&&!document.querySelector('#no-renew-area').disabled",timeout=30000)
            src=p.request.get(base+"data/eia-state-renewables-v1.json");assert src.ok;d=src.json()
            ssb=p.request.get(base+"data/ssb-14093-v1.json");assert ssb.ok;n=ssb.json()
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
