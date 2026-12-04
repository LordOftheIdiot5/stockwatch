"""N58 rendered production checks; append findings to the existing incident report."""
import argparse, functools, http.server, json, re, threading
from pathlib import Path
from datetime import datetime,timezone,date
from playwright.sync_api import sync_playwright
ROOT=Path(__file__).resolve().parents[1]
OUT=Path("visual-audit/n58")
def audit(stock_base="https://stocks.nordl.dev/",energy_base="https://energy.nordl.dev/",local=False,leivro_base="https://leivro.com/",nordl_base="https://nordl.dev/"):
    OUT.mkdir(parents=True,exist_ok=True)
    findings=[]; measured=[]
    def issue(code,message):findings.append({"code":code,"severity":"warning","message":message})
    with sync_playwright() as p:
        browser=p.chromium.launch(headless=True,args=["--no-sandbox"])
        try:
            pages=[("stocks-home",stock_base),("stocks-terminal",stock_base+"terminal.html?research=heatmap")]
            if not local:
                pages.insert(0,("energy-home",energy_base))
                pages.extend([("leivro-products",leivro_base+"products/"),("leivro-pc",leivro_base+"no/pc-bygger/"),("stocks-delayed",stock_base+"terminal.html?research=prices"),("nordl-briefing",nordl_base+"intelligence/"),("energy-renewables",energy_base+"solar-wind.html")])
            for name,url in pages:
                for width in ((1440,390) if name.startswith("leivro-") or name in ("stocks-delayed","nordl-briefing","energy-renewables") else (1920,1440,390)):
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
                        elif name=="energy-renewables":
                            page.wait_for_function("()=>!document.querySelector('#renew-source').disabled",timeout=20000)
                            assert page.locator("#enNav a[href='solar-wind.html'][aria-current='page']").count()==1,"Renewables sidebar entry missing"
                            data=page.evaluate("async()=>{const r=await fetch('data/solar-wind-v1.json',{cache:'no-store'});if(!r.ok)throw Error('inventory unavailable');return r.json()}")
                            assert data["schema_version"]==1 and {s["id"] for s in data["sources"]}=={"wri","eia","repd"},"Invalid renewable sources"
                            source_counts={}
                            for source in data["sources"]:
                                assert source["release"] and source["scope"],"Source vintage or scope missing"
                                page.locator("#renew-source").select_option(source["id"])
                                page.locator("#renew-stage").select_option("")
                                for technology in ("Solar","Wind"):
                                    page.locator("#renew-tech").select_option(technology)
                                    rows=[r for r in source["rows"] if r["technology"]==technology]
                                    expected=sum(r["records"] for r in rows)
                                    assert expected>0,"Missing renewable source records"
                                    shown=page.locator("#renew-kpis article").first.locator("strong").inner_text()
                                    assert int(shown.replace(",",""))==expected,"Source count mismatch"
                                    assert page.locator("#renew-chart .renew-bar").count()>0,"Renewables capacity chart empty"
                                    assert page.locator("#renew-rows tr").count()==min(50,len(rows)),"Regional breakdown incomplete"
                                    source_counts[source["id"]+"-"+technology]=expected
                            page.locator("#renew-source").select_option("eia")
                            assert page.locator("#renew-stage").input_value()=="operating","Default status filter incorrect"
                            if width==390:
                                page.locator("#enMenu").click()
                                assert page.locator("#enMenu").get_attribute("aria-expanded")=="true","Mobile navigation failed"
                                page.keyboard.press("Escape")
                            info.update({"sourceCounts":source_counts,"status":page.locator("#renew-status").inner_text(),"sourceFilter":True})
                            page.locator("#renew-kpis").scroll_into_view_if_needed()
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
                        elif name=="leivro-products":
                            page.locator("#mp52-pagination").wait_for(timeout=30000)
                            cards=page.locator(".mp52-product")
                            visible=page.locator(".mp52-product:visible")
                            total=cards.count()
                            expected=min(total,12 if width==390 else 24)
                            first=visible.first.inner_text()
                            assert total>=209,"Published model catalogue below accepted baseline"
                            assert visible.count()==expected,"Incorrect default page size"
                            page.locator("#mp52-next").click()
                            assert visible.first.inner_text()!=first,"Next page failed"
                            page.locator("#mp52-prev").click()
                            assert visible.first.inner_text()==first,"Previous page failed"
                            last=cards.last.locator(".mp52-id strong").inner_text()
                            page.locator("#mp52-query").fill(last)
                            assert visible.get_by_text(last,exact=True).count()>0,"Search does not reach final model"
                            page.locator("#mp52-query").fill("")
                            info.update({"models":total,"visible":visible.count(),"pagination":True,"search":True})
                            page.locator("#mp52-count").scroll_into_view_if_needed()
                        elif name=="leivro-pc":
                            page.wait_for_function("document.getElementById('budget-start-build') && !document.getElementById('budget-start-build').disabled",timeout=30000)
                            page.locator("#budget-region").select_option("NO")
                            page.locator("#budget-start-build").click()
                            host=page.locator("#budget-build-overview")
                            host.wait_for(timeout=15000)
                            count=host.locator("ul.n57k-build-list>li").count()
                            assert count==7,"Generated configuration incomplete"
                            assert all(page.locator("#budget-part-"+c).input_value() for c in ("cpu","motherboard","ram","gpu","storage","psu","case")),"Missing selected component"
                            assert host.locator(":scope > strong").count()==0,"Unquoted total shown"
                            page.wait_for_function("()=>{const el=document.querySelector('#budget-build-overview');const r=el.getBoundingClientRect();return document.activeElement===el && r.top>=50 && r.top<180}",timeout=10000)
                            info.update({"components":count,"unquotedTotalHidden":True,"resultsVisible":True})
                        elif name=="nordl-briefing":
                            page.locator("#daily").wait_for(timeout=20000)
                            for section in ("daily","weekly","us-grid","grid","gaps"):
                                assert page.locator("#"+section).count()==1,"Missing report section: "+section
                            assert page.locator('meta[name=robots]').get_attribute("content")=="noindex","Report indexing guard missing"
                            stamp=re.search(r"Briefing date (\d{4}-\d{2}-\d{2})",page.locator("header").inner_text())
                            assert stamp,"Report date missing"
                            today=datetime.now(timezone.utc)
                            age=(today.date()-date.fromisoformat(stamp.group(1))).days
                            assert age>=0,"Future report date"
                            if age>1 or (age and today.hour>=10):
                                issue("nordl_briefing_stale","Central briefing date "+stamp.group(1)+" has not advanced after daily publication window")
                            cards=page.locator("#daily article")
                            inv=cards.filter(has_text="Stockwatch inventory dated prices")
                            live=cards.filter(has_text="Combined current-only price coverage")
                            assert inv.count()==1 and live.count()==1,"Coverage report cards missing"
                            local_match=re.fullmatch(r"(\d+)\s*/\s*(\d+)",inv.locator("strong").inner_text())
                            live_match=re.fullmatch(r"(\d+)\s*/\s*(\d+)",live.locator("strong").inner_text())
                            assert local_match,"Local inventory count missing"
                            baseline,universe=map(int,local_match.groups())
                            assert 0<=baseline<=universe and universe>=521,"Expanded universe incorrect"
                            if not live_match:
                                issue("nordl_briefing_coverage_unavailable","Central briefing cannot validate current-only combined coverage")
                            else:
                                combined,reported_universe=map(int,live_match.groups())
                                assert reported_universe==universe and baseline<=combined<=universe,"Combined coverage does not reconcile"
                                info["combined"]=combined
                            weekly=re.search(r"Completed week · (\d{4}-\d{2}-\d{2}) to (\d{4}-\d{2}-\d{2})",page.locator("#weekly h2").inner_text())
                            assert weekly,"Completed weekly report date range missing"
                            first,last=map(date.fromisoformat,weekly.groups())
                            assert first.weekday()==0 and last.weekday()==6 and (last-first).days==6 and last<date.fromisoformat(stamp.group(1)),"Weekly period invalid"
                            info.update({"date":stamp.group(1),"ageDays":age,"baseline":baseline,"universe":universe,"weekStart":str(first),"weekEnd":str(last)})
                            page.locator("#daily").scroll_into_view_if_needed()
                        elif name=="stocks-delayed":
                            page.locator("#labDelayedFrame").wait_for(timeout=30000)
                            page.wait_for_function("()=>!document.querySelector('#labDelayedCoverage').textContent.startsWith('Checking')",timeout=15000)
                            status=page.locator("#labDelayedCoverage").inner_text()
                            info["coverage"]=status[:240]
                            if not status.startswith("Warning:") and not __import__("re").search(r"\d+ / (?:52[1-9]|5[3-9]\d|[6-9]\d\d|1000) combined dated listings",status):issue("stock_delayed_cohort_mismatch","Delayed-price summary does not show expanded research universe")
                            if status.startswith("Warning:"):issue("stock_delayed_coverage_unavailable",status[:240])
                            frame=page.frame_locator("#labDelayedFrame")
                            frame.locator("h1").wait_for(timeout=20000)
                            assert "coverage" in frame.locator("h1").inner_text().lower(),"Coverage source view failed"
                            page.locator("#labDelayedSource").select_option("cboe")
                            frame.locator("h1").filter(has_text="Cboe Europe").wait_for(timeout=20000)
                            info["cboeRows"]=frame.locator("tbody tr").count()
                            if not info["cboeRows"]:issue("stock_cboe_empty","Cboe source display contains no eligible observations")
                            assert page.locator(".sw-side").count()==1,"Stockwatch navigation lost"
                            page.locator("#labDelayedFrame").scroll_into_view_if_needed()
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
