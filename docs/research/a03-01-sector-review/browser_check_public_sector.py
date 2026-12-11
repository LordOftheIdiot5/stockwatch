"""Candidate public routes + isolated company intake. No held source inputs or provider calls."""
import json
from pathlib import Path
ROOT=Path(__file__).resolve().parents[3]
REVIEW="docs/research/a03-01-sector-review/"
def run_public_sector(browser,base):
    manifest=json.loads((ROOT/"scripts/public-pages-manifest-v122.json").read_text())
    required={"road-rail-v2.html","medicine-v2.html","sw2/sector-public-v1.js","sw2/sector-public-v1.css"}
    assert required <= set(manifest["files"])
    assert not any(p.startswith(REVIEW) for p in manifest["files"])
    rows=[r for name in ("listing-coverage-v1.json","grid-listing-expansion-v1.json") for r in json.loads((ROOT/"data"/name).read_text())["records"]]
    for width in (1440,375):
        page=browser.new_page(viewport={"width":width,"height":1000},reduced_motion="reduce")
        page.route("**/*",lambda r:r.continue_() if r.request.url.startswith(base) else r.abort())
        for path,sectors in (("road-rail-v2.html",{"Construction"}),("medicine-v2.html",{"Pharma & medtech","Healthcare services"})):
            page.goto(base+"index.html")
            if width==375:
                page.locator(".sw2-menu").click()
                nav="#sw2-drawer"
            else:nav=".sw2-nav"
            page.locator(nav+" a[href='"+path+"']").click()
            page.wait_for_url(base+path)
            page.locator("#sp-list tbody tr").first.wait_for()
            expected=len({r["id"] for r in rows if r.get("sector") in sectors})
            assert page.locator("#sp-count").inner_text()==str(expected)
            assert page.locator("#sp-list tbody tr").count()==expected
            assert page.locator(".sw2-nav a").count()==32
            assert page.locator(".sw2-nav a[aria-current=page]").get_attribute("href")==path
            assert page.locator("input[type=file]").count()==0
            assert page.locator("#sp-list a").first.get_attribute("href").startswith("company-preview.html?id=")
            page.locator("#sp-search").fill("NO_MATCH_A03_FIXTURE")
            assert page.locator("#sp-list tbody tr").count()==0
            page.locator("#sp-search").fill("")
            assert page.locator("#sp-list tbody tr").count()==expected
            assert page.evaluate("document.documentElement.scrollWidth <= innerWidth+1")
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
    print("A03 public shell and intake checks: two sector routes and held intake at two widths",flush=True)
