import json
from datetime import datetime
import os
import subprocess
import functools,http.server,pathlib,threading
from playwright.sync_api import sync_playwright
ROOT=pathlib.Path(__file__).resolve().parents[1]
def local_files(page, base):
 from urllib.parse import urlsplit,unquote
 def serve(route):
  if not route.request.url.startswith(base):return route.abort()
  path=(ROOT/(unquote(urlsplit(route.request.url).path).lstrip("/") or "index.html")).resolve()
  if not path.is_relative_to(ROOT) or not path.is_file():return route.abort()
  route.fulfill(path=path, **({"content_type":"text/javascript"} if path.suffix in (".js",".mjs") else {}))
 page.route("**/*",serve)

def check_price_scope(browser, base):
 report = json.loads(subprocess.check_output(["node", "scripts/audit_price_inventory.cjs", "--directory"], cwd=ROOT))
 assert report["listed"] + report["unlisted"] == report["companies"]
 assert report["pricedCompanies"] + len(report["noPricedClass"]) == report["listed"]
 assert report["dated"] + len(report["missing"]) == report["listings"]
 assert sum(report["sources"].values()) == sum(report["dates"].values()) == report["dated"]
 assert report["retained"] <= report["dated"]
 assert report["up"] + report["down"] + report["flat"] == report["comparable"]
 assert report["comparable"] + report["noChangeData"] + sum(report["otherDates"].values()) == report["scanned"]
 for width in (320,390,1440):
  page=browser.new_page(viewport={"width":width,"height":920},reduced_motion="reduce")
  local_files(page,base)
  page.goto(base,wait_until="domcontentloaded")
  scope=page.locator("#data #price-scope")
  page.locator("#sw2-breadth a[href='#data']").click(timeout=15000)
  scope.wait_for(timeout=15000)
  assert not page.locator("#sw2-breadth #price-scope").count()
  labels=scope.locator(".nk-value").all_inner_texts()
  assert [x.replace(",","") for x in labels]==[
   str(report["companies"]),f"{report['pricedCompanies']} of {report['listed']}",
   f"{report['dated']} of {report['listings']}",f"{report['comparable']} of {report['scanned']}"]
  content=scope.inner_text()
  assert "Scan "+report["scannedAt"][:19].replace("T"," ")+" UTC" in content
  assert f"{report['scanSelected']} from the scan" in content and f"{report['otherSelected']} from other sources" in content
  assert f"{report['completedReported']} have reported prices marked session complete" in content
  assert f"{report['incomplete']} are marked incomplete" in content
  assert page.evaluate("document.documentElement.scrollWidth<=innerWidth+1")
  page.close()
  print("PASS price scope",width)
 page=browser.new_page()
 local_files(page,base)
 def mixed(route):
  doc=json.loads((ROOT/"data/company-directory-v1.json").read_bytes())
  doc["generation"]+=1
  route.fulfill(json=doc)
 page.route("**/company-directory-v1.json", mixed)
 page.goto(base,wait_until="domcontentloaded")
 page.get_by_text("Full price coverage unavailable",exact=False).first.wait_for(timeout=15000)
 assert page.locator("#sw2-breadth .sw2-bar").count()==1
 assert page.locator("#price-scope").count()==0
 page.close()
 print("PASS partial directory")
 page=browser.new_page(viewport={"width":390,"height":920})
 local_files(page,base)
 page.add_init_script("Date.now = () => "+str(int(datetime.fromisoformat(report["scannedAt"]).timestamp()*1000)+172800000))
 page.goto(base,wait_until="domcontentloaded")
 page.locator("#price-scope").get_by_text("over 24 hours old",exact=False).wait_for(timeout=15000)
 page.close()
 print("PASS older scan")
 subprocess.run(["node","--input-type=module","-e", """
import { readFileSync } from 'node:fs';
import { priceFiles, priceScope } from './sw2/stockwatch-v2.js';
import assert from 'node:assert/strict';
const d=Object.fromEntries(Object.entries(priceFiles).map(([k,path])=>[k,JSON.parse(readFileSync(path,'utf8'))]));
const a=priceScope(d);
assert.ok(a);
assert.equal(a.scanSelected+a.otherSelected,a.dated);
assert.equal(a.baseline+a.gridAdded+a.onboarded,a.listings);
if(a.scannedAt==='2026-12-28T13:11:25+00:00'){
 assert.deepEqual([a.scanned,a.baseline,a.gridAdded,a.onboarded,a.listings,a.dated,a.retained,a.missing.length],
  [178,500,21,39,560,548,321,12]);
 assert.deepEqual([a.scanSelected,a.scanMissing,a.filledElsewhere,a.otherSelected,a.scanRetained,a.completedReported,a.incomplete],
  [173,5,2,375,3,8,149]);
}
import {selectQuote} from './sw2/common-v2.js';
const exact={listingId:'A',date:'2026-12-22',mic:'XSTO',currency:'SEK',close:4,inventoryIsin:'ONE'};
for(const diff of [{listingId:'B'},{mic:'XHEL'},{inventoryIsin:'TWO'},{close:0},{currency:'NOK'},{date:'2026-12-21'},{}]){
 const u={id:'A',isin:'ONE',mic:'XSTO',c:{...exact,date:'2026-12-21'}};
 selectQuote(u,{...exact,...diff});
 assert.equal(Boolean(u.ms),!Object.keys(diff).length);
}
const mixed=structuredClone(d);
const row=mixed.signals.companies.find(c=>c.date===a.session && c.sessionComplete===true && c.priceStatus==='reported' && Number.isFinite(c.changePct));
if(row){
 row.priceStatus='retained';
 const after=priceScope(mixed);
 assert.equal(after.completedReported,a.completedReported-1);
 assert.equal(after.comparable,a.comparable);
}
console.log('PASS exact selection and accounting');
for (const mutate of [
 x => delete x.cb,
 x => x.signals.generated=x.listing.generated='2000-01-01T00:00:00Z',
 x => x.onboard.baseline.count++,
 x => x.signals.companies.push(x.signals.companies[0]),
 x => x.signals.companies.pop(),
 x => x.watch.tickers.push(x.watch.tickers[0]),
 x => x.signals.companies[0].ticker=x.grid.records.find(r => !x.watch.tickers.some(w => w.ticker===r.id)).id,
 x => x.signals.companies[0].ticker='unknown-symbol',
 x => x.signals.generated='invalid',
 x => x.listing.generated='2020-01-01T00:00:00Z',
 x => x.watch.tickers[0].isin='conflict',
 x => x.onboard.signed='false',
 x => delete x.onboard.payloadHash
]) {
 const copy=structuredClone(d);
 mutate(copy);
 assert.equal(priceScope(copy),null);
}
"""],cwd=ROOT,check=True)
 print("PASS invalid input rejections")

def check_counter_refresh(browser, base):
 # Use the real page and local files. Only substitute the next publication in memory.
 for width in (390,1440):
  page=browser.new_page(viewport={"width":width,"height":900}, reduced_motion="reduce")
  errors=[]
  page.on("pageerror",lambda e:errors.append(str(e)))
  local_files(page,base)
  page.add_init_script("""
    const interval=window.setInterval;
    window.setInterval=(fn,ms,...args)=>{
      if(ms===300000){ window.checkCounters=fn; return 0; }
      return interval(fn,ms,...args);
    };
    window.testHidden=false;
    Object.defineProperty(document,'hidden',{get:()=>window.testHidden});
  """)
  page.goto(base,wait_until="domcontentloaded")
  page.wait_for_function("typeof window.checkCounters==='function'")
  top=page.locator("#sw2-kpis .nk-value")
  scope=page.locator("#price-scope .nk-value")
  def count(card):
   return int(card.inner_text().replace(",",""))
  initial=count(top.first)
  listings=int(scope.nth(2).inner_text().split(" of ")[1].replace(",",""))
  scanned=int(scope.nth(3).inner_text().split(" of ")[1].replace(",",""))
  alerts=count(top.nth(2))
  assert initial==count(scope.first)
  keys=["data/company-directory-v1.json","data/onboarding-registry.json","data/signals.json","watchlist.json"]
  directory,registry,signals,watch=[json.loads((ROOT/k).read_bytes()) for k in keys]
  generation=registry["generation"]
  # The first update adds five listings and three unlisted profiles.
  for i in range(8):
   listed=i<5
   key=("TEST" if listed else "unlisted:test")+str(i)
   directory["companies"].append(dict(id=key,name="Example "+str(i),kind="listed" if listed else "unlisted",
                                       aliases=[],listingIds=[key] if listed else []))
   if listed:
    watch["tickers"].append(dict(ticker=key,onboarding="listing:TEST:"+key))
    signals["companies"].append(dict(ticker=key,name=key,priceStatus="unavailable"))
  signals["alertsTotal"]=alerts+2
  registry["generation"]=directory["generation"]=generation+8
  registry["payloadHash"]=directory["payloadHash"]="a"*64
  coverage=registry["companyCoverage"]
  coverage.update(generation=generation+8,total=initial+8,listed=coverage["listed"]+5,unlisted=coverage["unlisted"]+3)
  directory["coverage"]=coverage
  calls=[]
  state="mixed"
  def changed(route):
   path=route.request.url[len(base):]
   if path==keys[1]: calls.append(state)
   if state=="failed" and path==keys[2]: return route.abort()
   if path.endswith("dataset-catalog.json"):
    if state!="malformed": return route.fallback()
    catalog=json.loads((ROOT/path).read_bytes())
    catalog["datasets"]=[None]
    return route.fulfill(json=catalog)
   if state=="mixed" and path==keys[0]: return route.fallback()
   route.fulfill(json=[directory,registry,signals,watch][keys.index(path)])
  for key in keys: page.route(base+key,changed)
  status=page.locator("#sw2-refresh")
  page.evaluate("window.testHidden=true")
  page.evaluate("window.checkCounters()")
  assert not calls
  page.evaluate("window.testHidden=false")
  page.route(base+"data/dataset-catalog.json",changed)
  for state in ("mixed","failed","malformed"):
   page.evaluate("window.checkCounters()")
   assert status.is_visible()
   assert count(top.first)==count(scope.first)==initial and count(top.nth(2))==alerts
  state="good"
  page.evaluate("window.originalBoard=document.getElementById('sw2-map'); window.sentinel=1")
  page.locator("#sw2-kpis button").first.focus()
  page.evaluate("Promise.all([window.checkCounters(),window.checkCounters()])")
  assert calls==["mixed","failed","malformed","good"]
  assert not status.is_visible(), errors
  assert count(top.first)==count(scope.first)==initial+8 and count(top.nth(2))==alerts+2
  assert scope.nth(2).inner_text().endswith(" of "+str(listings+5))
  assert scope.nth(3).inner_text().endswith(" of "+str(scanned+5))
  assert page.evaluate("document.activeElement===document.querySelector('#sw2-kpis button')")
  signals["alertsTotal"]+=1
  page.evaluate("document.dispatchEvent(new Event('visibilitychange'))")
  page.wait_for_function("n=>Number(document.querySelectorAll('#sw2-kpis .nk-value')[2].textContent)===n",arg=alerts+3)
  page.evaluate("document.dispatchEvent(new Event('visibilitychange'))")
  page.evaluate("window.checkCounters()")
  assert calls==["mixed","failed","malformed","good","good","good"]
  assert page.locator("#price-scope").count()==1 and page.locator("#sw2-kpis button").count()==6
  assert page.evaluate("window.sentinel===1 && window.originalBoard===document.getElementById('sw2-map')")
  # A later valid scan without moves must clear the previous chart and badge.
  from datetime import timedelta
  stamp=(datetime.fromisoformat(signals["generated"])+timedelta(seconds=1)).isoformat()
  signals["generated"]=stamp
  for company in signals["companies"]: company["changePct"]=None
  for path,field in [("data/listing-coverage-v1.json","generated"),("data/source-health.json","latestScan")]:
   doc=json.loads((ROOT/path).read_bytes())
   doc[field]=stamp
   page.route(base+path,lambda route,request,doc=doc:route.fulfill(json=doc))
  assert page.locator("#sw2-breadth .sw2-bar").count()==1
  page.evaluate("window.checkCounters()")
  assert not status.is_visible()
  assert scope.nth(3).inner_text().startswith("0 of ")
  assert not page.locator("#sw2-breadth .sw2-bar").count()
  assert page.locator("#sw2-fresh").get_attribute("data-fresh")=="old"
  print("PASS empty scan",width)
  assert page.evaluate("document.documentElement.scrollWidth<=innerWidth+1")
  assert not errors, errors
  page.close()
  print("PASS automatic counters",width,initial,"to",initial+8)


def main():
 output=pathlib.Path(os.environ.get("STOCKS_AUDIT_OUTPUT",ROOT/"workspace-previews"))
 server=http.server.ThreadingHTTPServer(("127.0.0.1",0),functools.partial(http.server.SimpleHTTPRequestHandler,directory=str(ROOT)))
 threading.Thread(target=server.serve_forever,daemon=True).start()
 try:
  with sync_playwright() as p:
   b=p.chromium.launch(headless=True,args=["--no-sandbox"])
   check_price_scope(b,f"http://127.0.0.1:{server.server_port}/")
   check_counter_refresh(b,f"http://127.0.0.1:{server.server_port}/")
   for width in (1440,390):
    for theme in ("dark","light"):
     page=b.new_page(viewport={"width":width,"height":900})
     page.add_init_script(f"localStorage.setItem('stockwatch-theme','{theme}')")
     errors=[];page.on("pageerror",lambda e:errors.append(str(e)))
     page.goto(f"http://127.0.0.1:{server.server_port}/workspace.html")
     page.locator("#workspaceHeatmap .sw-heat-cell").first.wait_for(timeout=25000)
     assert "Market overview" in page.locator(".sw-overview-head").inner_text()
     # V92: source-backed history now sits above the heatmap, not in hidden
     # disclosure content; additional economic context remains expandable.
     assert page.locator(".sw92-focus-grid").count()==1
     assert page.locator(".sw92-focus-chart").bounding_box()["y"] < page.locator(".sw-ws-heatmap").bounding_box()["y"]
     assert page.locator("#overviewEconomy").get_attribute("open") is None
     page.locator("#overviewMacroSeries").wait_for(timeout=25000)
     assert page.locator("#overviewMacroPlot svg").count()==1
     page.locator("#overviewEconomy > summary").click()
     assert page.locator(".sw-economic-card").count()>=6
     assert page.locator(".sw92-quick-tools a").count()==5
     assert page.locator(".sw-overview-status").count()==1
     page.locator("#overviewMacroSeries").select_option("fred:DGS10")
     page.locator("#overviewMacroRange").select_option("365")
     assert "percent" in page.locator("#overviewMacroPlot").inner_text().lower()
     page.locator("#overviewMacroMode").select_option("delta")
     chart=page.locator("#overviewMacroPlot svg")
     chart.focus()
     chart.press("Home")
     assert page.locator("#overviewLensValue").inner_text()=="0"
     first=page.locator("#overviewLensDate").inner_text()
     chart.press("ArrowRight")
     assert page.locator("#overviewLensDate").inner_text()!=first
     chart.press("End")
     assert "Observed:" in page.locator("#overviewLensDetail").inner_text()
     page.locator("#overviewMacroMode").select_option("absolute")
     page.locator("#overviewEconomy > summary").click()
     assert page.locator("#workspaceCoverage").count()==1
     page.locator("#workspaceCoverage").select_option("observed")
     assert page.locator("#workspaceHeatmap .sw-heat-cell.no-data").count()==0
     assert page.evaluate("document.documentElement.scrollWidth<=innerWidth+2")
     assert not errors,errors
     output.mkdir(exist_ok=True)
     page.screenshot(path=str(output/f"modern-overview-{width}-{theme}.png"))
     page.close()
   b.close()
 finally:server.shutdown();server.server_close()
if __name__=="__main__":main()
