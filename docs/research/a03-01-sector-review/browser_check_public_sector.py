"""Candidate public routes + isolated company intake. No held source inputs or provider calls."""
import json
from pathlib import Path
ROOT=Path(__file__).resolve().parents[3]
REVIEW="docs/research/a03-01-sector-review/"

def check_palette(page, theme, *, fallback=False):
    """Check actual rendered colors as well as the theme label."""
    def luminance(rgb):
        assert rgb.startswith("rgb("), rgb
        channels=[int(c)/255 for c in rgb[4:-1].split(",")]
        return sum(w*(v/12.92 if v<=.04045 else ((v+.055)/1.055)**2.4)
                   for w,v in zip((.2126,.7152,.0722),channels))
    palette=page.evaluate("""() => {
        const color = el => getComputedStyle(el).color;
        return [getComputedStyle(document.body).backgroundColor, color(document.body),
                color(document.querySelector('h1'))];
    }""")
    ground="rgb(245, 247, 251)" if fallback else "rgb(243, 247, 252)"
    assert palette[0]==(ground if theme=="light" else "rgb(10, 16, 27)"), (page.url,theme,palette)
    bg=luminance(palette[0])
    for color in palette[1:]:
        fg=luminance(color)
        assert (max(bg,fg)+.05)/(min(bg,fg)+.05)>=4.5, (page.url,theme,palette)
    if fallback:
        assert page.locator("html").get_attribute("data-theme") is None
    else:
        assert page.locator("html").get_attribute("data-theme")==theme
        assert page.locator(".market-mode").inner_text()==("Dark" if theme=="light" else "Light")

def run_public_sector(browser,base):
    manifest=json.loads((ROOT/"scripts/public-pages-manifest-v122.json").read_text())
    required={"road-rail-v2.html","medicine-v2.html","sw2/sector-public-v1.js","sw2/sector-public-v1.css","sw2/ssb-transport-public-v1.js","data/ssb-transport-public-v1.json"}
    assert required | {"data/medicine-public-v1.json","sw2/medicine-public-v1.js"} <= set(manifest["files"])
    assert not any(p.startswith(REVIEW) for p in manifest["files"])
    rows=[r for name in ("listing-coverage-v1.json","grid-listing-expansion-v1.json") for r in json.loads((ROOT/"data"/name).read_text())["records"]]
    ssb=json.loads((ROOT/"data/ssb-transport-public-v1.json").read_text())
    assert len(ssb["observations"])==150
    assert len({r["id"] for r in ssb["observations"]})==150
    groups={}
    for r in ssb["observations"]:
        k=json.dumps([r["source"],r["scope"],r["metric"],r["unit"],r["periodFrequency"],r["priceBasis"]],separators=(",",":"))
        groups.setdefault(k,[]).append(r)
    assert len(groups)==34
    for width,theme in ((w,t) for w in (1440,390,375,320) for t in ("dark","light")):
        page=browser.new_page(viewport={"width":width,"height":1000},reduced_motion="reduce",color_scheme=theme)
        page.route("**/*",lambda r:r.continue_() if r.request.url.startswith(base) else r.abort())
        for path,sectors in (("road-rail-v2.html",{"Construction"}),("medicine-v2.html",{"Pharma & medtech","Healthcare services"})):
            page.goto(base+"index.html")
            # All tools is the visible entry point at every homepage width.
            toggle=page.locator('.sw2-menu')
            assert toggle.is_visible()
            drawer=page.locator('#sw2-drawer')
            if not drawer.is_visible():
                toggle.click()
            assert drawer.locator('a:visible').count()==34
            drawer.locator("a[href='"+path+"']").click()
            page.wait_for_url(base+path)
            page.locator("#sp-list tbody tr").first.wait_for()
            expected=len({r["id"] for r in rows if r.get("sector") in sectors})
            assert page.locator("#sp-count").inner_text()==str(expected)
            assert page.locator("#sp-list tbody tr").count()==expected
            assert page.locator(".sw2-nav a").count()==34
            assert page.locator(".sw2-nav a[aria-current=page]").get_attribute("href")==path
            assert page.locator("input[type=file]").count()==0
            if path=="road-rail-v2.html":
                check_palette(page,"dark")
                if theme=="light":
                    page.locator(".market-mode").click()
            check_palette(page,theme)
            assert page.locator("#sp-list a").first.get_attribute("href").startswith("company-preview.html?id=")
            if path=="road-rail-v2.html":
                page.locator("#ssb-controls").wait_for(state="visible")
                assert page.locator("#ssb-total").inner_text()=="150"
                assert page.locator("#ssb-series option").count()==34
                assert page.locator("#ssb-road-kpi").inner_text()=="252.4 million tonnes"
                assert page.locator("#ssb-rail-kpi").inner_text()=="33,494,656 tonnes"
                assert page.locator("#ssb-passenger-kpi").inner_text()=="84,144,474 persons"
                for category in ("road","rail","freight","passenger"):
                    page.locator(f"[data-ssb-topic={category}]").click()
                    assert page.locator("#ssb-category").input_value()==category
                    assert 0<page.locator("#ssb-series option").count()<34
                page.locator("#ssb-category").select_option("all")
                page.locator("#ssb-frequency").select_option("quarter")
                assert page.locator("#ssb-series option").count()==14
                page.locator("#ssb-frequency").select_option("all")
                assert page.locator("#ssb-series option").count()==34
                for key,series in groups.items():
                    page.locator("#ssb-series").select_option(key)
                    page.locator("#ssb-range").select_option("all")
                    assert page.locator("#ssb-rows tr").count()==len(series)
                    assert page.locator("#ssb-source").inner_text().find("Statistics Norway")>=0
                    assert page.locator("#ssb-source a[href='https://creativecommons.org/licenses/by/4.0/']").count()==1
                    page.locator("#ssb-range").select_option("1")
                    latest=max(int(r["period"][:4]) for r in series)
                    assert page.locator("#ssb-rows tr").count()==sum(int(r["period"][:4])==latest for r in series)
                    assert page.evaluate("document.documentElement.scrollWidth <= innerWidth+1")
                assert page.locator("#ssb-chart svg").count()==1 or "unavailable" in page.locator("#ssb-chart").inner_text().lower()
            else:
                assert page.locator("#ssb-controls").count()==0
                page.locator("#med-price-content").wait_for(state="visible")
                assert page.locator("#med-total").inner_text()=="21"
                assert page.locator("#med-price-rows tr").count()==19
                assert page.locator("#med-comparison .sp-compare").count()==6
                assert page.locator("#med-events article").count()==2
                assert page.get_by_text("NCT04689828",exact=False).count()==1
                assert page.get_by_text("NCT04720157",exact=False).count()==1
                assert page.locator("#med-sources a[href='https://www.nationalarchives.gov.uk/doc/open-government-licence/version/3/']").count()==2
                page.locator("#med-product").select_option("Mounjaro KwikPen")
                assert page.locator("#med-price-rows tr").count()==12
                assert page.locator("#med-comparison .sp-compare").count()==6
                page.locator("#med-product").select_option("Ozempic")
                assert page.locator("#med-price-rows tr").count()==2
                assert page.locator("#med-comparison .sp-compare").count()==0
                page.locator("#med-product").select_option("all")
                assert page.locator("#med-price-rows tr").count()==19
                assert page.evaluate("document.documentElement.scrollWidth <= innerWidth+1")
            page.locator("#sp-search").fill("NO_MATCH_A03_FIXTURE")
            assert page.locator("#sp-list tbody tr").count()==0
            page.locator("#sp-search").fill("")
            assert page.locator("#sp-list tbody tr").count()==expected
            assert page.evaluate("document.documentElement.scrollWidth <= innerWidth+1")
        page.route("**/data/ssb-transport-public-v1.json",lambda r:r.abort())
        page.goto(base+"road-rail-v2.html")
        page.get_by_text("Official transport statistics unavailable.",exact=True).wait_for()
        assert page.locator("#ssb-controls").is_hidden()
        assert page.locator("#ssb-total").inner_text()=="Unavailable"
        page.unroute("**/data/ssb-transport-public-v1.json")
        page.route("**/data/medicine-public-v1.json",lambda r:r.abort())
        page.goto(base+"medicine-v2.html")
        page.get_by_text("Approved medicine research unavailable.",exact=True).wait_for()
        assert page.locator("#med-price-content").is_hidden()
        assert page.locator("#med-events").is_hidden()
        page.unroute("**/data/medicine-public-v1.json")
        page.goto(base+"aviation-v2.html")
        page.locator("#av-fuel-insights").wait_for(state="visible")
        assert page.locator("#av-latest").inner_text()=="$3.799"
        assert page.locator("#av-yoy").inner_text()=="+68.2%"
        assert page.locator("#av-mom").inner_text()=="-15.3%"
        av=json.loads((ROOT/"data/aviation-av01.json").read_text())
        fuel=next(x["observations"] for x in av["series"] if x["id"]=="EER_EPJK_PF4_RGC_DPG")
        for n in ("12","all"):
            page.locator(f"#av-range button[data-months='{n}']").click()
            values=fuel if n=="all" else fuel[-int(n):]
            expected="$"+format(sum(r["value"] for r in values)/len(values),".3f")
            assert page.locator("#av-average").inner_text()==expected
        assert page.evaluate("document.documentElement.scrollWidth <= innerWidth+1")
        check_palette(page,theme)
        page.goto(base+REVIEW+"company-intake.html")
        page.locator("#prepare").wait_for()
        page.wait_for_function("!document.getElementById('prepare').disabled")
        page.locator("[name=name]").fill("Synthetic intake fixture")
        page.locator("[name=kind]").select_option("unlisted")
        page.locator("[name=country]").fill("NO")
        page.locator("[name=registrationNumber]").fill("fixture-only")
        page.locator("[name=source]").fill("https://example.invalid/identity")
        page.locator("#prepare").click()
        assert "No admission or execution authorized" in page.locator("#intake-status").inner_text()
        assert not page.locator("#save-request").is_disabled()
        assert "price: not applicable" in page.locator("#intake-capabilities").inner_text()
        page.locator("[name=name]").fill("Changed input")
        assert page.locator("#save-request").is_disabled()
        assert page.evaluate("document.documentElement.scrollWidth <= innerWidth+1")
        page.close()
    run_expansion(browser,base)
    print("A03-04 public dashboard acceptance: 3 routes × 4 widths × 2 themes; 34 SSB series, 21 Medicine records, aviation fuel comparisons; filters/outages and held intake",flush=True)


def run_expansion(browser,base):
    public=json.loads((ROOT/"data/sector-expansion-a0305.json").read_text())
    expected={"medicine-v2.html":("medicine",12,6),"road-rail-v2.html":("road_rail",9,4),"aviation-v2.html":("aviation",20,2)}
    rows=[r for g in public["groups"] for r in g["rows"]]
    assert len(rows)==len({r["id"] for r in rows})==53
    assert all(r.get("comparisonEligible") is False for r in rows if "metric" in r)
    assert all("latitude" not in r and "longitude" not in r for r in rows)
    for width in (1440,390,375,320):
        for theme in ("dark","light"):
            page=browser.new_page(viewport={"width":width,"height":1000},color_scheme=theme)
            page.route("**/*",lambda r:r.continue_() if r.request.url.startswith(base) else r.abort())
            errors=[]
            page.on("pageerror",lambda e:errors.append(str(e)))
            for path,(sector,n,p) in expected.items():
                page.goto(base+path)
                page.locator("#sx-content").wait_for(state="visible")
                obs=[r for r in rows if "metric" in r and r.get("sector","medicine")==sector]
                projects=[r for r in rows if "name" in r and r.get("sector")==sector]
                assert len(obs)==n and len(projects)==p
                assert page.locator("#sx-rows tr").evaluate_all("(els)=>els.map(e=>e.dataset.recordId)")==[r["id"] for r in obs]
                assert page.locator("#sx-projects article").evaluate_all("(els)=>els.map(e=>e.dataset.recordId)")==[r["id"] for r in projects]
                page.locator("#sx-geo").select_option(obs[0]["geo"])
                assert page.locator("#sx-rows tr").count()==sum(r["geo"]==obs[0]["geo"] for r in obs)
                page.locator("#sx-geo").select_option("all")
                page.locator("#sx-metric").select_option(obs[0]["metric"])
                assert page.locator("#sx-rows tr").count()==sum(r["metric"]==obs[0]["metric"] for r in obs)
                page.locator("#sx-metric").select_option("all")
                page.locator("#sx-period").select_option(obs[0]["period"])
                assert page.locator("#sx-rows tr").count()==sum(r["period"]==obs[0]["period"] for r in obs)
                page.locator("#sx-period").select_option("all")
                page.locator("#sx-project-search").fill("NO_MATCH_FIXTURE")
                assert page.locator("#sx-project-empty").is_visible()
                page.locator("#sx-project-search").fill("")
                assert page.locator("#sx-projects article").count()==p
                page.locator("#sx-stage").select_option(projects[0].get("stage",projects[0].get("status")))
                assert page.locator("#sx-projects article").count()>=1
                page.locator("#sx-stage").select_option("all")
                assert page.locator("#sx-rows details").count()==n
                page.locator("#sx-rows details summary").first.click()
                assert page.locator("#sx-rows details[open] a").count()>=2
                assert page.locator(".sw2-nav a").count()==34
                assert page.evaluate("document.documentElement.scrollWidth <= innerWidth+1")
                if sector=="medicine":assert "Denmark 2023" in page.locator("#sx-note").inner_text() and "Finland" in page.locator("#sx-note").inner_text()
                if sector=="aviation":assert "not finished fuel import" in page.locator("#sx-note").inner_text()
            page.route("**/data/sector-expansion-a0305.json",lambda r:r.abort())
            page.reload()
            page.get_by_text("Approved expansion evidence unavailable.",exact=True).wait_for()
            assert page.locator("#sx-content").is_hidden()
            assert not errors,errors
            page.close()
    print("A03-05 53-row expansion: 24 route/theme/width combinations, filters, source drilldown, outage",flush=True)

def run_isolated_artifact():
    """Use the actual production artifact builder, not the broad repository server."""
    import functools,http.server,runpy,tempfile,threading
    from playwright.sync_api import sync_playwright
    builder=runpy.run_path(str(ROOT/"scripts/build_public_pages_v122.py"))
    manifest=json.loads((ROOT/"scripts/public-pages-manifest-v122.json").read_text())
    with tempfile.TemporaryDirectory(prefix="a03-public-") as directory:
        out=Path(directory)/"artifact"
        builder["build"](ROOT,out,manifest)
        private=[REVIEW+"company-intake.html",REVIEW+"consolidated-view.mjs","docs/research/a01-21-public-medicine-commercial/public-medicine-candidate.json","docs/research/lead-medicine-commercial-2026-12-11/medicine-approval.json","docs/research/lead-release-projection-2026-12-11/ssb-transport-candidate.json"]
        assert all(not (out/p).exists() for p in private)
        for asset in ("data/sector-expansion-a0305.json","sw2/sector-expansion-a0305.js"):
            assert (out/asset).read_bytes()==(ROOT/asset).read_bytes()
        server=http.server.ThreadingHTTPServer(("127.0.0.1",0),functools.partial(http.server.SimpleHTTPRequestHandler,directory=str(out)))
        threading.Thread(target=server.serve_forever,daemon=True).start()
        base=f"http://127.0.0.1:{server.server_port}/"
        try:
            with sync_playwright() as p:
                browser=p.chromium.launch()
                for width,theme in ((w,t) for w in (1440,320) for t in ("dark","light")):
                    page=browser.new_page(viewport={"width":width,"height":1000},color_scheme=theme,reduced_motion="reduce")
                    page.route("**/*",lambda r:r.continue_() if r.request.url.startswith(base) else r.abort())
                    errors=[]
                    page.on("pageerror",lambda e:errors.append(str(e)))
                    for route,selector,value in (("aviation-v2.html","#av-latest","$3.799"),("road-rail-v2.html","#ssb-total","150"),("medicine-v2.html","#med-total","21")):
                        response=page.goto(base+route)
                        assert response and response.status==200
                        page.wait_for_function("([s,v])=>document.querySelector(s)?.textContent===v",arg=[selector,value])
                        assert page.locator(".sw2-nav a").count()==34
                        assert page.evaluate("document.documentElement.scrollWidth <= innerWidth+1")
                        assert page.locator("input[type=file]").count()==0
                        page.locator("#sx-content").wait_for(state="visible")
                        assert page.locator("#sx-rows tr").count()=={"aviation-v2.html":20,"road-rail-v2.html":9,"medicine-v2.html":12}[route]
                        check_palette(page,"dark")
                        for choice in ("light","dark"):
                            page.locator(".market-mode").click()
                            check_palette(page,choice)
                            assert page.evaluate("localStorage.getItem('nordl.theme')")==choice
                            page.reload()
                            check_palette(page,choice)
                        # When the shared menu is unavailable, the OS palette is still usable.
                        page.route("**/sw2/menu-v2.js*",lambda r:r.abort())
                        page.reload()
                        check_palette(page,theme,fallback=True)
                        page.unroute("**/sw2/menu-v2.js*")
                    for path in private:
                        assert page.request.get(base+path).status==404
                        assert page.request.head(base+path).status==404
                    assert not errors,"Public artifact browser error"
                    page.close()
                browser.close()
        finally:
            server.shutdown();server.server_close()
    print("A03-04 isolated public artifact: 12 page/theme-width cases, 40 private GET/HEAD denials",flush=True)

if __name__=="__main__":
    run_isolated_artifact()
