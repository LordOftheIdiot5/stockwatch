"""Verify the explicitly opted-in, staged public evidence projection."""
import sys,json
from pathlib import Path
from playwright.sync_api import sync_playwright
root=Path(sys.argv[1]).resolve()
assert json.loads((root/"briefing.json").read_text())["publication"]=="public_aggregate_noindex"
with sync_playwright() as pw:
    browser=pw.chromium.launch()
    try:
        for width in (1440,390):
            page=browser.new_page(viewport={"width":width,"height":900})
            errors=[];page.on("pageerror",lambda e:errors.append(str(e)))
            page.goto((root/"briefing.html").as_uri())
            panel=page.locator("#public-evidence-paths")
            assert panel.locator(".public-path").count()==3
            assert panel.locator("ol li").count()==4
            assert page.locator("#evidence-graph,.graph-story").count()==0
            assert page.locator('meta[name=robots]').get_attribute("content")=="noindex"
            assert "listed parent reference" in panel.inner_text()
            assert "NKT" not in panel.inner_text() and "Infineon" not in panel.inner_text()
            assert page.evaluate("document.documentElement.scrollWidth<=innerWidth+1")
            assert not errors,errors
            panel.scroll_into_view_if_needed();page.screenshot(path=str(root/f"public-paths-{width}.png"))
            print(f"N75_PUBLIC_PATHS PASS {width}")
            page.close()
    finally:browser.close()
