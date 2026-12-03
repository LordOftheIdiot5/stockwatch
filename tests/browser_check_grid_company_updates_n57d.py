from pathlib import Path
import urllib.request,time
from playwright.sync_api import sync_playwright
URL="http://127.0.0.1:8765/"
OUT=Path("visual-audit/n57d");OUT.mkdir(parents=True,exist_ok=True)
for _ in range(30):
 try:
  urllib.request.urlopen(URL+"news.html",timeout=1).close();break
 except OSError:time.sleep(1)
else:raise RuntimeError("local server not ready")
with sync_playwright() as p:
 browser=p.chromium.launch()
 for width in (390,1440):
  page=browser.new_page(viewport={"width":width,"height":900})
  page.route("**/*",lambda route:route.continue_() if route.request.url.startswith(URL) else route.abort())
  errors=[];page.on("pageerror",lambda e:errors.append(str(e)))
  page.goto(URL+"company.html?ticker=grid%3AXZAG%3AKOEI")
  section=page.locator("#grid-company-evidence")
  section.get_by_text("Original reported results",exact=False).wait_for()
  assert section.get_by_text("New orders",exact=True).count()==1
  assert section.get_by_text("Port of Rijeka",exact=False).count()==1
  assert page.evaluate("document.documentElement.scrollWidth<=innerWidth+1")
  page.screenshot(path=str(OUT/f"company-{width}.png"))
  page.goto(URL+"news.html?grid=grid%3AXZAG%3AKOEI")
  sel=page.get_by_role("combobox",name="Grid company",exact=True);sel.wait_for()
  assert sel.locator("option").count()==22
  assert sel.input_value()=="grid:XZAG:KOEI"
  assert page.locator("#grid-issuer-news").get_by_text("Port of Rijeka",exact=False).count()==1
  sel.select_option("grid:XNYS:GEV")
  assert page.locator("#grid-issuer-news").get_by_text("SEC filing metadata",exact=False).count()>0
  assert page.evaluate("document.documentElement.scrollWidth<=innerWidth+1")
  page.screenshot(path=str(OUT/f"news-{width}.png"))
  assert not errors,errors
  page.close()
 browser.close()
print("N57d: exact issuer news filters and direct financial evidence passed desktop/mobile")
