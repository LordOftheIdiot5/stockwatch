"""Actual homepage with isolated intercepted registry and coverage responses.
No synthetic record persisted, no real provider calls, no screenshots.
"""
import json
from pathlib import Path
ROOT=Path(__file__).resolve().parents[3]
def run_registry(browser,base):
    listing=json.loads((ROOT/"data/listing-coverage-v1.json").read_text())
    grid=json.loads((ROOT/"data/grid-listing-expansion-v1.json").read_text())
    ids={r["id"] for r in listing["records"]+grid["records"]}
    # The map counts listings. The company card consumes the reconciled directory.
    watch=json.loads((ROOT/"watchlist.json").read_text(encoding="utf-8"))
    onboard=json.loads((ROOT/"data/onboarding-registry.json").read_text())
    listed_added=len({x["ticker"] for x in watch.get("tickers",[]) if isinstance(x.get("ticker"),str) and x.get("onboarding") and x["ticker"] not in ids})
    counts=onboard["companyCoverage"]
    assert counts["generation"]==onboard["generation"]
    total=counts["listed"]+counts["unlisted"]
    assert counts["total"]==total
    shown=f"{total:,}"
    baseline=len(ids)
    def changed(**fields):
        return dict(onboard,companyCoverage=dict(counts,**fields))
    fixture={"id":"a03-test-only:new-listing","name":"A03 test-only listing","mic":"XOSL","symbol":"TESTONLY","market":"Oslo","sector":"Test fixture"}
    assert fixture["id"] not in ids
    for width in (1440,375):
        page=browser.new_page(viewport={"width":width,"height":1000},reduced_motion="reduce")
        page.route("**/*",lambda r:r.continue_() if r.request.url.startswith(base) else r.abort())
        expanded=dict(grid,records=grid["records"]+[fixture])
        variants=[
            ("baseline",grid,onboard,shown,False),
            ("admitted",expanded,changed(listed=counts["listed"]+1,total=total+1),f"{total+1:,}",False),
            ("second class",expanded,onboard,shown,False),
            ("duplicate",dict(grid,records=grid["records"]+[listing["records"][0]]),onboard,shown,False),
            ("grid unavailable",None,onboard,shown,False),
            ("registry unavailable",grid,None,"–",False),
            ("wrong generation",grid,changed(generation=counts["generation"]+1),"–",False),
            ("wrong total",grid,changed(total=total+1),"–",False),
            ("unlisted admission",grid,changed(unlisted=counts["unlisted"]+1,total=total+1),f"{total+1:,}",False),
            ("scan unavailable",grid,onboard,shown,True),
        ]
        for label,grid_payload,registry,expected,scan_down in variants:
            for pattern in ("**/data/grid-listing-expansion-v1.json","**/data/onboarding-registry.json","**/data/signals.json"):
                page.unroute(pattern)
            def respond(route,payload):
                if payload is None: route.abort()
                else: route.fulfill(json=payload,headers={"access-control-allow-origin":"*"})
            page.route("**/data/grid-listing-expansion-v1.json",lambda r:respond(r,grid_payload))
            page.route("**/data/onboarding-registry.json",lambda r:respond(r,registry))
            if scan_down:page.route("**/data/signals.json",lambda r:r.abort())
            page.goto(base+"index.html")
            card=page.locator("#sw2-kpis .sw2-kpi").filter(has_text="Companies tracked")
            card.locator(".nk-value").wait_for()
            assert card.locator(".nk-value").inner_text()==expected,(label,width)
            note="Company directory unavailable" if expected=="–" else "Listed and unlisted companies worldwide"
            assert note in card.locator(".nk-source").inner_text(),(label,width)
            if label in ("admitted","second class"):
                assert page.locator("#sw2-n-all").inner_text()==f"{baseline+1+listed_added:,}"
                # The globe is the default Today view; the market-moves map and its search are one click away.
                views=page.locator('.sw2-views button[data-view="moves"]')
                if views.count():views.first.click()
                page.locator("#sw2-search").fill("A03 test-only listing")
                page.get_by_text("A03 test-only listing",exact=True).first.wait_for()
            assert page.evaluate("document.documentElement.scrollWidth <= innerWidth+1"),(label,width)
        page.close()
    print("A03 dynamic registry homepage browser checks: 20/20 passed (synthetic response overrides only)",flush=True)
