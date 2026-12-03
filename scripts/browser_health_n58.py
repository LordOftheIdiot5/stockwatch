"""N58 rendered production checks; append findings to the existing incident report."""
import argparse, functools, http.server, json, re, threading
from pathlib import Path
from playwright.sync_api import sync_playwright
ROOT=Path(__file__).resolve().parents[1]
OUT=Path("visual-audit/n58")
def audit(stock_base="https://stocks.nordl.dev/",energy_base="https://energy.nordl.dev/",local=False):
    OUT.mkdir(parents=True,exist_ok=True)
    findings=[]; measured=[]
    def issue(code,message):findings.append({"code":code,"severity":"warning","message":message})
    with sync_playwright() as p:
        browser=p.chromium.launch(headless=True,args=["--no-sandbox"])
        try:
            pages=[("stocks-home",stock_base),("stocks-terminal",stock_base+"terminal.html")]
            if not local:pages.insert(0,("energy-home",energy_base))
            for name,url in pages:
                for width in (1920,1440,390):
                    page=browser.new_page(viewport={"width":width,"height":900},reduced_motion="reduce")
                    errors=[];page.on("pageerror",lambda e:errors.append(str(e)[:160]))
                    try:
                        response=page.goto(url,wait_until="domcontentloaded",timeout=35000)
                        assert response and response.ok,"Page did not return success"
                        info={"page":name,"width":width}
                        if name=="energy-home":
                            for id in ("grid","fuels"):
                                page.wait_for_function("(id)=>['available','degraded'].includes(document.getElementById('preview-'+id)?.dataset.previewStatus)",arg=id,timeout=30000)
                                card=page.locator("#preview-"+id)
                                count=card.locator(".en-preview-row").count()
                                status=card.get_attribute("data-preview-status")
                                info[id]={"rows":count,"status":status,"text":card.inner_text()[:250]}
                                if not count:issue("energy_"+id+"_empty",f"{id} preview has no numeric observations ({width}px)")
                                elif status=="degraded":issue("energy_"+id+"_stale",f"{id} preview is stale or incomplete: "+card.inner_text()[-180:])
                            page.locator("#preview-grid").scroll_into_view_if_needed()
                        elif name=="stocks-home":
                            page.locator(".sw116c-overview-grid").wait_for(timeout=30000)
                            page.locator("#overviewMacroPlot svg").wait_for(timeout=30000)
                            heat=page.locator(".sw-ws-heatmap").bounding_box()
                            chart=page.locator("#overviewMacroPlot svg").bounding_box()
                            info.update({"heatTop":heat["y"],"chartHeight":chart["height"]})
                            if width>=1440:
                                if chart["height"]>305:issue("stock_macro_oversize",f"Macro chart height {chart['height']:.0f}px at {width}px")
                                if heat["y"]>900:issue("stock_heatmap_below_fold",f"Heatmap begins at {heat['y']:.0f}px at {width}px")
                                summary=page.locator(".sw92-focus-summary").bounding_box()
                                coverage=page.locator(".sw110d-market-coverage").bounding_box()
                                if summary and coverage:
                                    gap=coverage["y"]-summary["y"]-summary["height"]
                                    info["middleGap"]=gap
                                    if gap>120:issue("stock_overview_gap",f"Unused middle-column gap {gap:.0f}px at {width}px")
                        else:
                            page.locator("#labHeat .sw-lab-tiles a").first.wait_for(timeout=40000)
                            actual=page.locator("#labHeat a[data-heat-value='reported']").count()
                            total=page.locator("#labHeat .sw-lab-tiles a").count()
                            expected=int(page.locator("#labHeat").get_attribute("data-eligible") or "-1")
                            day=page.locator("#labHeat").get_attribute("data-reported-date")
                            source=page.evaluate("async()=>{const d=await (await fetch('data/signals.json')).json();const s=window.StockwatchScreener;const rows=d.companies||[];const date=s.reportedSession(rows,d.generated);return {date,count:rows.filter(r=>s.reportedComparable(r,date)).length}}")
                            info.update({"tiles":total,"eligible":actual,"date":day,"source":source})
                            if actual!=expected or actual<source["count"] or day!=source["date"]:
                                issue("stock_heatmap_missing_observations",f"Terminal {actual}/{total} reported tiles on {day}; source has {source['count']} on {source['date']} ({width}px)")
                            if not actual:issue("stock_heatmap_neutral",f"No eligible colored return tiles at {width}px")
                            page.locator("#labHeat").scroll_into_view_if_needed()
                        overflow=page.evaluate("document.documentElement.scrollWidth-innerWidth")
                        info["overflow"]=overflow
                        if overflow>4:issue(name+"_overflow",f"Horizontal page overflow {overflow}px at {width}px")
                        if errors:issue(name+"_js",f"JavaScript error at {width}px: "+errors[0])
                        measured.append(info)
                    except Exception as e:
                        issue(name+"_render",f"{width}px: {type(e).__name__}: {str(e).splitlines()[0][:180]}")
                    finally:
                        try:page.screenshot(path=str(OUT/f"{name}-{width}.png"),timeout=15000,animations="disabled")
                        except Exception:pass
                        page.close()
        finally:browser.close()
    # One incident code per defect, retaining individual viewport diagnostics in artifacts.
    unique={i["code"]:i for i in findings}
    result={"issues":list(unique.values()),"measurements":measured}
    (OUT/"browser-health.json").write_text(json.dumps(result,indent=2)+"\n")
    print(json.dumps(result,indent=2))
    return result
def main():
    parser=argparse.ArgumentParser()
    parser.add_argument("--local",action="store_true")
    parser.add_argument("--report",default="production-health.json")
    args=parser.parse_args()
    if args.local:
        server=http.server.ThreadingHTTPServer(("127.0.0.1",0),functools.partial(http.server.SimpleHTTPRequestHandler,directory=str(ROOT)))
        threading.Thread(target=server.serve_forever,daemon=True).start()
        try:result=audit(stock_base=f"http://127.0.0.1:{server.server_port}/",local=True)
        finally:server.shutdown();server.server_close()
        if result["issues"]:raise SystemExit("Local rendered-data acceptance failed")
        return
    report=Path(args.report)
    d=json.loads(report.read_text())
    try:result=audit()
    except Exception as e:result={"issues":[{"code":"browser_monitor_unavailable","severity":"warning","message":type(e).__name__+": "+str(e)[:180]}],"measurements":[]}
    d["issues"].extend(result["issues"])
    d["metrics"]["browserMeasurements"]=result["measurements"]
    if d["status"]!="critical" and result["issues"]:d["status"]="degraded"
    report.write_text(json.dumps(d,indent=2)+"\n")
if __name__=="__main__":main()
