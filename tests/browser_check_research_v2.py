"""Batch 4: actual historical audit, identity mapping and outage fallback."""
import functools,http.server,json,threading
from pathlib import Path
from playwright.sync_api import sync_playwright
ROOT=Path(__file__).resolve().parents[1]
OUT=ROOT/"workspace-previews";OUT.mkdir(exist_ok=True)
history=json.loads((ROOT/"data/history-coverage.json").read_text())
coverage=json.loads((ROOT/"data/research-coverage.json").read_text())
targets=json.loads((ROOT/"data/research-targets.json").read_text())
server=http.server.ThreadingHTTPServer(("127.0.0.1",0),functools.partial(http.server.SimpleHTTPRequestHandler,directory=str(ROOT)))
threading.Thread(target=server.serve_forever,daemon=True).start()
base=f"http://127.0.0.1:{server.server_port}/"
def check_company_news(page,width):
    def read(path):
        return json.loads((ROOT/"data"/path).read_text(encoding="utf-8"))
    scan=read("signals.json")
    directory=read("company-directory-v1.json")
    directory_ids={k:c["id"] for c in directory["companies"] for k in c["listingIds"]}
    monitored=read("news-store/index.json")
    rotating=read("news-universe/index.json")
    # Do not assume both tiers exist on the first day of a new month.
    months={m["month"] for m in monitored["months"]} & {m["month"] for m in rotating["months"]}
    def has_both(m):
        kinds={x.get("identityTier") for x in read(f"news-store/{m}.json")["items"]
               if not any(x.get(k) for k in ("routine","duplicate","duplicateOf"))}
        return {"issuer_verified","named_reference"} <= kinds
    month=next(m for m in sorted(months,reverse=True) if has_both(m))
    url=base+"news-preview.html?month="+month
    page.goto(url)
    page.wait_for_selector("#nw-types button")
    counts=page.locator("#nw-coverage").text_content()
    tickers={x["ticker"] for x in scan["companies"]}
    issuers={directory_ids[t] for t in tickers if t in directory_ids}
    assert f"{len(tickers):,} listings" in counts and f"{len(issuers):,} companies" in counts
    assert f"{rotating['listings']:,} listings" in counts
    assert f"checked at least once {rotating['checkedOnce']:,}" in counts
    for source in (monitored,rotating):
        assert f"{source['total']:,} records" in counts
        assert source["generated"][:10] in counts
    assert page.locator(".nw-jump a[href='news-desk-v2.html']").count()==1
    assert page.locator(".research-context a[href='news.html']").count()==1
    assert page.locator(".nw-jump a[href='research-v2.html#history-evidence']").count()==1
    assert page.evaluate("document.documentElement.scrollWidth <= innerWidth+1")
    page.screenshot(path=str(OUT/f"brand8-company-news-{width}.png"))
    for value,tag in (("named_reference","Mention"),("issuer_verified","Issuer update")):
        page.locator("#nw-evidence").select_option(value)
        labels=page.locator(".nw-item .meta > span:first-child").all_text_contents()
        assert labels and set(labels)=={tag},labels[:5]
        assert "matched listing" in page.locator("#nw-count").inner_text()
        assert page.evaluate("document.documentElement.scrollWidth <= innerWidth+1")
    page.locator("#nw-count").scroll_into_view_if_needed()
    page.screenshot(path=str(OUT/f"brand8-issuer-{width}.png"))
    # Same link, same ticker, different evidence. Reversing the source
    # claims cannot promote it to an issuer update.
    item={"ticker":next(iter(tickers)), "url":"https://example.invalid/local-only", "headline":"Offline conflict",
          "published":month+"-03T11:00:00Z","type":"disclosure"}
    for kinds in (("named_reference","issuer_verified"),("issuer_verified","named_reference")):
        patterns=[f"**/data/{source}/{month}.json" for source in ("news-store","news-universe")]
        for endpoint,kind in zip(patterns,kinds):
            page.route(endpoint,lambda r,request,k=kind:r.fulfill(json={"items":[{**item,"identityTier":k}]}))
        page.reload()
        page.wait_for_selector("#nw-types button")
        assert "0 items" in page.locator("#nw-count").inner_text()
        page.locator("#nw-weak").check()
        assert page.locator(".nw-item").count()==1
        assert "Conflicting evidence" in page.locator(".nw-item .meta").inner_text()
        page.locator("#nw-evidence").select_option("issuer_verified")
        assert not page.locator(".nw-item").count()
        for endpoint in patterns:
            page.unroute(endpoint)
    # Missing archive totals must stay unknown. A genuine zero is reportable.
    pattern="**/data/news-universe/index.json"
    page.route(pattern,lambda r:r.fulfill(json={**rotating,"checkedOnce":0,"total":None,"generated":None}))
    page.reload()
    page.wait_for_selector("#nw-types button")
    counts=page.locator("#nw-coverage").text_content()
    assert "checked at least once 0" in counts and "Rotating archive · unavailable records" in counts
    assert "Partial archive" in page.locator("#nw-count").inner_text()
    assert "Index dates incomplete" in page.locator("#nw-fresh").inner_text()
    page.unroute(pattern)
    page.route("**/data/news-store/*.json",lambda r:r.abort())
    page.route("**/data/news-universe/*.json",lambda r:r.abort())
    page.reload()
    page.wait_for_selector("#nw-types button")
    assert "Archive coverage unavailable" in page.locator("#nw-count").inner_text()
    assert "0 items" not in page.locator("#nw-count").inner_text()
    print(f"Company news, evidence classes, dates and outage checks at {width}px passed",flush=True)

try:
    with sync_playwright() as p:
        browser=p.chromium.launch()
        for width in (1440,375):
            page=browser.new_page(viewport={"width":width,"height":1000},reduced_motion="reduce")
            errors=[]
            page.on("pageerror",lambda e:errors.append(str(e)))
            page.route("**/*",lambda r:r.continue_() if r.request.url.startswith(base) else r.abort())
            page.goto(base+"research-v2.html")
            page.wait_for_selector("#historyMetrics .tile")
            assert page.locator("#historyMetrics .tile").count()==6
            h=history["licensedEquityHistory"]
            assert f"{h['series']:,} series / {h['observations']:,} dated closes" in page.locator("#historyMetrics").inner_text()
            page.wait_for_function("document.querySelector('#targetStatus').textContent.includes('research listings')")
            assert f"of {len(coverage['records'])} research listings" in page.locator("#targetStatus").inner_text()
            assert page.locator(".sw2-nav a").count()==34
            assert page.locator(".sw2-nav a[href='aviation-v2.html']").count()==1
            assert page.locator(".sw2-nav a[href='road-rail-v2.html']").count()==1
            assert page.locator(".sw2-nav a[href='medicine-v2.html']").count()==1
            assert page.locator(".sw2-nav a[aria-current=page]").get_attribute("href")=="research-v2.html"
            if width==375:
                page.locator(".sw2-menu").click()
                assert page.locator("#sw2-drawer a").count()==34
                assert page.locator("#sw2-drawer a[href='aviation-v2.html']").count()==1
                assert page.locator("#sw2-drawer a[href='road-rail-v2.html']").count()==1
                assert page.locator("#sw2-drawer a[href='medicine-v2.html']").count()==1
                page.locator(".sw2-menu").click()
            page.screenshot(path=str(OUT/f"batch4-research-firstfold-{width}.png"))
            # A failed provider refresh keeps older, unverified candidates separately.
            # Exercise each state in the actual snapshot without inventing a live mapping.
            states={}
            for r in coverage["records"]:
                state="current" if r.get("currentCandidate") else "retained" if r.get("lastCandidate") else "missing"
                states.setdefault(state,r)
            assert states
            for state,r in states.items():
                mapping=r.get("currentCandidate") or r.get("lastCandidate")
                query=mapping["figi"] if mapping else r["isin"]
                assert query
                page.locator("#targetQuery").fill(query)
                button=page.locator("#targetRows button[data-target='"+r["id"]+"']")
                assert button.count()==1
                row=button.locator("xpath=ancestor::tr").inner_text()
                button.click()
                detail=page.locator("#targetDetail").inner_text()
                assert page.locator("#targetDetail").evaluate("e=>document.activeElement===e")
                page.locator("#targetDetail button").first.press("Enter")
                assert button.evaluate("e=>document.activeElement===e")
                assert "No connected quote feed" in detail
                if mapping:
                    assert mapping["figi"] in detail and mapping["figi"] in row
                    assert "unverified" in detail and "unverified" in row
                    if state=="retained":
                        assert "Retained" in row and "Earlier candidate retained" in detail
                        assert "Current mapping candidate" not in detail
                    else:
                        assert "Current mapping candidate" in detail
                else:
                    assert "No candidate" in row and "No candidate available" in detail
            page.locator("#targetQuery").fill("no-such-reference-xyz")
            assert "No matches" in page.locator("#targetRows").inner_text()
            page.locator("#targetQuery").fill("")
            page.locator("#targetNext").click()
            assert "Page 2" in page.locator("#targetPage").inner_text()
            assert page.evaluate("document.documentElement.scrollWidth <= innerWidth+1")
            assert not errors,errors
            page.evaluate("scrollTo(0,0)")
            page.screenshot(path=str(OUT/f"batch4-research-{width}.png"),full_page=True)
            assert page.locator(".rm-jump a[href='news-preview.html']").count()==1
            assert page.locator(".rm-jump a[href='news-desk-v2.html']").count()==1
            assert coverage["generated"][:10] in page.locator("#targetStatus").inner_text()
            check_company_news(page,width)
            assert not errors,errors
            page.close()
        fail=browser.new_page(viewport={"width":375,"height":900})
        fail.route("**/*",lambda r:r.abort() if not r.request.url.startswith(base) or any(x in r.request.url for x in ("data/history-coverage.json","data/research-coverage.json")) else r.continue_())
        fail.goto(base+"research-v2.html")
        fail.wait_for_function("document.querySelector('#targetStatus').textContent.includes('editorial targets only')")
        assert f"of {len(targets['targets'])} research listings" in fail.locator("#targetStatus").inner_text()
        assert "counts are not inferred" in fail.locator("#historyStatus").inner_text()
        fail.close();browser.close()
finally:
    server.shutdown();server.server_close()
