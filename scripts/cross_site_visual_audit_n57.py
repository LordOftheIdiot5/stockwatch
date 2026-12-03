"""Read-only public browser audit across the Nordl sites. No secrets or data exports."""
import json,re,time
from pathlib import Path
from playwright.sync_api import sync_playwright
OUT=Path("visual-audit/n57-cross-site");OUT.mkdir(parents=True,exist_ok=True)
PAGES={
"hub-home":"https://nordl.dev/","hub-intelligence":"https://nordl.dev/intelligence/",
"energy-home":"https://energy.nordl.dev/","energy-expansion":"https://energy.nordl.dev/grid-supply.html","energy-us":"https://energy.nordl.dev/us-grid.html",
"stocks-home":"https://stocks.nordl.dev/","stocks-screener":"https://stocks.nordl.dev/stocks.html?coverage=all","stocks-themes":"https://stocks.nordl.dev/investment-themes.html","stocks-shipping":"https://stocks.nordl.dev/shipping.html","stocks-company":"https://stocks.nordl.dev/company.html?ticker=FRO.OL",
"leivro-home":"https://leivro.com/","leivro-pc":"https://leivro.com/hardware/budget-builder/","leivro-products":"https://leivro.com/products/","leivro-equipment":"https://leivro.com/equipment/","leivro-datasets":"https://leivro.com/datasets/"}
def audit(browser,name,url,width,theme):
    ctx=browser.new_context(viewport={"width":width,"height":900 if width>500 else 844},color_scheme=theme,device_scale_factor=1)
    page=ctx.new_page();errors=[]
    page.on("pageerror",lambda e:errors.append(str(e)[:250]))
    result={"page":name,"url":url,"width":width,"theme":theme}
    try:
        response=page.goto(url,wait_until="domcontentloaded",timeout=35000)
        page.wait_for_timeout(1600)
        result["status"]=response.status if response else None
        result["finalUrl"]=page.url
        result.update(page.evaluate("""()=>{const r=e=>{const b=e.getBoundingClientRect();return {x:Math.round(b.x),y:Math.round(b.y),width:Math.round(b.width),height:Math.round(b.height)}};const visible=e=>e&&e.getBoundingClientRect().width>0&&e.getBoundingClientRect().height>0;const all=[...document.querySelectorAll('h1,h2')].filter(visible);return {title:document.title,headings:all.slice(0,20).map(e=>({text:(e.textContent||'').trim().slice(0,110),...r(e)})),documentWidth:document.documentElement.scrollWidth,documentHeight:document.documentElement.scrollHeight,viewport:innerWidth,firstFoldInteractive:[...document.querySelectorAll('input,select,button,canvas,svg,table')].filter(e=>visible(e)&&e.getBoundingClientRect().top>=0&&e.getBoundingClientRect().top<innerHeight).length,brokenImages:[...document.images].filter(e=>e.complete&&!e.naturalWidth&&visible(e)).length,nav:[...document.querySelectorAll('aside,nav')].filter(visible).slice(0,6).map(r),theme:document.body.getAttribute('data-theme')}}"""))
        result["pageErrors"]=errors[:12]
        page.screenshot(path=str(OUT/f"{name}-{width}-{theme}.png"),timeout=20000,animations="disabled")
        result["screenshot"]=True
    except Exception as e:
        result["failure"]=type(e).__name__+": "+str(e).splitlines()[0][:240]
    finally:ctx.close()
    print("VISUAL_READBACK "+json.dumps(result,ensure_ascii=False),flush=True)
    return result
with sync_playwright() as p:
    browser=p.chromium.launch()
    results=[]
    for name,url in PAGES.items():
        for width,theme in ((1440,"dark"),(390,"light")):
            results.append(audit(browser,name,url,width,theme))
    browser.close()
(OUT/"report.json").write_text(json.dumps(results,indent=2,ensure_ascii=False)+"\n")
print("AUDIT_SUMMARY "+json.dumps({"captures":sum(x.get("screenshot",False) for x in results),"http200":sum(x.get("status")==200 for x in results),"overflow":sum(x.get("documentWidth",0)>x.get("viewport",0)+1 for x in results),"failures":sum("failure" in x for x in results)}))
