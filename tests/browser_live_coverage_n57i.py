from playwright.sync_api import sync_playwright
from pathlib import Path
import json,re
OUT=Path("visual-audit/n57i");OUT.mkdir(parents=True,exist_ok=True)
with sync_playwright() as p:
 b=p.chromium.launch()
 for width in (390,1440):
  page=b.new_page(viewport={"width":width,"height":900})
  page.add_init_script("localStorage.setItem('stockwatch-theme','dark')")
  errors=[];page.on("pageerror",lambda e:errors.append(str(e)))
  response=page.goto("https://stocks.nordl.dev/",wait_until="domcontentloaded",timeout=45000)
  assert response.status==200
  host=page.locator("#n57c-live-coverage")
  host.wait_for(timeout=45000)
  host.get_by_text("Combined dated",exact=False).wait_for(timeout=20000)
  assert re.fullmatch(r"\d+ / 500",host.locator("strong").inner_text())
  assert host.get_by_text("UTC",exact=False).is_visible()
  assert page.evaluate("document.documentElement.scrollWidth<=innerWidth+3")
  assert not errors,errors
  page.screenshot(path=str(OUT/f"homepage-{width}.png"))
  print("LIVE_HOMEPAGE "+json.dumps({"width":width,"coverage":host.inner_text()}))
  page.close()
 b.close()
