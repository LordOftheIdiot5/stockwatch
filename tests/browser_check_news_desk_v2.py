"""Batch 4: preserve monitored latest 100, local/monthly/cloud archives and source panels."""
import functools,http.server,json,threading
from pathlib import Path
from playwright.sync_api import sync_playwright
ROOT=Path(__file__).resolve().parents[1]
OUT=ROOT/"workspace-previews";OUT.mkdir(exist_ok=True)
recent=json.loads((ROOT/"data/news-latest.json").read_text())
archive=json.loads((ROOT/"data/news-archive.json").read_text())
quality=json.loads((ROOT/"data/news-quality.json").read_text())
server=http.server.ThreadingHTTPServer(("127.0.0.1",0),functools.partial(http.server.SimpleHTTPRequestHandler,directory=str(ROOT)))
threading.Thread(target=server.serve_forever,daemon=True).start()
base=f"http://127.0.0.1:{server.server_port}/"
def check_intelligence(page,width):
    """Build pointer and source fixtures locally. No live lookups."""
    import hashlib
    from datetime import datetime,timezone,timedelta
    today=datetime.now(timezone.utc).date()
    stamp=today.isoformat()
    def sha(data):
        return hashlib.sha256(data).hexdigest()
    monitored=f"news-store/{stamp[:7]}.json"
    expanded=f"news-universe/{stamp[:7]}.json"
    unlisted="unlisted-news-latest-n41.json"
    title="Fixture disclosure"
    issuer={"id":"TEST","kind":"listed","name":"Fixture Co","sector":"Shipping & offshore",
            "listingIds":["TEST","TEST-B"],"aliases":[]}
    private={"id":"unlisted:example","kind":"unlisted","name":"Demo","listingIds":[],"aliases":[]}
    meta={"schema":1,"payloadHash":sha(b"offline"),"generation":5}
    registry={**meta,"signed":True,"companyCoverage":{"listed":1,"unlisted":1,"total":2,"generation":5}}
    directory={**meta,"companies":[issuer,private]}
    row={"ticker":"TEST","type":"disclosure","identityTier":"issuer_verified","headline":title,
         "url":"https://example.invalid/filing","published":stamp,"publisher":"Fixture notice"}
    mention={"company":"example","date":stamp,"dateType":"reported publication time",
             "tier":"named reference","url":"https://news.google.com/rss/articles/fixture","title":"Fixture coverage"}
    source_rows={monitored:[row,{**row,"ticker":"TEST-B","url":row["url"]+"#related"}],
                 expanded:[{**row,"url":"https://example.invalid/other"}],unlisted:[mention]}
    def pointer(file,i,record):
        key="TEST" if file!=unlisted else "unlisted:example"
        uid=sha(json.dumps([key,record["url"].split("#")[0]],separators=(",",":")).encode())[:32]
        return {"companyId":key,"id":uid,"kind":"issuer_disclosure" if file!=unlisted else "named_mention",
                "published":stamp,"file":file,"row":i}
    withheld=[{"public":False},{"reviewRequired":True},{"restricted":True},{"publicationStatus":"held"},
              {"reviewStatus":"pending"},{"approved":False},{"reviewed":False},{"identityTier":"review_candidate"},
              {"ticker":"OTHER"},{"published":"2020-01-01"},{"routine":True},{"duplicate":True}]
    for i,patch in enumerate(withheld):
        source_rows[monitored].append({**row,"url":f"https://example.invalid/{i}","headline":"Hidden fixture",**patch})
    docs={file:json.dumps({"items":items}).encode() for file,items in source_rows.items()}
    inputs={k:{"status":"available","sha256":sha(v),"sourceDate":stamp} for k,v in docs.items()}
    items=[pointer(file,i,record) for file,rows in source_rows.items() for i,record in enumerate(rows)]
    feed={**meta,"fromDate":(today-timedelta(days=6)).isoformat(),"throughDate":stamp,"inputs":inputs,
          "items":items,"eligible":len(items),"truncated":False}
    rules={"schemaVersion":1,"rules":[{"sectors":["Shipping & offshore"],"label":"Maritime markets",
            "href":"https://example.invalid/redirect"},{"sectors":["Shipping & offshore"],
            "label":"Maritime markets","href":"shipping.html"}]}
    inputs[expanded]["sha256"]=sha(b"wrong source")
    data={"company-directory-v1.json":directory,"onboarding-registry.json":registry,
          "intelligence-context.json":rules,"company-intelligence-v1.json":feed}
    fetched=[]
    def intercept(route):
        path=route.request.url.removeprefix(base+"data/")
        if path in docs:
            fetched.append(path)
            route.fulfill(body=docs[path],content_type="application/json")
        elif path in data:
            route.fulfill(json=data[path])
        else:
            route.fallback()
    page.route(base+"data/**",intercept)
    page.goto(base+"news-desk-v2.html")
    page.wait_for_selector("#briefSources button")
    assert not fetched
    def check(label):
        button=page.locator("#briefSources button").filter(has_text=label)
        button.click()
        page.wait_for_function("!document.querySelector('#briefSources').textContent.includes('checking')")
    check("monitored")
    assert fetched==[monitored]
    assert page.locator("#briefResults article").count()==1
    assert page.locator("#briefResults h3 a").get_attribute("href")==row["url"]
    assert title in page.locator("#briefResults").inner_text() and "Hidden fixture" not in page.content()
    assert "Issuer disclosure · Fixture notice" in page.locator("#briefResults").inner_text()
    assert page.locator(".nd-context a").get_attribute("href")=="shipping.html"
    expected_date=page.evaluate("""d=>new Intl.DateTimeFormat("en-GB",
        {day:"numeric",month:"short",year:"numeric",timeZone:"UTC"}).format(new Date(d))""",stamp)
    assert expected_date+" · UTC" in page.locator("#briefResults").inner_text()
    check("Wider")
    assert "unavailable" in page.locator("#briefSources").inner_text()
    check("Unlisted")
    assert "could not be verified" in page.locator("#briefStatus").inner_text()
    assert page.locator("#briefResults article").count()==2
    assert "Reported mention" in page.locator("#briefResults").inner_text()
    assert page.evaluate("document.documentElement.scrollWidth <= innerWidth+1")
    page.locator("#briefKind").select_option("named_mention")
    assert page.locator("#briefResults article").count()==1 and title not in page.locator("#briefResults").inner_text()
    page.locator("#briefQuery").fill("absent")
    assert "0 matching" in page.locator("#briefCount").inner_text()
    page.locator("#briefQuery").fill("")
    page.locator("#briefKind").select_option("")
    inputs[expanded]["sha256"]=sha(docs[expanded])
    inputs[expanded]["sourceDate"]=(today-timedelta(days=10)).isoformat()
    page.reload()
    page.wait_for_selector("#briefSources button")
    check("Wider")
    assert page.locator("#briefResults article").count()==0
    for patch in ({"generation":6},{"payloadHash":sha(b"mismatch")},{"publicationStatus":"held"},
                  {"fromDate":(today-timedelta(days=16)).isoformat(),"throughDate":(today-timedelta(days=10)).isoformat()}):
        data["company-intelligence-v1.json"]={**feed,**patch}
        page.reload()
        page.wait_for_function("document.querySelector('#briefStatus').innerText.includes('unavailable')")
        assert page.locator("#briefSources button").count()==0
        page.wait_for_selector("#newsGroups")
    page.unroute(base+"data/**")
    print(f"NEWS1 disclosures, mentions, duplicates, publication gates and fallback at {width}px passed",flush=True)

try:
    with sync_playwright() as p:
        browser=p.chromium.launch()
        for width in (1440,375):
            page=browser.new_page(viewport={"width":width,"height":1000},reduced_motion="reduce")
            errors=[]
            page.on("pageerror",lambda e:errors.append(str(e)))
            page.route("**/*",lambda r:r.continue_() if r.request.url.startswith(base) else r.abort())
            page.goto(base+"news-desk-v2.html?grid=grid%3AXZAG%3AKOEI")
            page.wait_for_selector("#newsGroups")
            assert page.locator("#nd-latest").inner_text()==str(len(recent["items"]))
            assert page.locator("#nd-total").inner_text()==f"{recent['totalStored']:,}"
            assert page.locator("#nd-verified").inner_text()==f"{quality['identityTiers']['issuer_verified']:,}"
            assert page.locator(".sw2-nav a").count()==34
            assert page.locator(".sw2-nav a[href='aviation-v2.html']").count()==1
            assert page.locator(".sw2-nav a[href='road-rail-v2.html']").count()==1
            assert page.locator(".sw2-nav a[href='medicine-v2.html']").count()==1
            assert page.locator(".sw2-nav a[aria-current=page]").get_attribute("href")=="news-desk-v2.html"
            if width==375:
                page.locator(".sw2-menu").click()
                assert page.locator("#sw2-drawer a").count()==34
                assert page.locator("#sw2-drawer a[href='aviation-v2.html']").count()==1
                assert page.locator("#sw2-drawer a[href='road-rail-v2.html']").count()==1
                assert page.locator("#sw2-drawer a[href='medicine-v2.html']").count()==1
                page.locator(".sw2-menu").click()
            page.screenshot(path=str(OUT/f"batch4-news-desk-firstfold-{width}.png"))
            page.locator("#relevance").select_option("all")
            assert f"{len(recent['items'])} available" in page.locator("#newsCount").inner_text()
            page.locator("#newsScope").click()
            page.wait_for_function("document.querySelector('#newsScope').getAttribute('aria-pressed')==='true'")
            assert f"{len(archive['items'])} available" in page.locator("#newsCount").inner_text()
            page.locator("#relevance").select_option("strong")
            allowed={r["id"]:r for r in archive["items"] if r.get("match")=="issuer_code" and r.get("sourceIssuer") and r.get("regulatory") is True and r.get("relevance")=="strong"}
            displayed=page.locator("#newsGroups .news-item")
            assert displayed.count()>0
            for item in displayed.all():
                rid=item.get_attribute("data-record-id")
                assert rid in allowed and item.get_attribute("data-evidence")=="strong",rid
                source=allowed[rid]
                assert " ".join(item.locator(".news-item-title").inner_text().removesuffix(" ↗").split())==" ".join((source.get("headline") or source.get("english")).split()),rid
                assert item.locator(".news-item-title a").get_attribute("href")==source["url"],rid
            page.locator("#q").fill("no-such-headline-xyz")
            assert "No articles" in page.locator("#newsGroups").inner_text()
            page.locator("#q").fill("")
            page.locator("#relevance").select_option("all")
            page.locator("#d1Ticker").fill("NOVO-B.CO")
            page.locator("#d1Search").click()
            page.wait_for_function("document.querySelector('#d1Results').textContent.includes('Cloud archive search unavailable')")
            page.locator("#archiveMonth option").nth(1).wait_for(state="attached")
            month=page.locator("#archiveMonth option").nth(1).get_attribute("value")
            page.locator("#archiveMonth").select_option(month)
            page.locator("#loadArchive").click()
            page.wait_for_selector("#archivedResults .news-item")
            sel=page.get_by_role("combobox",name="Grid company",exact=True)
            assert sel.input_value()=="grid:XZAG:KOEI"
            assert "Port of Rijeka" in page.locator("#grid-issuer-news").inner_text()
            page.locator("#catalystPanel summary").click()
            page.wait_for_selector("#catalystEvidence select")
            assert page.locator("#newsGroups .nd-result-list").get_attribute("tabindex")=="0"
            assert page.locator("#newsGroups > .sw-v48-pager").count()==1
            assert page.locator("#newsGroups .nd-result-list").evaluate("(e)=>getComputedStyle(e).overflowY")== "auto"
            assert page.evaluate("document.documentElement.scrollWidth <= innerWidth+1")
            assert not errors,errors
            page.evaluate("scrollTo(0,0)")
            page.screenshot(path=str(OUT/f"batch4-news-desk-{width}.png"),full_page=True)
            check_intelligence(page,width)
            assert not errors,errors
            page.close()
        browser.close()
finally:
    server.shutdown();server.server_close()
