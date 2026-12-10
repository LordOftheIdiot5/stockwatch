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
  page.wait_for_function("document.getElementById('stockCount')?.textContent.includes('of 522 research listings')")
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
  page.wait_for_function("document.querySelectorAll('.gs-result').length >= 3")
  assert page.locator(".gs-result a[href*='grid%3AXZAG%3A']").count()==3
  page.goto(URL+"search.html?q=BE0974303357&kind=Company",wait_until="domcontentloaded")
  page.wait_for_function("document.querySelectorAll('.gs-result a[href*=CENER]').length === 1")
  page.locator(".gs-result a[href*=CENER]").click()
  profile=page.locator("#grid-company-profile")
  profile.wait_for()
  assert profile.get_by_text("Not connected",exact=True).count()==1
  assert profile.get_by_text("BE0974303357",exact=True).count()==1
  assert profile.get_by_text("XATH / CENER",exact=True).count()==1
  assert page.evaluate("document.documentElement.scrollWidth <= innerWidth+1")
  assert profile.get_by_text("Secondary exchange evidence",exact=False).count()==1
  assert page.locator(".sw-company-delayed").count()==0
  page.screenshot(path=str(OUT/f"cenergy-{width}.png"))
  page.goto(URL+"stocks.html?coverage=all&q=Cenergy",wait_until="domcontentloaded")
  page.wait_for_function("document.getElementById('stockCount')?.textContent.includes('1 of 522 research listings')")
  assert page.get_by_text("frozen 521-listing price recovery benchmarks",exact=False).count()==1
  assert page.locator("#stocksRows a[href*='grid%3AXBRU%3ACENER']").count()==1
  assert page.locator("#stocksRows a[href*='BE0974303357-XBRU']").count()==1
  page.locator("#stocksRows a[href*='grid%3AXBRU%3ACENER']").click()
  page.locator("#grid-company-profile").wait_for()
  assert not errors,errors
  page.close()
 browser.close()
print("N56g: frozen 521 benchmark, 522 research listings, KONČAR and Cenergy profiles and global search passed")
