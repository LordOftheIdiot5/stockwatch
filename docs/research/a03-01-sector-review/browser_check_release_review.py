"""Synthetic review fixtures on actual Stockwatch pages. No held values or network access."""
import json
from pathlib import Path

REVIEW="docs/research/a03-01-sector-review/"
H={"publicationAuthorized":False}
SOURCE="https://example.invalid/evidence"
def file(name,data):
    return {"name":name+".json","mimeType":"application/json","buffer":json.dumps(data).encode()}
def run_review(browser,base,out):
    source={"id":"test","url":SOURCE,**H}
    project={"id":"project:fixture:road","name":"Synthetic road fixture","buyer":"Fixture buyer","sector":"road_construction","sourceIds":["test"],**H}
    proc={"id":"proc:fixture","projectId":project["id"],"sourceId":"test","status":"signed","contractorReported":"Synthetic contractor","amount":{"value":100,"currency":"NOK","classification":"contract_value_not_revenue","vat":"not_stated"},"eventDate":"2025-01-01",**H}
    road={"schemaVersion":1,"kind":"road_rail_procurement_research","sources":[source],"projects":[project],"procurement":[proc],**H}
    medicine={"schemaVersion":"A01-18-overlay-1","parent":"8ca10eb921f584243f26c9bc9b93215a735b6de5","prices":[{"id":"fixture","market":"NO","product":"Synthetic medicine fixture","currency":"NOK","priceType":"test historical tariff","amount":100,"currentPriceEligible":False,"source":SOURCE,**H}],"annualCostReferences":[],"reimbursementEvents":[],"projects":[],"procurements":[],"events":[],"candidates":[],**H}
    for width in (1440,390,375,320):
        page=browser.new_page(viewport={"width":width,"height":1000},reduced_motion="reduce")
        page.route("**/*",lambda r:r.continue_() if r.request.url.startswith(base) else r.abort())
        errors=[];page.on("pageerror",lambda e:errors.append(str(e)))
        for route,fixture,expected in (("road-rail-v2.html",road,"Synthetic road fixture"),("medicine-v2.html",medicine,"Synthetic medicine fixture")):
            response=page.goto(base+REVIEW+route)
            assert response and response.status==200
            page.locator("#content h2").first.wait_for()
            assert page.locator(".sw2-nav a").count()==34
            assert page.locator(".sw2-nav a[aria-current=page]").get_attribute("href")==REVIEW+route
            assert page.evaluate("document.documentElement.scrollWidth <= innerWidth+1"),route
            toggle=page.locator(".sw2-menu")
            assert toggle.is_visible()
            toggle.click()
            assert page.locator("#sw2-drawer a").count()==34
            toggle.click()
            toggle.press("Enter")
            field=page.locator("#sw2-drawer .menu-filter input")
            assert field.evaluate("e=>document.activeElement===e")
            links=page.locator("#sw2-drawer a:visible")
            expected_links=page.locator(".sw2-nav a").evaluate_all("aa=>aa.map(a=>a.getAttribute('href'))")
            assert len(set(expected_links))==34
            for query,href,wrapped in (
                ("ROAD & rail", REVIEW+"road-rail-v2.html", False),
                ("medicine", REVIEW+"medicine-v2.html", False),
                ("heatmap", "index.html#heatmap", True),
            ):
                field.fill(query)
                assert links.count()==1 and links.first.get_attribute("href")==href
                assert links.locator("span").count()==int(wrapped)
                field.press("Escape")
                assert not field.input_value()
                assert links.evaluate_all("aa=>aa.map(a=>a.getAttribute('href'))")==expected_links
            field.press("Escape")
            assert toggle.get_attribute("aria-expanded")=="false"
            assert toggle.evaluate("e=>document.activeElement===e")
            page.locator("#input").set_input_files(file("fixture",fixture))
            page.wait_for_function("document.getElementById('status').textContent.startsWith('Local review inputs loaded')")
            assert expected in page.locator("#content").inner_text()
            assert page.evaluate("document.documentElement.scrollWidth <= innerWidth+1"),route
            page.locator("#clear").click()
            assert expected not in page.locator("#content").inner_text()
            page.locator("#input").set_input_files(file("invalid",{"publicationAuthorized":True}))
            page.wait_for_function("document.getElementById('status').textContent.startsWith('Input rejected')")
            assert expected not in page.locator("#content").inner_text()
            assert not errors,errors
            page.evaluate("scrollTo(0,0)")
            page.screenshot(path=str(Path(out)/f"batch4-a03-review-{route}-{width}.png"))
        page.close()
    print("A03 synthetic review browser checks completed at 1440, 390, 375 and 320px")
