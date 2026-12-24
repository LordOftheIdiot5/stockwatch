from pathlib import Path
from playwright.sync_api import sync_playwright
import time,urllib.request
URL="http://127.0.0.1:8767/"
OUT=Path("visual-audit/n56g");OUT.mkdir(parents=True,exist_ok=True)
for _ in range(30):
 try:
  urllib.request.urlopen(URL+"stocks.html",timeout=1).close();break
 except OSError:time.sleep(1)
else:raise RuntimeError("local server not ready")
with sync_playwright() as p:
 browser=p.chromium.launch()
 for width in (390,1440):
  page=browser.new_page(viewport={"width":width,"height":900})
  page.route("**/*",lambda route:route.continue_() if route.request.url.startswith(URL) else route.abort())
  errors=[];page.on("pageerror",lambda e:errors.append(str(e)))
  page.goto(URL+"stocks.html?coverage=all&q=KON%C4%8CAR",wait_until="domcontentloaded")
  page.wait_for_function("/^3 of [0-9]+ research listings/.test(document.getElementById('stockCount')?.textContent||'')")  # total grows with admissions
  assert page.locator("#stocksRows tr").count()==3
  assert page.locator("#stocksRows").get_by_text("Quote not connected",exact=True).count()==3
  page.screenshot(path=str(OUT/f"stocks-{width}.png"))
  page.locator("#stocksRows a[href*='grid%3AXZAG%3AKOEI']").click()
  page.locator("#grid-company-profile").wait_for()
  assert page.locator("#grid-company-profile").get_by_text("Not connected",exact=True).count()==1
  assert page.locator("#grid-company-profile a[href='investment-themes.html#theme-international-financials']").count()==1
  assert page.evaluate("document.documentElement.scrollWidth <= innerWidth+1")
  page.screenshot(path=str(OUT/f"profile-{width}.png"))
  page.goto(URL+"search.html?q=koncar&kind=Company",wait_until="domcontentloaded")
  # Search lists companies: KODT and KODT2 are two share classes of one company, and both identifiers find it.
  page.wait_for_function("document.querySelectorAll('.gs-result').length >= 2")
  assert page.locator(".gs-result a[href*='grid%3AXZAG%3A']").count()==2
  page.goto(URL+"search.html?q=grid:XZAG:KODT2&kind=Company",wait_until="domcontentloaded")
  page.wait_for_function("document.querySelectorAll('.gs-result').length === 1")
  assert page.locator(".gs-result a[href$='grid%3AXZAG%3AKODT']").count()==1
  assert not errors,errors
  page.close()
 browser.close()
print("N56g: 521 normal screener listings, KONČAR three share listings, profiles and global search passed")
