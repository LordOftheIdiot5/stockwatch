"""Batch 2 preview acceptance: existing public data, desktop and mobile, no live external calls."""
import functools
import http.server
import json
import threading
from pathlib import Path
from playwright.sync_api import sync_playwright

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "workspace-previews"
OUT.mkdir(exist_ok=True)
PAGES = {
    "shipping-v2": ("shipping.html", "Global maritime atlas", "Ocean grain transport costs"),
    "commodities-v2": ("commodities.html", "Market references", "Official commodity-related history"),
    "materials-v2": ("materials.html", "Global mineral deposit geography", "Global facility evidence"),
    "housing-v2": ("real-estate.html", "Choose a housing market", "Mortgage financing"),
}
server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), functools.partial(http.server.SimpleHTTPRequestHandler, directory=str(ROOT)))
threading.Thread(target=server.serve_forever, daemon=True).start()
base = f"http://127.0.0.1:{server.server_port}/"
manifest = json.loads((ROOT / "scripts/public-pages-manifest-v122.json").read_text())["files"]
try:
    with sync_playwright() as p:
        browser = p.chromium.launch()
        for width in (1440, 375):
            home = browser.new_page(viewport={"width": width, "height": 1000}, reduced_motion="reduce")
            home.route("**/*", lambda r: r.continue_() if r.request.url.startswith(base) else r.abort())
            home.goto(base + "index.html")
            # The homepage globe loads scripts in sequence, even after window.load.
            home.wait_for_function("document.querySelector('#sw2-globe-frame')?.contentWindow?.NORDL_MAP_READY === true")
            links = home.locator(".sw2-nav a").evaluate_all("(xs)=>xs.map(x=>x.getAttribute('href'))")
            assert len(links) == len(set(links)) == 34, links
            assert all(n + ".html" in links for n in PAGES)
            assert all(classic not in links for classic, _, _ in PAGES.values())
            assert all((href+"index.html" if href.endswith("/") else href.split("#")[0].split("?")[0]) in manifest for href in links)
            home.close()
            for name, (classic, h1, h2) in PAGES.items():
                assert name + ".html" in manifest
                page = browser.new_page(viewport={"width": width, "height": 1000}, reduced_motion="reduce")
                errors = []
                page.on("pageerror", lambda e: errors.append(str(e)))
                page.route("**/*", lambda r: r.continue_() if r.request.url.startswith(base) else r.abort())
                page.goto(base + "index.html")
                # The homepage globe loads scripts in sequence, even after window.load.
                page.wait_for_function("document.querySelector('#sw2-globe-frame')?.contentWindow?.NORDL_MAP_READY === true")
                page.locator(".sw2-menu").click()
                page.locator("#sw2-drawer a[href='" + name + ".html']").click()
                assert page.url == base + name + ".html"
                page.wait_for_function("document.querySelector('#re-status').textContent.startsWith('Existing public source snapshots loaded')", timeout=25000)
                assert page.get_by_role("heading", name=h1, exact=True).count() == 1
                assert page.get_by_role("heading", name=h2, exact=True).count() == 1
                nav = page.get_by_role("navigation", name="Research sections")
                section_options = nav.locator("select option")
                assert section_options.count() == page.locator("#re-content > section.nk-card").count() + 1
                nav.locator("select").select_option(index=1)
                nav.get_by_role("button", name="Go", exact=True).click()
                assert page.locator("#re-content > section.nk-card").first.locator("h2").evaluate("(e)=>document.activeElement===e")
                page.evaluate("window.scrollTo(0,0)")
                page.screenshot(path=str(OUT / f"batch2-firstfold-{name}-{width}.png"))
                assert page.locator(".re-table").first.evaluate("(e)=>e.clientHeight<=461")
                assert page.locator(".re-table tbody").first.locator("tr").count() <= (10 if width==375 else 20)
                assert page.locator(".sw2-side-foot a[href='" + classic + "']").count() == 1
                links = page.locator(".sw2-nav a").evaluate_all("(xs)=>xs.map(x=>x.getAttribute('href'))")
                assert len(links) == len(set(links)) == 34, (name, links)
                assert page.locator(".sw2-nav a[aria-current=page]").get_attribute("href") == name + ".html"
                assert all(n + ".html" in links for n in PAGES)
                assert all(old not in links for old, _, _ in PAGES.values())
                assert page.locator(".sw2-side").is_hidden()
                assert page.locator(".research-context a[href='" + classic + "']").is_visible()
                page.locator(".sw2-menu").click()
                assert page.locator("#sw2-drawer").is_visible()
                assert page.locator("#sw2-drawer a:visible").count() == 34
                page.locator(".sw2-menu").click()
                assert page.locator("#re-content table tbody tr").count() > 0
                assert page.locator("#re-content svg.sw2-multi").count() > 0 if name in ("shipping-v2", "commodities-v2", "housing-v2") else True
                if name in ("shipping-v2", "materials-v2"):
                    assert page.locator(".re-map circle").count() > 0
                    page.locator("[data-location]").first.click()
                    assert page.locator(".re-map").get_attribute("viewBox") != "0 0 11391 4982"
                    page.locator("[data-reset]").click()
                    assert page.locator(".re-map").get_attribute("viewBox") == "0 0 11391 4982"
                if name == "materials-v2":
                    page.locator("[data-record]").first.click()
                    assert page.locator("[data-detail] dl dt").count() >= 40
                    facility = page.locator("section").filter(has=page.get_by_role("heading", name="Global facility evidence", exact=True))
                    assert "1,768" in facility.locator("[data-facility-count]").inner_text()
                    facility.locator("[data-m]").select_option("Lithium")
                    assert "124 source records" in facility.locator("[data-facility-count]").inner_text()
                    facility.locator("[data-q]").fill("ARG0049")
                    facility.locator("[data-record]").first.click()
                    detail = facility.locator("[data-detail]").inner_text()
                    assert "Minera Exar" in detail and "46.7" in detail and "-999" not in detail
                    facility.locator("[data-q]").fill("")
                    facility.locator("[data-m]").select_option("")
                if name == "shipping-v2":
                    layer = page.locator("[data-layer]")
                    assert layer.locator("option").count() == 6
                    assert page.locator(".re-cluster").count() > 0
                    page.locator(".re-cluster").first.click()
                    assert "grouped port references" in page.locator("[data-info]").inner_text()
                    page.locator("[data-reset]").click()
                    page.locator("[data-group]").select_option("nordic")
                    assert page.locator(".re-map").get_attribute("viewBox") != "0 0 11391 4982"
                    page.locator("[data-group]").select_option("")
                    layer.select_option("1")
                    assert page.locator(".re-map circle").count() > 0
                    assert "country" in page.locator("[data-locations]").inner_text().lower()
                    layer.select_option("4")
                    assert page.locator(".re-lane").count() == 2
                    layer.select_option("5")
                    assert page.locator(".re-map circle").count() == 0
                    assert "No permitted AIS" in page.locator("[data-info]").inner_text()
                    layer.select_option("0")
                    assert page.get_by_role("heading", name="What changed in maritime markets?", exact=True).count() == 1
                    assert page.get_by_role("heading", name="Documented company relationships", exact=True).count() == 1
                    assert page.get_by_role("heading", name="Nordic and European shipping pulse", exact=True).count() == 1
                    assert page.locator("[data-regional-table] tbody tr").count() >= 3
                    osv = page.locator("[data-osv-form]")
                    assert osv.locator("[data-osv-basis] option").count() > 0
                    assert osv.locator("[data-osv-source] a").count() == 1
                    osv.locator("[data-osv-rate]").fill("10000")
                    assumptions = {"serviceDays":10,"billableDays":8,"transitDays":2,"dailyOpex":1000,"fuelTonnesPerDay":2,"bunkerUsdPerTonne":500,"portCosts":3000,"otherCosts":1000,"commissionPct":5,"contingencyPct":10}
                    for key, value in assumptions.items():
                        osv.locator(f'input[name="{key}"]').fill(str(value))
                    osv.locator('button[type="submit"]').click()
                    assert "$45,200" in osv.locator("[data-osv-result]").inner_text()
                    osv.locator('input[name="billableDays"]').fill("11")
                    osv.locator('button[type="submit"]').click()
                    assert "must not exceed" in osv.locator("[data-osv-result]").inner_text()
                    voyage = page.locator("[data-voyage-mount]")
                    assert voyage.locator("input").count() == 15
                    values = {"ladenMiles": 2400, "ballastMiles": 1200, "speedLaden": 10, "speedBallast": 10, "portDays": 5, "cargoTonnes": 10000, "freightPerTonne": 20, "commissionPct": 0, "fuelLaden": 10, "fuelBallast": 10, "fuelPort": 0, "fuelPrice": 500, "portCosts": 10000, "otherVoyageCosts": 0, "dailyOpex": 1000}
                    for key, value in values.items():
                        voyage.locator(f'input[name="{key}"]').fill(str(value))
                    voyage.locator('button[type="submit"]').click()
                    assert "User-entered scenario" in voyage.locator("[data-voyage-output]").inner_text()
                    assert "5,750" in voyage.locator("[data-voyage-output]").inner_text()
                if name == "commodities-v2":
                    page.locator("[data-material-driver]").select_option("Aluminium")
                    assert "Norsk Hydro" in page.locator("[data-material-evidence]").inner_text()
                    page.locator("[data-material-driver]").select_option("Brent crude")
                    assert "Frontline" in page.locator("[data-material-evidence]").inner_text()
                    assert "not tanker freight" in page.locator("[data-material-evidence]").inner_text()
                    page.locator("[data-material-driver]").select_option("Gold")
                    assert "No reviewed company-driver link" in page.locator("[data-material-note]").inner_text()
                if name == "materials-v2":
                    page.locator("[data-material-driver]").select_option("Bauxite and alumina")
                    assert "Norsk Hydro" in page.locator("[data-material-evidence]").inner_text()
                    page.locator("[data-material-driver]").select_option("Lithium")
                    assert "No reviewed company-driver link" in page.locator("[data-material-note]").inner_text()
                    page.locator("[data-layer]").select_option("2")
                    assert page.locator(".re-district").count() == 4
                    assert page.locator(".re-map circle").count() == 0
                    page.locator("[data-layer]").select_option("0")
                    assert page.get_by_role("heading", name="Historical mineral trends", exact=True).count() == 1
                    assert page.locator("[data-chapter] option").count() > 0
                    page.locator("[data-chapter]").select_option("COPPER")
                    assert page.locator("[data-history] tbody tr").count() > 0
                if name == "housing-v2":
                    page.locator("[data-price]").fill("100000")
                    page.locator("[data-deposit]").fill("0")
                    page.locator("[data-rate]").fill("0")
                    page.locator("[data-term]").fill("25")
                    assert "333.33" in page.locator("[data-payment]").inner_text()
                    assert page.get_by_role("heading", name="European housing geography", exact=True).count() == 1
                    assert page.locator(".re-map circle").count() > 0
                    page.locator("[data-find]").fill("Helsinki")
                    page.locator("[data-locations]").get_by_role("button", name="Helsinki", exact=True).click()
                    selected_city = page.locator("#housing-series [data-city] option:checked").text_content()
                    latest = page.locator("#housing-series [data-latest]")
                    assert selected_city.startswith("Helsinki ·"), (selected_city, page.locator("[data-info]").inner_text(), errors)
                    assert latest.locator(".nk-label").first.text_content() == "Helsinki", (latest.inner_text(), errors)
                    assert latest.locator("strong").first.inner_text() not in ("Unavailable", "")
                    assert page.locator("#housing-series [data-chart] svg").count() == 1
                    assert "Selected Helsinki" in page.locator("[data-info]").inner_text()
                    select = page.locator("[data-country]")
                    select.select_option("NO")
                    page.locator("[data-metric]").select_option("price-nok")
                    page.locator("[data-type]").select_option("Multi-dwelling")
                    page.locator("[data-ranked] summary").click()
                    page.locator("[data-rank-period]").select_option("2026-Q3")
                    rank = page.locator("[data-rank-table]")
                    assert "NOK/m²" in page.locator("[data-rank-status]").inner_text()
                    assert "2026-Q3" in page.locator("[data-rank-status]").inner_text()
                    oslo = rank.get_by_role("button", name="Oslo - Oslove", exact=True)
                    assert "101,568" in oslo.locator("xpath=ancestor::tr").inner_text()
                    oslo.click()
                    assert "Oslo - Oslove" in page.locator("#housing-series [data-latest]").text_content()
                    assert page.locator("[data-city] option").count() > 0
                    assert page.locator("#re-content [data-latest]").first.inner_text().strip()
                assert page.evaluate("document.documentElement.scrollWidth <= innerWidth + 1"), (name, width)
                assert not errors, (name, width, errors)
                page.evaluate("window.scrollTo(0,0)")
                page.screenshot(path=str(OUT / f"batch2-{name}-{width}.png"), full_page=True)
                print(json.dumps({"page":name,"width":width,"documentHeight":page.evaluate("document.documentElement.scrollHeight")}))
                print(json.dumps({"page": name, "width": width, "menu": len(links), "status": "preview pass"}))
                page.close()
            for name, (classic, _, _) in PAGES.items():
                legacy = browser.new_page(viewport={"width": width, "height": 1000})
                legacy.route("**/*", lambda r: r.continue_() if r.request.url.startswith(base) else r.abort())
                response = legacy.goto(base + classic)
                assert response and response.status == 200, classic
                if width == 375:
                    legacy.locator(".sw-mobile-more summary").click()
                    nav = legacy.locator(".sw-mobile-drawer")
                else:
                    nav = legacy.locator(".sw-side .sw-nav")
                targets = nav.locator("a").evaluate_all("(xs)=>xs.map(x=>x.getAttribute('href'))")
                assert len(targets) == len(set(targets)) == 34, (classic,width,targets)
                assert all(n + ".html" in targets for n in PAGES), (classic,targets)
                assert all(old not in targets for old, _, _ in PAGES.values()), (classic,targets)
                legacy.close()
        browser.close()
finally:
    server.shutdown()
