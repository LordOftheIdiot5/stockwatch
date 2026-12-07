from pathlib import Path
from playwright.sync_api import sync_playwright
import time, urllib.request
URL="http://127.0.0.1:8768/"
OUT=Path("visual-audit/n55")
OUT.mkdir(parents=True,exist_ok=True)
for _ in range(30):
    try:
        urllib.request.urlopen(URL+"investment-themes.html",timeout=1).close()
        break
    except OSError:
        time.sleep(1)
else:
    raise RuntimeError("local server not ready")
with sync_playwright() as p:
    browser=p.chromium.launch()
    for width in (390,1440,2560):
        for theme in ("light","dark"):
            page=browser.new_page(viewport={"width":width,"height":900},color_scheme=theme)
            page.route("**/*",lambda route:route.continue_() if route.request.url.startswith(URL) else route.abort())
            errors=[]
            page.on("pageerror",lambda e:errors.append(str(e)))
            page.goto(URL+"investment-themes.html",wait_until="domcontentloaded")
            assert page.locator("#theme-sectors").is_visible()
            assert page.locator("#theme-sectors .n91-sector-grid article").count()==12
            assert not page.locator("#theme-opportunity-radar").is_visible()
            assert page.locator("#theme-sectors .n91-sector-grid").get_by_text("Healthcare",exact=True).is_visible()
            assert page.evaluate("document.documentElement.scrollWidth <= innerWidth+1")
            page.screenshot(path=str(OUT/f"sector-hub-{width}-{theme}.png"))
            page.locator('a[data-theme-view="radar"]').click()
            page.locator("#theme-opportunity-radar").wait_for(state="visible")
            page.wait_for_function("document.querySelectorAll('#n86-results article').length === 2")
            assert page.locator("#theme-opportunity-radar").is_visible()
            assert page.locator(".n88-intro h1").is_visible()
            assert page.locator("#n86-context article").count()==4
            page.wait_for_function("document.querySelectorAll('#n99-results article').length > 0")
            assert "0 with verified valuation" in page.locator("#n99-summary").inner_text()
            assert page.locator("#n99-area option").count()==14
            page.locator("#n99-area").select_option("health")
            page.locator("#n99-query").fill("Novo Nordisk")
            assert page.locator("#n99-results article[data-listing-id='NOVO-B.CO']").count()==1
            assert "Valuation not verified" in page.locator("#n99-results").inner_text()
            page.locator("#n99-area").select_option("shipping")
            page.locator("#n99-query").fill("Höegh Autoliners")
            assert page.locator("#n99-results article[data-listing-id='HAUTO.OL']").count()==1
            page.locator("#n99-area").select_option("tech")
            page.locator("#n99-query").fill("NVIDIA")
            assert page.locator("#n99-results article[data-listing-id='XNAS:NVDA']").count()==1
            history=page.locator("#n99-results article[data-listing-id='XNAS:NVDA'] .n101-history")
            history.locator("summary").click()
            history.locator("tbody tr").first.wait_for()
            assert history.locator("tbody tr").count()>1
            history.locator("select").select_option("quarter")
            assert history.locator("tbody tr").count()>1
            assert "No estimated quarters or valuation" in history.inner_text()
            assert page.evaluate("document.documentElement.scrollWidth <= innerWidth+1")
            page.locator("#n99-area").select_option("property")
            page.locator("#n99-query").fill("")
            page.locator("#n99-stage").select_option("all")
            assert page.locator("#n99-results article").count()>0
            assert page.evaluate("document.documentElement.scrollWidth <= innerWidth+1")
            page.locator("#n99-area").select_option("all")
            page.locator("#n99-stage").select_option("evidence")
            page.screenshot(path=str(OUT/f"cross-sector-radar-{width}-{theme}.png"))
            page.screenshot(path=str(OUT/f"opening-{width}-{theme}.png"))
            page.locator('a[data-theme-view="companies"]').click()
            page.locator("#theme-companies").wait_for()
            page.wait_for_function("document.querySelectorAll('#n55-results article').length >= 28")
            assert page.locator("#n55-results article").count()==28
            assert page.locator("#n55-results").get_by_text("KONČAR Distribution and Special Transformers — preferred",exact=True).count()==1
            assert page.locator("a[href='themes-v2.html#theme-sectors'][aria-current='page']").count()>=1
            assert page.evaluate("document.documentElement.scrollWidth <= innerWidth+1")
            assert page.locator("body").get_attribute("data-theme")==theme
            page.screenshot(path=str(OUT/f"theme-{width}-{theme}.png"),full_page=True)
            page.locator("#n55-search").fill("NKT")
            assert page.locator("#n55-results article").count()==1
            page.locator("#n55-search").fill("")
            page.locator("#n55-category").select_option("cables")
            assert page.locator("#n55-results article").count()>=3
            page.locator("#n55-search").fill("no-such-company-xyz")
            assert page.locator("#n55-results article").count()==0
            radar_href="themes-v2.html#theme-opportunity-radar"
            radar_links=page.locator('.sw-links a[href="'+radar_href+'"], .sw-mobile-drawer a[href="'+radar_href+'"]')
            assert radar_links.count()>=2
            if width==390:
                page.locator(".sw-mobile-more>summary").click()
                page.locator('.sw-mobile-drawer a[href="'+radar_href+'"]').click()
            else:
                page.locator('.sw-links a[href="'+radar_href+'"]').click()
            page.wait_for_url("**/themes-v2.html#theme-opportunity-radar")
            page.locator("#theme-opportunity-radar").wait_for(state="visible")
            assert page.locator('.sw2-nav a[href="'+radar_href+'"][aria-current="location"]').count()==1
            # Continue every legacy research assertion on the retained classic route.
            page.goto(URL+"investment-themes.html#theme-opportunity-radar",wait_until="domcontentloaded")
            page.wait_for_function("location.hash === '#theme-opportunity-radar' && document.querySelectorAll('.sw-links a[aria-current=location]').length === 1 && document.querySelectorAll('.sw-mobile-drawer a[aria-current=location]').length === 1")
            assert page.locator('.sw-links a[href="'+radar_href+'"][aria-current="location"]').count()==1
            assert page.locator('.sw-mobile-drawer a[href="'+radar_href+'"][aria-current="location"]').count()==1
            page.locator("#n86-results article").first.wait_for()
            page.locator("#n86-stage").select_option("all")
            assert page.locator("#n86-results article").count()==8
            assert "7 with reported financial evidence" in page.locator("#n86-status").inner_text()
            assert "0 with verified valuation" in page.locator("#n86-status").inner_text()
            page.locator("#n86-stage").select_option("deep-dive")
            assert page.locator("#n86-results article").count()==2
            assert "KONČAR" in page.locator("#n86-results").inner_text()
            page.locator("#n86-query").fill("R&S")
            assert page.locator("#n86-results article").count()==1
            assert page.evaluate("document.documentElement.scrollWidth <= innerWidth+1")
            page.screenshot(path=str(OUT/f"radar-{width}-{theme}.png"),full_page=True)
            page.locator("#swTheme").click()
            assert page.locator("body").get_attribute("data-theme")!=theme
            assert not errors,errors
            page.close()
    page=browser.new_page()
    page.route("**/data/grid-evidence-registry-v1.json",lambda route:route.abort())
    page.goto(URL+"investment-themes.html#theme-companies",wait_until="domcontentloaded")
    page.wait_for_function("document.getElementById('n55-status').textContent.includes('unavailable')")
    assert page.locator("#n55-search").is_disabled()
    assert page.locator("a[href='stocks.html#grid-equipment-companies']").count()>=1
    browser.close()
print("N55: 6 viewport/theme combinations, exact 28 records, filters, theme and source fallback passed")
