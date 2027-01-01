"""N58 rendered production checks; append findings to the existing incident report."""
import argparse, functools, http.server, json, re, threading, math, hashlib
from urllib.parse import urlparse,parse_qs,quote
from pathlib import Path
from datetime import datetime,timezone,date,timedelta
ROOT=Path(__file__).resolve().parents[1]
OUT=Path("visual-audit/n58")
US_GENERATION_FIELDS=("solarWithoutStorageMW","solarWithStorageMW","windWithoutStorageMW","windWithStorageMW")
DK_GENERATION_FIELDS=("OnshoreWindPower","OffshoreWindPower","SolarPower")
US_GENERATION_CORE=("CISO","ERCO","ISNE","MISO","NYIS","PJM","SWPP")
def generation_expected(doc,area):
    """Independently derive the exact source's hourly intervals; no inferred missing data."""
    def stamp(v):
        t=datetime.fromisoformat(v.replace("Z","+00:00"))
        assert t.utcoffset()==timedelta(0),"non-UTC source time"
        return t
    def number(v):
        return type(v) in (int,float) and math.isfinite(v) and abs(v)<=2e6
    hour=timedelta(hours=1)
    if area.startswith("US-"):
        assert doc["source"]=="U.S. Energy Information Administration, Form EIA-930"
        gen=doc["renewableGeneration"]
        assert gen["date"]==doc["date"] and gen["sourceSha256"]==doc["sourceSha256"]
        assert gen["units"]=="MW" and gen["dataStatus"]=="preliminary_reported_values"
        rows=next(a["hourly"] for a in gen["authorities"] if a["code"]==area[3:])
        latest=datetime.combine(date.fromisoformat(doc["date"])+timedelta(days=1),datetime.min.time(),timezone.utc)
        assert len(rows)==24
        assert [stamp(r["hourEndingUtc"]) for r in rows]==[latest-(23-i)*hour for i in range(24)]
        values=[[r[k] for k in US_GENERATION_FIELDS] for r in rows]
        collected=stamp(doc["retrievedAt"])
    else:
        fi=area=="FI"
        assert doc["provider"]==("fingrid" if fi else "energinet")
        assert doc["license"]=="https://creativecommons.org/licenses/by/4.0/"
        fields=("value",) if fi else DK_GENERATION_FIELDS
        step=timedelta(minutes=3) if fi else hour
        samples={}
        for r in doc["rows"]:
            if r["id"]!=("181" if fi else area):continue
            t=stamp(r["time"]);end=stamp(r["endTime"])
            assert end-t==step and t not in samples and t.timestamp()%step.total_seconds()==0
            if fi:assert r["datasetId"]==181 and r["unit"]=="MW"
            else:assert all(doc["units"][k]=="MWh" for k in fields)
            samples[t]=[r[k] for k in fields]
        latest=(max(samples)+step).replace(minute=0,second=0,microsecond=0)
        values=[]
        n=int(hour/step)
        for i in range(24):
            end=latest-(23-i)*hour
            intervals=[samples.get(end-hour+j*step) for j in range(n)]
            values.append([sum(x[k] for x in intervals)/n if all(x is not None and number(x[k]) for x in intervals) else None for k in range(len(fields))])
        collected=stamp(doc["generated"])
    assert all(v is None or number(v) for row in values for v in row)
    assert latest<=datetime.now(timezone.utc)+timedelta(minutes=2)
    return latest,collected,values

def generation_total(samples):
    """Match the public 24-hour card. Hourly cells retain their own precision."""
    if not samples:
        return "Nothing reported"
    if len(samples) != 24:
        return "Incomplete"
    total = sum(samples)
    if abs(total) >= 1000:
        from decimal import Decimal, ROUND_HALF_UP
        gwh = Decimal(str(total / 1000)).quantize(Decimal("0.1"), rounding=ROUND_HALF_UP)
        return f"{gwh:,.1f} GWh"
    # JavaScript Math.round resolves ties toward positive infinity.
    whole = math.floor(total)
    if total - whole >= 0.5:
        whole += 1
    return "-0 MWh" if whole == 0 and total < 0 else f"{whole:,} MWh"


def open_generation(page, diagnostic):
    diagnostic["stage"] = "generation-open"
    panel = page.locator("#renew-generation[open]")
    if not panel.count():
        page.locator("#renew-generation > summary").click(timeout=20000)
    assert panel.count() == 1, "Hourly generation did not open"
    diagnostic["stage"] = "generation-ready"
    page.wait_for_function("()=>document.querySelector('#gen-area')?.disabled===false",timeout=30000)


def check_generation(page,responses,width,issue,diagnostic):
    open_generation(page, diagnostic)
    diagnostic["stage"] = "generation-sources"
    sources={}
    for provider,path in (("dk","energinet-v1.json"),("fi","fingrid-v1.json"),("us","us-grid-v1.json")):
        # The control enables after the first provider responds. Wait for each remaining input.
        if path not in responses:
            page.wait_for_event("response", predicate=lambda r: urlparse(r.url).path.endswith("/"+path), timeout=15000)
        response=responses.get(path)
        assert response and response.ok,"Generation input unavailable: "+path
        sources[provider]=response.json()
    diagnostic["stage"] = "generation-validate"
    coverage={}
    for area in ("DK1","DK2","FI",*("US-"+a for a in US_GENERATION_CORE)):
        provider="us" if area.startswith("US-") else "fi" if area=="FI" else "dk"
        latest,collected,values=generation_expected(sources[provider],area)
        page.locator("#gen-area").select_option(area)
        page.wait_for_function("()=>document.querySelector('#gen-status')?.textContent.trim().length > 0", timeout=15000)
        status=page.locator("#gen-status").inner_text()
        assert "Latest completed source hour: "+latest.strftime("%Y-%m-%d %H:%M UTC") in status,area+" wrong source hour"
        assert "collected "+collected.strftime("%Y-%m-%d %H:%M UTC") in status,area+" wrong collection timestamp"
        rows=page.locator("#gen-rows tr").evaluate_all("(rows)=>rows.map(r=>Array.from(r.cells,c=>c.textContent))")
        assert len(rows)==24,area+" hourly table incomplete"
        def numeric(text,v):
            if v is None:return text=="Unavailable"
            try:return abs(float(text.replace(",",""))-v)<=0.005001
            except ValueError:return False
        for i,(r,v) in enumerate(zip(rows,values)):
            end=latest-timedelta(hours=23-i)
            assert r[0]==end.strftime("%Y-%m-%d %H:%M UTC") and len(r)==len(v)+2,area+" hourly table alignment"
            assert all(numeric(t,x) for t,x in zip(r[1:-1],v)),area+" hourly value mismatch"
        cards=page.locator("#gen-kpis article")
        charts=page.locator("#gen-chart article")
        counts=[]
        assert cards.count()==charts.count()==len(values[0]),area+" series missing"
        for j in range(len(values[0])):
            samples=[r[j] for r in values if r[j] is not None]
            counts.append(len(samples))
            card=cards.nth(j)
            assert f"{len(samples)}/24 hours" in card.inner_text(),area+" coverage mismatch"
            total=card.locator("strong").inner_text()
            assert total == generation_total(samples),area+" daily total mismatch"
            chart=charts.nth(j)
            assert chart.locator("svg rect").count()==len(samples),area+" chart missing or fabricated intervals"
            if not samples:assert "No reported hourly values" in chart.inner_text()
        required=[counts[0],counts[2]] if provider=="us" else counts
        assert any(required),area+" no reported generation"
        age=(datetime.now(timezone.utc)-latest).total_seconds()/3600
        if age>(72 if provider=="us" else 6):
            issue("energy_generation_stale_"+provider,f"{area}: latest source hour {latest.isoformat()}, {age:.1f}h old")
        if min(required)<24:
            issue("energy_generation_partial_"+provider,f"{area}: required generation series {required}/24 hours")
        coverage[area]={"sourceHour":latest.isoformat(),"collected":collected.isoformat(),"reportedHours":counts}
        if area in ("DK1","FI","US-CISO"):
            page.locator("#gen-chart").scroll_into_view_if_needed()
            page.screenshot(path=str(OUT/f"generation-{area}-{width}.png"),timeout=15000,animations="disabled")
    return coverage

def check_inventory(page,width,info,diagnostic):
    diagnostic["stage"]="inventory-open"
    if not page.locator("#renew-inventory[open]").count():
        page.locator("#renew-inventory > summary").click(timeout=20000)
    assert page.locator("#renew-inventory[open]").count()==1,"Inventory did not open"
    diagnostic["stage"]="inventory-ready"
    page.wait_for_function("()=>document.querySelector('#renew-source')?.disabled===false",timeout=20000)
    diagnostic["stage"]="inventory-validate"
    assert page.locator("#enNav a[href='solar-wind.html'][aria-current='page']").count()==1,"Renewables sidebar entry missing"
    data=page.evaluate("async()=>{const r=await fetch('data/solar-wind-v1.json',{cache:'no-store'});if(!r.ok)throw Error('inventory unavailable');return r.json()}")
    assert data["schema_version"]==1 and len(data["sources"])==3 and {s["id"] for s in data["sources"]}=={"wri","eia","repd"},"Invalid renewable sources"
    diagnostic["stage"]="inventory-controls"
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
    info.update({"sourceCounts":source_counts,"status":page.locator("#renew-status").inner_text()[:180],"sourceFilter":True})


def viewport_failure(info,responses,errors,error):
    # Never include an exception, request URL or page error in a public incident.
    failure=dict(info)
    failure["reason"]=("timeout" if isinstance(error,TimeoutError) or type(error).__name__=="TimeoutError"
                       else "validation" if isinstance(error,AssertionError) else "load" if error else "javascript")
    failure["jsErrors"]=min(len(errors),99)
    inventory=responses.get("solar-wind-v1.json")
    if inventory is not None:
        failure["inventoryHttp"]=inventory.status
    return failure


def grouped_issues(findings):
    unique={}
    for issue in findings:
        code=issue["code"]
        if code not in unique:
            unique[code]=dict(issue)
        elif code in ("energy-renewables_render","energy-renewables_js"):
            unique[code]["message"]=(unique[code]["message"]+" / "+issue["message"])[:300]
        else:
            unique[code]=issue
    return list(unique.values())


def audit(stock_base="https://stocks.nordl.dev/",energy_base="https://energy.nordl.dev/",local=False,leivro_base="https://leivro.com/",nordl_base="https://nordl.dev/"):
    from playwright.sync_api import sync_playwright
    OUT.mkdir(parents=True,exist_ok=True)
    findings=[]; measured=[]; failures=[]
    def issue(code,message):findings.append({"code":code,"severity":"warning","message":message})
    with sync_playwright() as p:
        browser=p.chromium.launch(headless=True,args=["--no-sandbox"])
        try:
            # The classic overview moved to workspace.html when the new overview became the front page.
            pages=[("stocks-front",stock_base),("stocks-home",stock_base+"workspace.html"),("stocks-terminal",stock_base+"terminal.html?research=heatmap")]
            if not local:
                pages.insert(0,("energy-home",energy_base))
                pages.extend([("leivro-products",leivro_base+"products/"),("leivro-pc",leivro_base+"no/pc-bygger/"),("stocks-delayed",stock_base+"terminal.html?research=prices"),("nordl-briefing",nordl_base+"intelligence/"),("energy-renewables",energy_base+"solar-wind.html?old=1"),("leivro-detail",leivro_base+"products/detail/?id=pc%3Aofficial%3Aamd-ryzen-7-7800x3d"),("stocks-company",stock_base+"company.html?ticker=grid%3AXETR%3AENR")])
            for name,page_url in pages:
                for width in ((1440,390) if name.startswith("leivro-") or name in ("stocks-delayed","nordl-briefing","energy-renewables","stocks-company") else (1920,1440,390)):
                    page=browser.new_page(viewport={"width":width,"height":900},reduced_motion="reduce")
                    errors=[];page.on("pageerror",lambda e:errors.append(str(e)[:160]))
                    source_responses={}
                    diagnostic={"page":name,"width":width,"stage":"navigation"}
                    if name=="energy-renewables":
                        page.on("response",lambda r:source_responses.update({r.url.split("?")[0].rsplit("/",1)[-1]:r}) if r.url.split("?")[0].rsplit("/",1)[-1] in ("energinet-v1.json","fingrid-v1.json","us-grid-v1.json","solar-wind-v1.json") else None)
                    try:
                        assert (name,page_url) in pages,"Viewport navigation target changed"
                        response=page.goto(page_url,wait_until="domcontentloaded",timeout=35000)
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
                            check_inventory(page,width,info,diagnostic)
                            info["generation"]=check_generation(page,source_responses,width,issue,diagnostic)
                            page.locator("#renew-kpis").scroll_into_view_if_needed()
                        elif name=="stocks-front":
                            # New front page: the map of tracked companies, the key numbers and the news panel render.
                            # The globe is the default view; the market-moves map (these dots) is one click away.
                            moves=page.locator('.sw2-views button[data-view="moves"]')
                            if moves.count():moves.first.click()
                            page.locator(".sw2-map-svg .dot").first.wait_for(timeout=30000)
                            dots=page.locator(".sw2-map-svg .dot").count()
                            if dots<100:issue("stock_front_map_sparse",f"Front-page map shows {dots} companies at {width}px")
                            assert page.locator("#sw2-kpis .sw2-kpi").count()>=5,"Front-page key numbers missing"
                            page.locator("#sw2-news-list li").first.wait_for(timeout=30000)
                            info.update({"mapDots":dots})
                        elif name=="stocks-home":
                            page.locator(".sw116c-overview-grid").wait_for(timeout=30000)
                            page.locator("#overviewMacroPlot svg").wait_for(timeout=30000)
                            # Match the accepted V116f gate: wait for the real coverage
                            # map, then the font/layout settling point. Do not retry
                            # selectively on an out-of-limit heatmap measurement.
                            page.locator(".sw110e-world").wait_for(timeout=30000)
                            page.wait_for_function("()=>!document.fonts || document.fonts.status==='loaded'",timeout=15000)
                            page.evaluate("()=>new Promise(resolve=>requestAnimationFrame(()=>requestAnimationFrame(resolve)))")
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
                            for market,host in (("NO","www.prisjakt.no"),("SE","www.prisjakt.nu")):
                                links=cards.locator('[data-purchase-market="'+market+'"]')
                                assert links.count()==total,"Missing regional purchase searches"
                                assert visible.first.locator('[data-purchase-market="'+market+'"]').is_visible(),"Purchase search hidden"
                                assert all(urlparse(u).hostname==host and urlparse(u).scheme=="https" for u in links.evaluate_all("(links)=>links.map(a=>a.href)")),"Unexpected purchase source"
                            assert visible.first.get_by_text("Retailer search only",exact=False).is_visible(),"Unverified offer label missing"
                            info.update({"models":total,"visible":visible.count(),"pagination":True,"search":True,"regionalSearches":total*2})
                            page.locator("#mp52-count").scroll_into_view_if_needed()
                        elif name=="leivro-detail":
                            ident="pc:official:amd-ryzen-7-7800x3d"
                            response=page.request.get(leivro_base+"products/detail/workspace.json",timeout=15000)
                            assert response.ok,"Product photo manifest unavailable"
                            manifest=response.json()
                            grant=manifest["images"][ident]
                            assert grant["path"]=="/assets/product-images/amd-ryzen-7-7800x3d.webp","Exact photo identity mismatch"
                            assert "CC0 1.0" in grant["attribution"] and urlparse(grant["rights_reference"]).hostname=="commons.wikimedia.org","Photo rights missing"
                            photo=page.locator("#lv27-detail img[src='"+grant["path"]+"']")
                            photo.wait_for(timeout=20000)
                            page.wait_for_function("()=>document.querySelector('#lv27-detail img')?.naturalWidth===720 && document.querySelector('#lv27-detail img')?.naturalHeight===720",timeout=15000)
                            assert "7800X3D" in photo.get_attribute("alt"),"Photo alt identity missing"
                            credit=page.locator("#lv27-detail .lv27-art")
                            assert "CC0 1.0" in credit.inner_text(),"Photo credit not rendered"
                            assert credit.locator("a").get_attribute("href")==grant["rights_reference"],"Photo rights link mismatch"
                            asset=page.request.get(leivro_base.rstrip("/")+grant["path"],timeout=15000)
                            assert asset.ok and hashlib.sha256(asset.body()).hexdigest()=="ed906a90bbd342d513090c13553a4d392824f11e28e199cfc81fa7a0db1a48ad","Photo bytes differ from reviewed asset"
                            searches=manifest.get("purchase_searches",{})
                            assert isinstance(searches,dict) and len(searches)>=223,"Product detail purchase manifest incomplete"
                            for entry,markets in searches.items():
                                assert set(markets)=={"NO","SE"},"Incorrect regional search scope"
                                for market,host in (("NO","www.prisjakt.no"),("SE","www.prisjakt.nu")):
                                    # Leivro #212 uses one encoded search term on the regional host.
                                    search_url=markets[market]
                                    terms=parse_qs(urlparse(search_url).query,keep_blank_values=True).get("search",[])
                                    assert len(terms)==1 and terms[0].strip(),"Missing or repeated search term"
                                    expected_url=f"https://{host}/search?search="+quote(terms[0],safe="")
                                    assert search_url==expected_url,"Unexpected purchase search URL"
                            panel=page.locator("#lv27-detail .lv27-purchase-panel")
                            assert panel.locator("a[data-purchase-market]").count()==2,"Missing product detail retailer search links"
                            for market,href in searches[ident].items():
                                link=panel.locator('[data-purchase-market="'+market+'"]')
                                assert link.is_visible() and link.get_attribute("href")==href,"Product purchase source mismatch"
                                assert link.get_attribute("referrerpolicy")=="no-referrer","Missing referrer protection"
                            assert "retailer search only" in panel.inner_text() and "No verified current price" in panel.inner_text(),"Missing purchase limitations"
                            info.update({"detailPurchaseEntries":len(searches),"detailPurchaseSearches":sum(len(x) for x in searches.values()),"detailPurchaseJourney":True})
                            info.update({"exactPhoto":True,"photoBytes":len(asset.body()),"sourceEntry":ident})
                            photo.scroll_into_view_if_needed()
                            second_id="pc:official:amd-ryzen-5-7600"
                            second=manifest["images"][second_id]
                            assert second["path"]=="/assets/product-images/amd-ryzen-5-7600.webp","Second photo identity mismatch"
                            assert "CC0 1.0" in second["attribution"] and urlparse(second["rights_reference"]).hostname=="commons.wikimedia.org","Second photo rights missing"
                            assert page.goto(leivro_base+"products/detail/?id=pc%3Aofficial%3Aamd-ryzen-5-7600",wait_until="domcontentloaded").ok
                            second_photo=page.locator("#lv27-detail img[src='"+second["path"]+"']")
                            second_photo.wait_for(timeout=20000)
                            page.wait_for_function("()=>document.querySelector('#lv27-detail img')?.naturalWidth===720 && document.querySelector('#lv27-detail img')?.naturalHeight===720",timeout=15000)
                            alt=second_photo.get_attribute("alt")
                            assert "7600" in alt and "7600X" not in alt,"Second photo exact identity missing"
                            credit=page.locator("#lv27-detail .lv27-art")
                            assert "CC0 1.0" in credit.inner_text() and credit.locator("a").first.get_attribute("href")==second["rights_reference"],"Second photo rights attribution missing"
                            asset2=page.request.get(leivro_base.rstrip("/")+second["path"],timeout=15000)
                            assert asset2.ok and hashlib.sha256(asset2.body()).hexdigest()=="f2989a61830e0c6daa60183ac1091fb3a56ff4fb29987489fa52bd10f6c3c7a2","Second photo bytes differ"
                            assert page.locator("#lv27-detail .lv27-purchase-panel a[data-purchase-market]").count()==2,"Second photo purchase journey missing"
                            info.update({"secondExactPhoto":True,"secondPhotoBytes":len(asset2.body()),"approvedPhotoEntries":len(manifest["images"])})
                            second_photo.scroll_into_view_if_needed()
                            third_id="pc:official:amd-ryzen-9-9950x"
                            third=manifest["images"][third_id]
                            assert third["path"]=="/assets/product-images/amd-ryzen-9-9950x.webp","Third photo identity mismatch"
                            assert third["license"]=="CC-BY-4.0" and third["attribution_author"]=="4300streetcar","Third photo attribution missing"
                            asset3=page.request.get(leivro_base.rstrip("/")+third["path"],timeout=15000)
                            assert asset3.ok and hashlib.sha256(asset3.body()).hexdigest()=="023b32bb64bc8b7f26904ce6bb32bdcf4c7a7511e42ddae1a9bc03c4e7ff0f3f","Third photo bytes differ"
                            assert page.goto(leivro_base+"products/detail/?id=pc%3Aofficial%3Aamd-ryzen-9-9950x",wait_until="domcontentloaded").ok
                            page.locator("#lv27-detail img[src='"+third["path"]+"']").wait_for(timeout=20000)
                            page.wait_for_function("()=>document.querySelector('#lv27-detail img')?.naturalWidth===720 && document.querySelector('#lv27-detail img')?.naturalHeight===720",timeout=15000)
                            credit=page.locator("#lv27-detail .lv27-art")
                            assert "4300streetcar" in credit.inner_text() and "CC BY 4.0" in credit.inner_text() and "converted to WebP" in credit.inner_text()
                            assert credit.locator("a[href='https://creativecommons.org/licenses/by/4.0/']").count()==1
                            assert credit.locator("a[href*='oldid=1236482951']").count()==1
                            assert page.locator("#lv27-detail .lv27-purchase-panel a[data-purchase-market]").count()==2
                            info.update({"thirdExactPhoto":True,"thirdPhotoBytes":len(asset3.body())})
                            ids="pc%3Aofficial%3Aamd-ryzen-7-7800x3d%2Cpc%3Aofficial%3Aamd-ryzen-5-7600%2Cpc%3Aofficial%3Aamd-ryzen-9-9950x"
                            assert page.goto(leivro_base+"products/compare/?ids="+ids,wait_until="domcontentloaded").ok
                            selected=page.locator("#lv157-selected")
                            page.wait_for_function("()=>document.querySelectorAll('#lv157-selected img').length===3 && [...document.querySelectorAll('#lv157-selected img')].every(x=>x.complete&&x.naturalWidth===720)",timeout=25000)
                            assert selected.locator(".lv157-selected-item").count()==3
                            assert selected.locator("a[data-purchase-market]").count()==6
                            assert selected.locator("a[href='https://creativecommons.org/licenses/by/4.0/']").count()==1
                            toggle=page.locator("#lv75-differences")
                            all_count=page.locator("#lv157-matrix tbody tr").count()
                            toggle.check()
                            differences=page.locator("#lv157-matrix tbody tr").count()
                            assert 0<differences<all_count,"Comparison filter failed"
                            toggle.uncheck()
                            assert page.locator("#lv157-matrix tbody tr").count()==all_count
                            assert page.evaluate("document.documentElement.scrollWidth<=innerWidth+3"),"Comparison layout overflow"
                            assert "AMD AMD" not in selected.inner_text() and "AMD AMD" not in page.locator("#lv157-matrix").inner_text(),"Duplicate manufacturer labels"
                            assert selected.get_by_text("Search only · no verified offer or price.",exact=True).count()==3,"Missing compact purchase limitation"
                            def luminance(rgb):
                                v=[int(x)/255 for x in re.findall(r"\d+",rgb)]
                                assert len(v)==3,"Unexpected computed color"
                                return sum(k*(x/12.92 if x<=.04045 else ((x+.055)/1.055)**2.4) for x,k in zip(v,(.2126,.7152,.0722)))
                            original_theme=page.evaluate("document.documentElement.dataset.theme")
                            ratios={}
                            try:
                                for theme in ("light","dark"):
                                    page.evaluate("(t)=>document.documentElement.dataset.theme=t",theme)
                                    th=page.locator("#lv157-matrix tbody th").first
                                    actual=th.evaluate("e=>[getComputedStyle(e).color,getComputedStyle(e).backgroundColor]")
                                    a,b=sorted(map(luminance,actual))
                                    ratio=(b+.05)/(a+.05)
                                    assert ratio>=4.5,f"Comparison {theme} contrast {ratio:.2f} below 4.5"
                                    assert (b>.65 if theme=="light" else a<.12),"Unexpected comparison theme colors"
                                    ratios[theme]=round(ratio,2)
                                    page.locator("#lv157-matrix").evaluate("e=>e.scrollIntoView({block:'start'})")
                                    page.screenshot(path=str(OUT/f"leivro-comparison-matrix-{theme}-{width}.png"),timeout=15000,animations="disabled")
                            finally:
                                page.evaluate("(t)=>{if(t===null)delete document.documentElement.dataset.theme;else document.documentElement.dataset.theme=t}",original_theme)
                            info["comparisonContrast"]=ratios
                            info["comparisonCompactCards"]=True
                            selected.scroll_into_view_if_needed()
                            page.screenshot(path=str(OUT/f"leivro-comparison-{width}.png"),timeout=15000,animations="disabled")
                            page.locator("#lv75-clear").click()
                            assert selected.locator(".lv157-selected-item").count()==0
                            assert page.locator("#lv157-selected-count").inner_text()=="0/4"
                            info.update({"comparisonJourney":True,"comparisonProducts":3,"comparisonSearchLinks":6,"comparisonAllFields":all_count,"comparisonFilteredFields":differences})
                        elif name=="stocks-company":
                            ident="grid:XETR:ENR"
                            panel=page.locator(".sw-company-delayed")
                            panel.wait_for(timeout=25000)
                            assert panel.locator("iframe").count()==0,"Company external source loaded without opt-in"
                            panel.get_by_role("button",name="Load source price").click()
                            frame=panel.locator("iframe")
                            assert frame.get_attribute("sandbox")=="","Company source sandbox removed"
                            panel.locator("select").select_option("cboe")
                            u=urlparse(frame.get_attribute("src"))
                            assert u.scheme=="https" and u.hostname=="stockwatch-nasdaq-display.gauchovidar.workers.dev" and u.path=="/cboe" and parse_qs(u.query)=={"listing":[ident]},"Incorrect exact-listing price scope"
                            view=panel.frame_locator("iframe")
                            view.locator("h1").filter(has_text="Cboe Europe").wait_for(timeout=25000)
                            rows=view.locator("tbody tr")
                            assert rows.count()<=1,"Company source includes unrelated listing rows"
                            if rows.count()==0:issue("stock_company_source_empty","Siemens Energy exact-listing source contains no eligible observation")
                            else:assert "ENR" in rows.first.inner_text() or "Siemens Energy" in rows.first.inner_text(),"Incorrect listing in company source"
                            info.update({"exactListing":ident,"sourceRows":rows.count(),"optIn":True})
                            panel.scroll_into_view_if_needed()
                        elif name=="leivro-pc":
                            page.wait_for_function("document.getElementById('budget-start-build') && !document.getElementById('budget-start-build').disabled",timeout=30000)
                            page.locator("#budget-region").select_option("NO")
                            page.locator("#budget-start-build").click()
                            host=page.locator("#budget-build-overview")
                            host.wait_for(timeout=15000)
                            count=host.locator("ul.n57k-build-list>li").count()
                            # Seven selected parts plus the CPU cooler row Leivro added on 2026-12-21.
                            assert count==8,f"Generated configuration incomplete ({count} rows, expected 8)"
                            assert all(page.locator("#budget-part-"+c).input_value() for c in ("cpu","motherboard","ram","gpu","storage","psu","case")),"Missing selected component"
                            assert host.locator(":scope > strong").count()==0,"Unquoted total shown"
                            page.wait_for_function("()=>{const el=document.querySelector('#budget-build-overview');const r=el.getBoundingClientRect();return document.activeElement===el && r.top>=50 && r.top<180}",timeout=10000)
                            info.update({"components":count,"unquotedTotalHidden":True,"resultsVisible":True})
                        elif name=="nordl-briefing":
                            page.locator("#daily").wait_for(timeout=20000)
                            for section in ("daily","weekly","us-grid","grid","gaps"):
                                assert page.locator("#"+section).count()==1,"Missing report section: "+section
                            assert page.locator('meta[name=robots]').get_attribute("content")=="noindex","Report indexing guard missing"
                            stamp=re.search(r"Briefing date (\d{4}-\d{2}-\d{2})",page.locator("main header.ic-header").inner_text())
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
                            paths=page.locator("#public-evidence-paths")
                            assert paths.count()==1,"Public evidence section missing"
                            assert paths.locator(".public-path").count()==3,"Public evidence story scope changed"
                            assert paths.locator("ol li").count()==4,"Evidence path steps changed"
                            assert page.locator("#evidence-graph,.graph-story,[data-link-status]").count()==0,"Review-only graph exposed"
                            text=paths.inner_text()
                            assert all(name in text for name in ("Astor Enerji","Siemens Energy","Hitachi Ltd.")),"Missing reviewed company relationship"
                            assert "NKT" not in text and "Infineon" not in text,"Unresolved reference promoted"
                            links=paths.locator('a[href^="https://"]').evaluate_all("(links)=>links.map(a=>a.href)")
                            assert len(links)==9 and all(urlparse(u).scheme=="https" for u in links),"Evidence destination missing"
                            info.update({"publicEvidenceStories":3,"publicEvidenceSteps":4,"reviewGraphIsolated":True})
                            paths.scroll_into_view_if_needed()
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
                        if errors and name=="energy-renewables":
                            failures.append(viewport_failure(diagnostic,source_responses,errors,None))
                            issue(name+"_js",f"{width}px: JavaScript error")
                        else:
                            if errors:issue(name+"_js",f"JavaScript error at {width}px: "+errors[0])
                            measured.append(info)
                    except Exception as e:
                        if name=="energy-renewables":
                            failure=viewport_failure(diagnostic,source_responses,errors,e)
                            failures.append(failure)
                            issue(name+"_render",f"{width}px: {failure['stage']} {failure['reason']}")
                            if errors:issue(name+"_js",f"{width}px: JavaScript error")
                        else:
                            issue(name+"_render",f"{width}px: {type(e).__name__}: {str(e).splitlines()[0][:180]}")
                    finally:
                        try:page.screenshot(path=str(OUT/f"{name}-{width}.png"),timeout=15000,animations="disabled")
                        except Exception:pass
                        page.close()
        finally:browser.close()
    # One incident code per defect, retaining individual viewport diagnostics in artifacts.
    result={"issues":grouped_issues(findings),"measurements":measured,"failures":failures}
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
    d["metrics"]["browserFailures"]=result.get("failures",[])
    if d["status"]!="critical" and result["issues"]:d["status"]="degraded"
    report.write_text(json.dumps(d,indent=2)+"\n")
if __name__=="__main__":main()
