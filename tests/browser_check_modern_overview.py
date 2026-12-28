import json
import os
import subprocess
import functools,http.server,pathlib,threading
from playwright.sync_api import sync_playwright
ROOT=pathlib.Path(__file__).resolve().parents[1]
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
  page.route("**/*",lambda r:r.continue_() if r.request.url.startswith(base) else r.abort())
  page.goto(base,wait_until="domcontentloaded")
  scope=page.locator("#data #price-scope")
  page.locator("#sw2-breadth a[href='#data']").click(timeout=15000)
  scope.wait_for(timeout=15000)
  assert not page.locator("#sw2-breadth #price-scope").count()
  labels=scope.locator(".nk-value").all_inner_texts()
  assert [x.replace(",","") for x in labels]==[
   str(report["companies"]),f"{report['pricedCompanies']} of {report['listed']}",
   f"{report['dated']} of {report['listings']}",f"{report['comparable']} of {report['scanned']}"]
  assert page.evaluate("document.documentElement.scrollWidth<=innerWidth+1")
  page.close()
 page=browser.new_page()
 page.route("**/*",lambda r:r.continue_() if r.request.url.startswith(base) else r.abort())
 def mixed(route):
  doc=route.fetch().json()
  doc["generation"]+=1
  route.fulfill(json=doc)
 page.route("**/company-directory-v1.json", mixed)
 page.goto(base,wait_until="domcontentloaded")
 page.get_by_text("Full price coverage unavailable",exact=False).first.wait_for(timeout=15000)
 assert page.locator("#sw2-breadth .sw2-bar").count()==1
 assert page.locator("#price-scope").count()==0
 page.close()
 subprocess.run(["node","--input-type=module","-e", """
import { readFileSync } from 'node:fs';
import { priceFiles, priceScope } from './sw2/stockwatch-v2.js';
import assert from 'node:assert/strict';
const d=Object.fromEntries(Object.entries(priceFiles).map(([k,path])=>[k,JSON.parse(readFileSync(path,'utf8'))]));
assert.ok(priceScope(d));
for (const mutate of [
 x => delete x.cb,
 x => x.onboard.baseline.count++,
 x => x.signals.companies.push(x.signals.companies[0]),
 x => x.signals.companies.pop(),
 x => x.watch.tickers.push(x.watch.tickers[0]),
 x => x.signals.companies[0].ticker=x.grid.records.find(r => !x.watch.tickers.some(w => w.ticker===r.id)).id,
 x => x.signals.companies[0].ticker='unknown-symbol',
 x => x.onboard.signed='false',
 x => delete x.onboard.payloadHash
]) {
 const copy=structuredClone(d);
 mutate(copy);
 assert.equal(priceScope(copy),null);
}
"""],cwd=ROOT,check=True)
 print("PASS directory audit, width checks and mixed generation")

def main():
 output=pathlib.Path(os.environ.get("STOCKS_AUDIT_OUTPUT",ROOT/"workspace-previews"))
 server=http.server.ThreadingHTTPServer(("127.0.0.1",0),functools.partial(http.server.SimpleHTTPRequestHandler,directory=str(ROOT)))
 threading.Thread(target=server.serve_forever,daemon=True).start()
 try:
  with sync_playwright() as p:
   b=p.chromium.launch(headless=True,args=["--no-sandbox"])
   check_price_scope(b,f"http://127.0.0.1:{server.server_port}/")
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
