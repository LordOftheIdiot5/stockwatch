"""Actual local source snapshots; six widths and both themes; no fixture values."""
import functools,http.server,json,threading
from pathlib import Path
from playwright.sync_api import sync_playwright
ROOT=Path(__file__).resolve().parents[1]
OUT=ROOT/"visual-audit"/"research-n77"
def housing(name):return json.loads((ROOT/"data"/f"housing-{name}.json").read_text(encoding="utf-8"))
def obs(doc,geo,building=None):return next(s["observations"] for s in doc["series"] if s["geo"]==geo and s.get("building")==building)
def number(v):return f"{v:,.2f}".rstrip("0").rstrip(".")
def main():
    rents,permits,income,burden=(housing(n) for n in ("rents-h119","permits-h119","income-h122","overburden-h122"))
    fi,no,se=(housing(f"completions-{c}-h125") for c in ("fi","no","se"))
    counts={"supply":rents["observationCount"]+permits["observationCount"],"homes":income["observationCount"]+burden["observationCount"],"built":sum(d["observationCount"] for d in (fi,no,se))}
    euro=lambda g:f"€{obs(income,g)[-1][1]:,.0f}"
    share=lambda g:f"{obs(burden,g)[-1][1]:.1f}%"
    last=lambda d,g,b:f"{obs(d,g,b)[-1][1]:,}"
    OUT.mkdir(parents=True,exist_ok=True)
    s=http.server.ThreadingHTTPServer(("127.0.0.1",0),functools.partial(http.server.SimpleHTTPRequestHandler,directory=str(ROOT)))
    threading.Thread(target=s.serve_forever,daemon=True).start()
    base=f"http://127.0.0.1:{s.server_port}/"
    try:
        with sync_playwright() as p:
            b=p.chromium.launch(headless=True,args=["--no-sandbox"])
            for width in (320,390,768,1024,1440,1920,2560):
                for theme in ("dark","light"):
                    c=b.new_context(viewport={"width":width,"height":920},reduced_motion="reduce")
                    c.add_init_script("if (!localStorage.getItem('stockwatch-theme')) localStorage.setItem('stockwatch-theme',"+json.dumps(theme)+")")
                    page=c.new_page();errors=[];page.on("pageerror",lambda e:errors.append(str(e)))
                    page.goto(base+"materials.html",wait_until="domcontentloaded")
                    page.locator("#rs-body tr").first.wait_for()
                    assert page.locator("#rs-summary strong").first.inner_text()=="479"
                    page.wait_for_function("document.getElementById('rs-overview-geo-count').textContent==='2,125' && document.getElementById('rs-overview-facility-count').textContent==='849'")
                    assert page.locator("#rs-overview-mineral-count").inner_text()=="479"
                    assert page.locator("#materials-overview-heading").bounding_box()["y"]<600
                    assert page.locator(".rs-overview-insight").get_by_text("Why it matters").is_visible()
                    if width in (390,1440,2560):page.screenshot(path=str(OUT/f"materials-opening-{width}-{theme}.png"),animations="disabled")
                    assert page.locator("#rs-chapter").input_value()=="COPPER"
                    assert page.locator("#rs-history-geo").is_enabled()
                    assert page.locator("#rs-history-status").inner_text().find("shorter than requested range")>=0
                    assert page.locator("#rs-history-chart circle").count()<=2
                    page.locator("#rs-chapter").select_option("LITHIUM")
                    assert page.locator("#rs-body tr").count()>0
                    assert page.evaluate("document.documentElement.scrollWidth<=innerWidth+3"),(width,theme,"materials overflow")
                    if width in (390,1440,2560):page.screenshot(path=str(OUT/f"materials-{width}-{theme}.png"),animations="disabled")
                    if width<=1050:page.locator(".sw-mobile-more summary").click()
                    nav=page.locator('.sw-side a[href="housing-v2.html"]') if width>1050 else page.locator('.sw-mobile-drawer a[href="housing-v2.html"]')
                    nav.click();page.wait_for_url("**/housing-v2.html")
                    page.wait_for_function("document.querySelector('#re-status').textContent.startsWith('Existing public source snapshots loaded')")
                    assert page.locator(".sw2-nav a[href='housing-v2.html'][aria-current='page']").count()==1
                    assert page.locator(".sw2-side-foot a[href='real-estate.html']").count()==1
                    # Continue all original classic research assertions on the retained route.
                    page.goto(base+"real-estate.html",wait_until="domcontentloaded")
                    page.locator("#rs-body tr").first.wait_for()
                    assert page.locator("#rs-summary strong").first.inner_text()=="33,474"
                    assert page.locator("#housing-overview-heading").bounding_box()["y"]<600
                    assert page.locator(".rs-overview-nav a[href='#housing-map']").is_visible()
                    if width in (390,1440,2560):page.screenshot(path=str(OUT/f"housing-opening-{width}-{theme}.png"),animations="disabled")
                    assert "Helsinki" in page.locator("#rs-body").inner_text() and "5,028" in page.locator("#rs-body").inner_text()
                    assert "EUR/m²" in page.locator("#rs-comparison-context").inner_text()
                    assert page.locator("#rs-map-pins g").count()==5
                    view=page.locator("#rs-city-map").get_attribute("viewBox")
                    assert float(view.split()[2])<151
                    page.locator("#rs-map-reset").click()
                    assert page.locator("#rs-city-map").get_attribute("viewBox")=="414 36 151 92"
                    assert page.locator('#rs-city-map image[href="brand/world-borders-ne50-v119c.svg"]').count()==1
                    page.locator("#rs-map-fit").click()
                    assert page.locator("#rs-city-map").get_attribute("viewBox")==view
                    page.locator("#rs-map-zoom-in").click()
                    assert float(page.locator("#rs-city-map").get_attribute("viewBox").split()[2])<float(view.split()[2])
                    page.locator("#rs-map-fit").click()
                    if width>=1024:
                        a=page.locator(".rs-housing-ranked").bounding_box();z=page.locator("#housing-map").bounding_box()
                        assert abs(a["y"]-z["y"])<5 and z["x"]>a["x"]
                    assert page.locator("#rs-city-map").bounding_box()["height"]<=331
                    page.locator("#rs-city").select_option(label="Helsinki")
                    assert page.locator("#rs-body tr").count()>=20
                    page.locator("#rs-dataset").select_option("EU")
                    assert page.locator("#rs-metric").input_value()!="price"
                    assert page.locator("#rs-body tr").count()>0
                    page.locator("#rs-dataset").select_option("FI")
                    page.locator("#rs-segment").select_option("Blocks of flats")
                    page.locator("#rs-metric").select_option("price")
                    page.locator("#rs-city").select_option("all")
                    page.locator("#rs-dataset").select_option("NO")
                    page.locator("#rs-segment").select_option("Multi-dwelling")
                    page.locator("#rs-metric").select_option("price-nok")
                    assert "101,568" in page.locator("#rs-body").inner_text()
                    assert page.locator("#rs-map-pins g").count()==11
                    pin=page.locator("#rs-map-pins g").filter(has=page.locator("title",has_text="Oslo - Oslove")).first
                    pin.focus();pin.press("Enter")
                    assert page.locator("#rs-city").input_value()=="0301"
                    assert page.locator("#rs-history-geo").input_value()=="0301"
                    assert page.locator("#rs-map-labels text").text_content()=="Oslo"
                    assert "101,568" in page.locator(".rs-city-current").inner_text()
                    assert page.locator("#rs-body tr").count()==7
                    page.locator("#rs-history-geo").select_option(label="Bergen")
                    assert page.locator("#rs-city").input_value()==page.locator("#rs-history-geo").input_value()
                    assert "Bergen" in page.locator("#rs-map-selected").inner_text()
                    assert page.locator('.mat-modules a[href="#housing-map"]').count()==1
                    assert page.locator('.mat-modules a[href="#historical-trends"]').count()==1
                    if width in (390,1440,2560):page.locator(".rs-housing-comparison").screenshot(path=str(OUT/f"norway-map-{width}-{theme}.png"))
                    page.locator("#rs-city").select_option("all")
                    page.locator("#rs-dataset").select_option("UK")
                    page.locator("#rs-segment").select_option("All property types")
                    page.locator("#rs-metric").select_option("price-gbp")
                    assert "545,579" in page.locator("#rs-body").inner_text()
                    assert page.locator("#rs-body tr").count()==20
                    assert page.locator("#rs-map-pins g").count()==13,("UK",page.locator("#rs-map-status").inner_text())
                    assert "GBP/dwelling" in page.locator("#rs-status").inner_text()
                    assert "Crown copyright" in page.locator("#rs-source").inner_text()
                    page.locator("#rs-city").select_option("E12000007")
                    assert page.locator("#rs-body tr").count()==121
                    page.locator('[data-history-range="10"]').click()
                    assert page.locator("#rs-history-chart circle").count()==121
                    assert "2016-09" in page.locator("#rs-history-status").inner_text()
                    assert "shorter than requested range" not in page.locator("#rs-history-status").inner_text()
                    page.locator('[data-history-range="1"]').click()
                    assert page.locator("#rs-history-chart circle").count()==13
                    page.locator('[data-history-range="10"]').click()
                    page.locator("#rs-metric").select_option("index-uk")
                    assert "Jan 2023=100" in page.locator("#rs-status").inner_text()
                    page.locator("#rs-dataset").select_option("SE")
                    page.locator("#rs-segment").select_option("permanent dwelling (no site leasehold rights)")
                    page.locator("#rs-metric").select_option("price-sek-thousands")
                    page.locator("#rs-city").select_option("all")
                    assert page.locator("#rs-body tr").count()==15
                    assert "8,850" in page.locator("#rs-body").inner_text()
                    assert page.locator("#rs-map-pins g").count()==14,("SE",page.locator("#rs-map-status").inner_text())
                    assert "1,000 SEK/dwelling" in page.locator("#rs-status").inner_text()
                    page.locator("#rs-city").select_option("0180")
                    assert page.locator("#rs-body tr").count()==6
                    page.locator("#rs-segment").select_option("building for seasonal and secondary use")
                    assert "6,841" in page.locator("#rs-body").inner_text()
                    page.locator("#rs-dataset").select_option("NOI")
                    page.locator("#rs-segment").select_option("Multi-dwelling")
                    page.locator("#rs-metric").select_option("index-no")
                    page.locator("#rs-city").select_option(label="Oslo including Bærum")
                    assert page.locator("#rs-body tr").count()==47
                    assert page.locator("#rs-history-chart circle").count()==41
                    page.locator("#rs-dataset").select_option("DK")
                    assert page.locator("#rs-segment").input_value()=="Owner-occupied apartments"
                    assert page.locator("#rs-metric").input_value()=="price-dkk"
                    assert page.locator("#rs-body tr").count()==15
                    assert "75,120" in page.locator("#rs-body").inner_text()
                    assert page.locator("#rs-map-pins g").count()==8,("DK",page.locator("#rs-map-status").inner_text())
                    assert "DKK/m²" in page.locator("#rs-status").inner_text()
                    pin=page.locator("#rs-map-pins g").filter(has=page.locator("title",has_text="København")).first
                    pin.focus();pin.press("Enter")
                    assert page.locator("#rs-city").input_value()=="101"
                    assert page.locator("#rs-body tr").count()==46
                    assert page.locator("#rs-history-chart circle").count()==41
                    page.locator('[data-history-range="5"]').click()
                    assert page.locator("#rs-history-chart circle").count()==21
                    page.locator('[data-history-range="10"]').click()
                    page.locator("#rs-metric").select_option("asking-initial-dkk")
                    assert "Initial asking" in page.locator("#rs-status").inner_text()
                    page.locator("#rs-dataset").select_option("NL")
                    assert page.locator("#rs-metric").input_value()=="price-eur-dwelling"
                    assert page.locator("#rs-body tr").count()==15
                    assert "630,621" in page.locator("#rs-body").inner_text()
                    assert "EUR/dwelling" in page.locator("#rs-status").inner_text()
                    assert page.locator("#rs-map-pins g").count()==10
                    assert "10 of 15" in page.locator("#rs-map-status").inner_text()
                    pin=page.locator("#rs-map-pins g").filter(has=page.locator("title",has_text="Amsterdam")).first
                    pin.focus();pin.press("Enter")
                    assert page.locator("#rs-city").input_value()=="GM0363"
                    page.locator("#rs-city").select_option("GM0363")
                    assert page.locator("#rs-body tr").count()==11
                    assert page.locator("#rs-history-chart circle").count()==11
                    assert page.locator("#rs-history-rows tr").count()==11
                    page.locator('[data-history-range="3"]').click()
                    assert page.locator("#rs-history-chart circle").count()==4
                    page.locator('[data-history-range="1"]').click()
                    assert page.locator("#rs-history-chart circle").count()==2
                    page.locator('[data-history-range="max"]').click()
                    assert page.locator("#rs-history-chart circle").count()==11
                    page.locator("#rs-dataset").select_option("FII")
                    page.locator("#rs-segment").select_option("Blocks of flats")
                    page.locator("#rs-city").select_option(label="Helsinki")
                    page.locator("#rs-metric").select_option("index-fi-real")
                    assert page.locator("#rs-history-chart circle").count()==47
                    page.locator('[data-history-range="5"]').click()
                    assert page.locator("#rs-history-chart circle").count()==21
                    page.locator('[data-history-range="10"]').click()
                    if width in (390,1440,2560):page.locator("#historical-trends").screenshot(path=str(OUT/f"housing-history-{width}-{theme}.png"))
                    page.locator("#mort-data-series").select_option("NO:2")
                    assert page.locator("#mort-data-status").inner_text().startswith("4,459 verified observations")
                    assert page.locator("#mort-data-latest").inner_text()=="5.39%"
                    assert page.locator("#mort-data-chart circle").count()==121
                    page.locator("#mort-data-range").select_option("5")
                    assert page.locator("#mort-data-chart circle").count()==61
                    page.locator("#mort-data-series").select_option("ECB:FI")
                    assert page.locator("#mort-data-latest").inner_text()=="3.39%"
                    page.locator("#mort-data-apply").click()
                    assert page.locator("#mort-rate").input_value()=="3.39"
                    assert "2026-10" in page.locator("#mort-scenario-source").inner_text()
                    assert page.locator("#mort-output").inner_text().startswith("€")
                    page.locator("#mort-data-series").select_option("NO:2")
                    page.locator("#mort-data-apply").click()
                    assert page.locator("#mort-currency").input_value()=="NOK"
                    assert page.locator("#mort-price").input_value()==""
                    page.locator("#mort-price").fill("3000000")
                    assert page.locator("#mort-output").inner_text().startswith("NOK ")
                    page.locator("#mort-currency").select_option("EUR")
                    page.locator("#mort-price").fill("300000")
                    page.locator("#mort-rate").fill("0")
                    assert "800" in page.locator("#mort-output").inner_text()
                    page.locator("#h119-type").select_option("rents")
                    page.locator("#h119-series").select_option("rents:NO")
                    assert page.locator("#h119-status").inner_text().startswith(f"{counts['supply']:,} observed index values")
                    assert page.locator("#h119-latest").inner_text()==number(obs(rents,"NO")[-1][1])
                    assert obs(rents,"NO")[-1][0] in page.locator("#h119-date").inner_text()
                    page.locator("#h119-range").select_option("1")
                    assert page.locator("#h119-chart circle").count()==13
                    page.locator("#h119-range").select_option("5")
                    assert page.locator("#h119-chart circle").count()==61
                    page.locator("#h119-type").select_option("permits")
                    assert page.locator("#h119-series").input_value()=="permits:NO"
                    assert page.locator("#h119-latest").inner_text()==number(obs(permits,"NO")[-1][1])
                    assert "ast renewed" in page.locator("#h119-source").inner_text()
                    assert obs(permits,"NO")[-1][0] in page.locator("#h119-date").inner_text()
                    page.locator("#h119-range").select_option("10")
                    assert page.locator("#h119-chart circle").count()>0
                    assert "2021 = 100" in page.locator("#h119-date").inner_text()
                    if width in (390,1440,2560):page.locator("#h119-workspace").screenshot(path=str(OUT/f"housing-supply-{width}-{theme}.png"))
                    page.locator("#h122-country").select_option("NO")
                    assert page.locator("#h122-status").inner_text().startswith(f"{counts['homes']:,} observed annual values")
                    assert page.locator("#h122-income-latest").inner_text()==euro("NO")
                    assert page.locator("#h122-overburden-latest").inner_text()==share("NO")
                    assert "ast renewed" in page.locator("#h122-income-renewed").inner_text()
                    assert obs(burden,"NO")[-1][0] in page.locator("#h122-aligned").inner_text()
                    assert page.locator("#h122-income-change").inner_text()=="Unavailable"
                    assert page.locator("#h122-overburden-change").inner_text()=="Unavailable"
                    page.locator("#h122-range").select_option("5")
                    assert page.locator("#h122-income-chart circle").count()==6
                    assert page.locator("#h122-overburden-chart circle").count()==6
                    page.locator("#h122-country").select_option("FI")
                    assert page.locator("#h122-income-latest").inner_text()==euro("FI")
                    assert page.locator("#h122-overburden-latest").inner_text()==share("FI")
                    page.locator("#h122-country").select_option("DK")
                    assert "source flag b" in page.locator("#h122-overburden-date").inner_text()
                    assert page.locator("#h122-overburden-change").inner_text()=="Unavailable"
                    page.locator("#h122-country").select_option("IS")
                    assert "2020" in page.locator("#h122-income-date").inner_text()
                    assert "2020" in page.locator("#h122-aligned").inner_text()
                    if width in (390,1440,2560):page.locator("#h122-workspace").screenshot(path=str(OUT/f"housing-affordability-{width}-{theme}.png"))
                    page.locator("#h125-country").select_option("NO")
                    assert page.locator("#h125-status").inner_text().startswith(f"{counts['built']:,} observed completion counts")
                    assert page.locator("#h125-geo option").count()==1
                    assert page.locator("#h125-building option").count()==21
                    assert page.locator("#h125-latest").inner_text()==last(no,"0","111")
                    assert "annual" in page.locator("#h125-date").inner_text()
                    page.locator("#h125-range").select_option("5")
                    assert page.locator("#h125-chart circle").count()==6
                    page.locator("#h125-building").select_option("124")
                    assert page.locator("#h125-latest").inner_text()==last(no,"0","124")
                    page.locator("#h125-country").select_option("FI")
                    assert page.locator("#h125-geo option").count()==20
                    assert page.locator("#h125-latest").inner_text()==last(fi,"SSS","SSS")
                    assert "ast renewed" in page.locator("#h125-source").inner_text()
                    assert obs(fi,"SSS","SSS")[-1][0].replace("M","-") in page.locator("#h125-date").inner_text()
                    assert page.locator("#h125-chart circle").count()==61
                    page.locator("#h125-range").select_option("max")
                    assert page.locator("#h125-chart circle").count()==len(obs(fi,"SSS","SSS"))
                    page.locator("#h125-geo").select_option("MK01")
                    assert page.locator("#h125-latest").inner_text()==last(fi,"MK01","SSS")
                    page.locator("#h125-country").select_option("SE")
                    assert page.locator("#h125-latest").inner_text()==last(se,"00","FLERBO")
                    assert page.locator("#h125-chart circle").count()==len(obs(se,"00","FLERBO"))
                    page.locator("#h125-geo").select_option("1480")
                    assert page.locator("#h125-latest").inner_text()==last(se,"1480","FLERBO")
                    assert "correction" in page.locator("#h125-scope").inner_text()
                    if width in (390,1440,2560):page.locator("#h125-workspace").screenshot(path=str(OUT/f"housing-completions-{width}-{theme}.png"))
                    assert page.evaluate("document.documentElement.scrollWidth<=innerWidth+3"),(width,theme,"housing overflow")
                    if width in (390,1440,2560):page.screenshot(path=str(OUT/f"housing-{width}-{theme}.png"),animations="disabled")
                    assert not errors,errors
                    c.close()
            page=b.new_page();page.route("**/data/housing-n77.json*",lambda route:route.abort())
            page.goto(base+"real-estate.html");page.get_by_text("Reviewed snapshot unavailable.",exact=False).wait_for();assert page.locator("#rs-body tr").count()==0;page.close()
            page=b.new_page();page.route("**/data/housing-mortgage-h113.json*",lambda route:route.abort());page.goto(base+"real-estate.html");page.locator("#mort-data-series").select_option("NO:2");assert "465 verified observations" in page.locator("#mort-data-status").inner_text();assert "Unavailable:" in page.locator("#mort-data-status").inner_text();assert page.locator("#mort-data-series option").count()==3;page.close()
            page=b.new_page();page.route("**/data/housing-rents-h119.json*",lambda route:route.abort());page.goto(base+"real-estate.html");page.locator("#h119-series").select_option("permits:NO");assert f"{permits['observationCount']:,} observed index values" in page.locator("#h119-status").inner_text();assert "Unavailable: Rental payments" in page.locator("#h119-status").inner_text();assert page.locator("#h119-type option").count()==1;page.close()
            page=b.new_page();page.route("**/data/housing-income-h122.json*",lambda route:route.abort());page.goto(base+"real-estate.html");page.locator("#h122-country").select_option("NO");assert f"{burden['observationCount']:,} observed annual values" in page.locator("#h122-status").inner_text();assert "Unavailable: Median disposable income" in page.locator("#h122-status").inner_text();assert page.locator("#h122-income-latest").inner_text()=="Unavailable";assert page.locator("#h122-overburden-latest").inner_text()==share("NO");page.close()
            page=b.new_page();page.route("**/data/housing-completions-fi-h125.json*",lambda route:route.abort());page.goto(base+"real-estate.html");page.locator("#h125-country").select_option("NO");assert f"{no['observationCount']+se['observationCount']:,} observed completion counts" in page.locator("#h125-status").inner_text();assert "Unavailable: Finland" in page.locator("#h125-status").inner_text();assert page.locator("#h125-latest").inner_text()==last(no,"0","111");assert page.locator("#h125-country option").count()==2;page.close()
            page=b.new_page();page.route("**/data/housing-completions-*-h125.json*",lambda route:route.abort());page.goto(base+"real-estate.html");page.get_by_text("Completion statistics unavailable.",exact=False).wait_for();assert page.locator("#h125-country").is_disabled();assert page.locator("#h125-chart circle").count()==0;page.close();b.close()
    finally:s.shutdown();s.server_close()
    print("N77_RESEARCH_BROWSER "+json.dumps({"views":28,"actualMineralRows":479,"actualHousingRows":33474,"sourceFailureFallback":True}))
if __name__=="__main__":main()
