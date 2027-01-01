"""N75: read-only rendered public experience audit, no credentials or private sites.
Run on demand; use existing scheduled production monitor for routine alerts.
"""
import json, re, time
from pathlib import Path
from datetime import datetime, timezone
from urllib.parse import urlsplit
from playwright.sync_api import sync_playwright
OUT=Path("visual-audit/n75-system")
PAGES={
"hub-home":"https://nordl.dev/","hub-intelligence":"https://nordl.dev/intelligence/",
"energy-home":"https://energy.nordl.dev/","energy-atlas":"https://energy.nordl.dev/#atlas","energy-expansion":"https://energy.nordl.dev/grid-supply.html","energy-us":"https://energy.nordl.dev/us-grid.html","energy-renewables":"https://energy.nordl.dev/solar-wind.html?old=1",
"stocks-home":"https://stocks.nordl.dev/","stocks-screener":"https://stocks.nordl.dev/stocks.html?coverage=all","stocks-themes":"https://stocks.nordl.dev/investment-themes.html","stocks-shipping":"https://stocks.nordl.dev/shipping.html","stocks-company":"https://stocks.nordl.dev/company.html?ticker=FRO.OL","stocks-unlisted":"https://stocks.nordl.dev/unlisted.html","stocks-news":"https://stocks.nordl.dev/news.html","stocks-terminal":"https://stocks.nordl.dev/terminal.html","stocks-intelligence":"https://stocks.nordl.dev/intelligence.html","stocks-health":"https://stocks.nordl.dev/health.html",
"leivro-home":"https://leivro.com/","leivro-pc":"https://leivro.com/hardware/budget-builder/","leivro-products":"https://leivro.com/products/","leivro-equipment":"https://leivro.com/equipment/","leivro-datasets":"https://leivro.com/datasets/"}
MEASURE=r"""()=>{
const rect=e=>e.getBoundingClientRect(),visible=e=>{const b=rect(e),s=getComputedStyle(e);return b.width>0&&b.height>0&&s.visibility!=='hidden'&&s.display!=='none'&&!e.closest('[hidden],[aria-hidden=true]')},fold=e=>visible(e)&&rect(e).top<innerHeight&&rect(e).bottom>0;
const nodes=s=>[...document.querySelectorAll(s)].filter(visible),label=e=>Boolean(e.getAttribute('aria-label')||e.getAttribute('aria-labelledby')||e.getAttribute('title')||e.labels?.length||e.textContent?.trim()||e.querySelector('img[alt]'));
const headings=nodes('h1,h2,h3'),controls=nodes('button,input:not([type=hidden]),select,textarea,[role=button]'),links=nodes('a[href]'),nav=nodes('nav,aside'),images=nodes('img'),chart=nodes('canvas,svg[role=img],svg[aria-label]');
const navLinks=nav.flatMap(e=>[...e.querySelectorAll('a[href]')].filter(visible));
const errors=nodes('[role=status],[role=alert]').map(e=>e.textContent.trim()).filter(s=>/unavailable|missing|failed|stale|not yet|no validated|incomplete/i.test(s)).slice(0,12);
const perf=performance.getEntriesByType('navigation')[0];const res=performance.getEntriesByType('resource');
return {title:document.title,lang:document.documentElement.lang,h1:headings.filter(e=>e.tagName==='H1').map(e=>e.textContent.trim().slice(0,100)),firstHeadings:headings.filter(fold).slice(0,10).map(e=>e.textContent.trim().slice(0,100)),headings:headings.length,documentWidth:document.documentElement.scrollWidth,documentHeight:document.documentElement.scrollHeight,viewport:innerWidth,firstFoldControls:controls.filter(fold).length,firstFoldCharts:chart.filter(fold).length,charts:chart.length,tableRows:nodes('tbody tr').length,visibleNav:nav.length,navLinks:new Set(navLinks.map(e=>e.href)).size,unlabelledControls:controls.filter(e=>!label(e)).length,emptyLinks:links.filter(e=>!label(e)).length,smallControls:controls.filter(fold).filter(e=>Math.min(rect(e).width,rect(e).height)<24).length,brokenImages:images.filter(e=>e.complete&&!e.naturalWidth).length,missingAlt:images.filter(e=>!e.hasAttribute('alt')).length,resources:res.length,cssResources:res.filter(x=>x.initiatorType==='link'&&/\.css(?:\?|$)/i.test(x.name)).length,jsResources:res.filter(x=>x.initiatorType==='script').length,resourceTransferBytes:res.reduce((n,x)=>n+x.transferSize,0),domContentLoadedMs:Math.round(perf?.domContentLoadedEventEnd||0),warnings:errors,bodyTextLength:document.body.innerText.trim().length,briefingPlaceholder:/No validated daily briefing has been generated/i.test(document.body.innerText)};
}"""
def audit(browser,name,url,width,theme):
    ctx=browser.new_context(viewport={"width":width,"height":900 if width>500 else 844},color_scheme=theme,device_scale_factor=1)
    p=ctx.new_page();errors=[];failed=[]
    p.on("pageerror",lambda e:errors.append(str(e)[:200]))
    p.on("response",lambda r:failed.append({"status":r.status,"path":urlsplit(r.url).path[:160]}) if r.status>=400 and urlsplit(r.url).hostname==urlsplit(url).hostname and r.request.resource_type in ("document","script","stylesheet","xhr","fetch") else None)
    a={"page":name,"width":width,"theme":theme,"url":url,"defects":[]}
    try:
        response=p.goto(url,wait_until="domcontentloaded",timeout=30000)
        p.wait_for_timeout(1200)
        a.update(status=response.status if response else None,finalHost=urlsplit(p.url).hostname)
        if name=="energy-renewables":
            try:
                p.wait_for_function("()=>!document.querySelector('#ember-period')?.disabled",timeout=12000)
                p.locator("#ember-period").select_option("yearly")
                p.locator("#ember-type").select_option("Country or economy")
                d=p.request.get("https://energy.nordl.dev/data/ember-renewables-v1.json",timeout=12000).json()
                assert p.locator("#ember-area option").count()==sum(g["type"]=="Country or economy" for g in d["yearly"]["geographies"])
                p.locator("#ember-area").select_option(str(next(i for i,g in enumerate(d["yearly"]["geographies"]) if g["name"]=="Norway")))
                assert p.locator("#ember-rows tr").count()>0 and p.locator("#ember-chart svg rect").count()>0
                p.wait_for_selector("#gb-gen-rows tr",state="attached",timeout=12000)
                assert p.locator("#gb-gen-rows tr").count()==48
                a["journey"]="Ember Norway and British generation charts verified"
            except Exception as e:a["defects"].append("renewable_journey: "+str(e).splitlines()[0][:180])
        a.update(p.evaluate(MEASURE))
        if a["status"]!=200 or a["finalHost"]!=urlsplit(url).hostname:a["defects"].append("HTTP or unexpected host")
        if a["documentWidth"]>width+4:a["defects"].append("page overflow")
        if not a["bodyTextLength"]:a["defects"].append("blank body")
        if a["briefingPlaceholder"]:a["defects"].append("central briefing missing")
        if errors:a["defects"].append("page exception")
        if a["brokenImages"]:a["defects"].append("broken visible image")
        a["pageErrors"]=errors[:8];a["failedSameSiteRequests"]=failed[:20]
        p.screenshot(path=str(OUT/f"{name}-{width}-{theme}.png"),timeout=15000,animations="disabled")
        a["screenshot"]=True
    except Exception as e:a["defects"].append(type(e).__name__+": "+str(e).splitlines()[0][:180])
    finally:ctx.close()
    print("N75_PAGE "+json.dumps(a,ensure_ascii=False),flush=True)
    return a
def main():
    OUT.mkdir(parents=True,exist_ok=True)
    rows=[]
    with sync_playwright() as pw:
        browser=pw.chromium.launch()
        try:
            for name,url in PAGES.items():
                for width,theme in ((1440,"dark"),(390,"light")):
                    rows.append(audit(browser,name,url,width,theme))
            for name in ("hub-intelligence","energy-renewables","stocks-home","stocks-shipping","leivro-products"):
                rows.append(audit(browser,name,PAGES[name],1024,"light"))
        finally:browser.close()
    summary={"generated":datetime.now(timezone.utc).isoformat(),"routes":len(PAGES),"scenarios":len(rows),"captures":sum(r.get("screenshot",False) for r in rows),"http200":sum(r.get("status")==200 for r in rows),"defectiveScenarios":sum(bool(r["defects"]) for r in rows),"overflowScenarios":sum("page overflow" in r["defects"] for r in rows),"accessibilityHeuristicsOnly":True}
    (OUT/"report.json").write_text(json.dumps({"summary":summary,"scenarios":rows},indent=2,ensure_ascii=False)+"\n")
    print("N75_SUMMARY "+json.dumps(summary),flush=True)
    # Diagnostic run: measured defects are findings, not a workflow execution error.
    # Do not let a green job be interpreted as clean production: inspect summary.
if __name__=="__main__":main()
