from pathlib import Path
import time,urllib.request
from playwright.sync_api import sync_playwright
URL="http://127.0.0.1:8766/"
OUT=Path("visual-audit/n57b");OUT.mkdir(parents=True,exist_ok=True)
for _ in range(30):
 try:
  urllib.request.urlopen(URL+"investment-themes.html",timeout=1).close();break
 except OSError:time.sleep(1)
else:raise RuntimeError("local server not ready")
with sync_playwright() as p:
 browser=p.chromium.launch()
 for width in (390,1440,2560):
  for theme in ("light","dark"):
   page=browser.new_page(viewport={"width":width,"height":900},color_scheme=theme)
   page.add_init_script("localStorage.setItem('stockwatch-theme',"+repr(theme)+")")
   page.route("**/*",lambda route:route.continue_() if route.request.url.startswith(URL) else route.abort())
   errors=[];page.on("pageerror",lambda e:errors.append(str(e)))
   page.goto(URL+"investment-themes.html#theme-companies",wait_until="domcontentloaded")
   page.wait_for_function("document.querySelectorAll('#n55-results article').length===28")
   assert page.locator("body").get_attribute("data-theme")==theme
   assert page.locator("#theme-companies").is_visible()
   assert not page.locator("#theme-financials").is_visible()
   page.wait_for_function("(()=>{const r=document.querySelector(\'#theme-companies h2\').getBoundingClientRect();return r.top>=0 && r.bottom<600})()")
   assert page.locator("#theme-companies h2").bounding_box()["y"]<600
   assert page.evaluate("document.documentElement.scrollWidth<=innerWidth+1")
   page.screenshot(path=str(OUT/f"theme-{width}-{theme}.png"))
   page.locator("#n55-search").fill("NKT");assert page.locator("#n55-results article").count()==1
   page.locator("#n55-results details summary").click()
   page.locator("#n55-results a[href='#theme-international-financials']").click()
   page.locator("#theme-international-financials").wait_for()
   assert page.locator("#theme-financials").is_visible()
   page.goto(URL+"investment-themes.html#theme-drivers",wait_until="domcontentloaded")
   page.locator("#theme-drivers").wait_for()
   assert not page.locator("#theme-companies").is_visible()
   page.goto(URL+"stocks.html?coverage=all&q=KON%C4%8CAR",wait_until="domcontentloaded")
   page.wait_for_function("(()=>{const m=(document.getElementById('stockCount')?.textContent||'').match(/of (\\d+) research listings/);return !!m&&+m[1]>=521})()")  # 521 original listings plus onboarding admissions
   assert page.locator("#v4app").evaluate("(e)=>e.getBoundingClientRect().top")<500
   assert page.locator("body").get_attribute("data-theme")==theme
   assert page.locator("#stocksRows tr").count()==3
   assert page.evaluate("document.documentElement.scrollWidth<=innerWidth+1")
   page.screenshot(path=str(OUT/f"screener-{width}-{theme}.png"))
   assert not errors,errors
   page.close()
 browser.close()
print("N57b: company-first theme, deep links, search, screener first-fold, 6 viewport/theme combinations passed")
