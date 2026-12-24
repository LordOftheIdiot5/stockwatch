import functools,http.server,pathlib,threading
from playwright.sync_api import sync_playwright
ROOT=pathlib.Path(__file__).resolve().parents[1]
def main():
 server=http.server.ThreadingHTTPServer(("127.0.0.1",0),functools.partial(http.server.SimpleHTTPRequestHandler,directory=str(ROOT)))
 threading.Thread(target=server.serve_forever,daemon=True).start()
 try:
  with sync_playwright() as p:
   b=p.chromium.launch(headless=True,args=["--no-sandbox"])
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
     (ROOT/"workspace-previews").mkdir(exist_ok=True)
     page.screenshot(path=str(ROOT/"workspace-previews"/f"modern-overview-{width}-{theme}.png"))
     page.close()
   b.close()
 finally:server.shutdown();server.server_close()
if __name__=="__main__":main()
