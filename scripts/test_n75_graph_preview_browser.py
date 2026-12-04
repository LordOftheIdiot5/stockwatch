"""Review-only local graph render acceptance."""
import sys
from pathlib import Path
from playwright.sync_api import sync_playwright
root=Path(sys.argv[1]).resolve()
with sync_playwright() as pw:
    browser=pw.chromium.launch()
    try:
        for width in (1440,390):
            page=browser.new_page(viewport={"width":width,"height":900})
            errors=[]
            page.on("pageerror",lambda e:errors.append(str(e)))
            page.goto((root/"briefing.html").as_uri())
            graph=page.locator("#evidence-graph")
            assert graph.locator(".graph-story").count()==5
            assert graph.locator('[data-link-status="unresolved"]').count()==2
            assert "16 nodes · 13 relationships" in graph.inner_text()
            graph.locator("summary").first.click()
            assert graph.locator("details").first.get_attribute("open") is not None
            assert graph.locator("details").first.get_by_role("link",name="Evidence").count()>0
            graph.scroll_into_view_if_needed()
            assert page.evaluate("document.documentElement.scrollWidth<=innerWidth+1")
            assert not errors,errors
            page.screenshot(path=str(root/f"graph-{width}.png"))
            print(f"N75_GRAPH_BROWSER PASS {width}")
            page.close()
    finally:browser.close()
