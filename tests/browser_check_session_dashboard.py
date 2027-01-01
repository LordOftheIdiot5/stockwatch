"""Part 2D browser regression against an allowlisted Stockwatch build or public origin."""
import os
from playwright.sync_api import sync_playwright

ROOT = os.environ["STOCKS_TEST_URL"].rstrip("/") + "/"


def run(browser, width):
    page = browser.new_page(viewport={"width": width, "height": 900}, reduced_motion="no-preference" if width in (390, 1440) else "reduce",
                            has_touch=width < 980, is_mobile=width < 980)
    errors = []
    page.on("pageerror", lambda exc: errors.append(str(exc)))
    page.set_default_timeout(16000)
    # Capture the first rendered counts even when the request for the directory is slow.
    page.add_init_script("""
        window.countSnapshots = new Set();
        new MutationObserver(() => {
          const cards = document.querySelectorAll("#sw2-kpis .nk-value");
          if (cards.length === 6) window.countSnapshots.add(Array.from(cards, el => el.textContent).join("|"));
        }).observe(document, {subtree: true, childList: true, characterData: true});
    """)
    page.goto(ROOT, wait_until="domcontentloaded")
    page.locator("#sw2-breadth .sw2-bar").wait_for()
    assert 1 <= page.locator("#session-board a[data-move]").count() <= 6
    assert page.locator("#session-board a[data-move]").first.inner_text().strip()
    assert 1 <= page.locator("#session-latest a").count() <= 2
    assert page.locator("#sw2-kpis .sw2-kpi").count() == 6
    coverage = page.request.get(ROOT + "data/onboarding-registry.json").json()["companyCoverage"]
    assert coverage["total"] == coverage["listed"] + coverage["unlisted"]
    assert page.locator("#sw2-kpis .nk-value").first.inner_text().replace(",", "") == str(coverage["total"])
    page.evaluate("() => new Promise(resolve => requestAnimationFrame(() => requestAnimationFrame(() => resolve(true))))")
    assert page.evaluate("window.countSnapshots.size") == 1
    assert "today" not in page.inner_text("#sw2-comm").lower()
    assert "today" not in page.inner_text("#sw2-coverage").lower()
    assert page.evaluate("document.documentElement.scrollWidth<=innerWidth+1"), width
    if width == 1440:
        page.evaluate("document.documentElement.style.zoom='200%'")
        assert page.evaluate("document.documentElement.scrollWidth<=innerWidth+1")
        page.evaluate("document.documentElement.style.zoom=''")
    assert page.locator(".sw2-top form[role=search]").count() == 1
    assert page.locator(".sw2-top-logo").is_visible()
    assert page.locator(".market-primary").is_visible() == (width > 760)
    assert page.locator("#sw2-fresh").is_visible()
    assert "Price date" in page.locator("#sw2-breadth .sw2-kpi-foot").inner_text()
    if width <= 760:
        assert page.locator("#session-board a[data-move]:visible").count() <= 2
    for theme in ["light", "dark"]:
        page.locator(".market-mode").click()
        assert page.locator("html").get_attribute("data-theme") == theme
        assert page.evaluate("document.documentElement.scrollWidth <= innerWidth+1")
    nav = page.locator(".sw2-nav")
    drawer = page.locator("#sw2-drawer")
    menu = page.locator(".sw2-menu")
    if menu.is_visible():
        menu.click()
        assert drawer.is_visible()
        assert nav.locator("a").evaluate_all("els=>els.map(a=>a.href)") == drawer.locator("a").evaluate_all("els=>els.map(a=>a.href)")
        page.keyboard.press("Escape")
        assert not drawer.is_visible()
        menu.click()
        nav = drawer
    assert nav.locator("a").count() >= 34
    nav.get_by_role("searchbox").fill("macro")
    assert nav.locator("a:visible").count() == 1
    nav.locator("a:visible").click()
    page.wait_for_url("**#economy")
    page.locator("#sw2-macro svg").first.wait_for()
    assert not drawer.is_visible()
    assert page.locator(".sw2-nav a[aria-current]").first.get_attribute("href").endswith("#economy")
    assert not errors, errors
    print("PASS session, stories, navigation and scope", width)
    page.close()



def desk_navigation(browser, width, path):
    page = browser.new_page(viewport={"width": width, "height": 730}, reduced_motion="reduce",
                            has_touch=width < 760, is_mobile=width < 760)
    page.set_default_timeout(30000)
    errors = []
    page.on("pageerror", lambda exc: errors.append(str(exc)))
    page.goto(ROOT + path, wait_until="domcontentloaded")
    title = page.locator("#cp-title" if path else "#sw2-headline")
    page.locator("#cp-view .cp-actions" if path else "#sw2-breadth .sw2-bar").first.wait_for()
    button, drawer = page.locator(".sw2-menu"), page.locator("#sw2-drawer")
    for theme in ("dark", "light"):
        if theme == "light":
            page.locator(".market-mode").click()
            assert page.locator("html").get_attribute("data-theme") == theme
        if path:
            brief = page.locator(".cp-summary")
            assert brief.is_visible()
            assert not any(line.strip() == "\u00b7" for line in brief.inner_text().splitlines())
        y = title.bounding_box()["y"]
        button.press("Enter")
        field = drawer.get_by_role("searchbox")
        assert field.evaluate("el => document.activeElement === el")
        assert abs(title.bounding_box()["y"] - y) <= 1
        assert drawer.evaluate("el => el.getBoundingClientRect().bottom <= innerHeight")
        assert page.evaluate("document.documentElement.scrollWidth <= innerWidth + 1")
        assert drawer.locator("a:visible").count() >= 34
        assert drawer.locator("a:visible").evaluate_all("aa => aa.every(a => a.offsetHeight >= 44)")
        field.fill("no-matching-tool")
        assert drawer.locator("a:visible").count() == 0
        field.press("Escape")
        assert not field.input_value()
        last = drawer.locator("a:visible").last
        last.focus()
        assert last.evaluate("a => a.getBoundingClientRect().bottom <= innerHeight + 1")
        page.keyboard.press("Escape")
        assert drawer.is_hidden() and button.evaluate("el => el === document.activeElement")
        button.click()
        field.fill("macro")
        assert drawer.locator("a:visible").count() == 1
        drawer.get_by_role("button", name="Close", exact=True).click()
        assert drawer.is_hidden()
        button.click()
        assert not field.input_value()
        page.locator(".sw2-top-logo").focus()
        assert drawer.is_hidden()
        print("PASS desk navigation", width, path or "overview", theme)
    assert not errors, errors
    page.close()


def responsive_wire(browser):
    page = browser.new_page(viewport={"width": 390, "height": 960}, reduced_motion="reduce")
    errors = []
    page.on("pageerror", lambda exc: errors.append(str(exc)))
    page.goto(ROOT, wait_until="domcontentloaded")
    page.locator("#session-latest a").first.wait_for()
    page.wait_for_function("document.querySelector('#sw2-globe-frame').contentWindow.NORDL_MAP_READY === true", timeout=60000)
    for width in (320, 390, 1024, 1440, 1920, 2560, 3323, 390):
        page.set_viewport_size({"width": width, "height": 960})
        for theme in ("light", "dark"):
            page.locator(".market-mode").press("Enter")
            assert page.locator("html").get_attribute("data-theme") == theme
            page.evaluate("() => new Promise(resolve => requestAnimationFrame(() => requestAnimationFrame(() => resolve(true))))")
            assert page.evaluate("document.documentElement.scrollWidth <= innerWidth+1"), width
            frame = page.locator("#sw2-globe-frame").bounding_box()
            rail = page.locator(".session-wire").bounding_box()
            assert 500 <= frame["height"] <= 840, frame
            if width <= 760:
                assert rail["y"] + rail["height"] <= frame["y"], width
            if width >= 1920:
                assert rail["x"] >= frame["x"] + frame["width"], (width, rail, frame)
                assert page.locator(".sw2-hero-grid").bounding_box()["width"] >= 0.8 * width
                assert page.locator(".session-wire a small").first.inner_text().strip()
                urls = page.locator(".session-wire a[target=_blank]").evaluate_all("aa => aa.map(a => a.href)")
                assert len(set(urls)) == len(urls)
                assert page.locator("#wire-more").evaluate("e => getComputedStyle(e).display !== 'none'")
            print("PASS layout", width, theme, round(frame["width"]), round(rail["width"]))
        if os.environ.get("STOCKS_LAYOUT_SHOTS") and width in (390, 1920, 3323):
            page.screenshot(path=os.path.join(os.environ["STOCKS_LAYOUT_SHOTS"], f"layout-{width}.png"))
    assert page.locator(".sw2-views-more").get_attribute("href") == "intelligence-map/"
    page.locator('.sw2-views [data-view="moves"]').press("Enter")
    assert page.locator("#sw2-moves").is_visible()
    page.locator('.sw2-views [data-view="globe"]').press("Enter")
    assert page.locator("#sw2-globe-frame").is_visible()
    assert not errors, errors
    page.close()


def source_states(browser):
    page = browser.new_page(viewport={"width": 390, "height": 844}, reduced_motion="reduce")
    page.set_default_timeout(15000)
    rows = [
        dict(ticker="A", name="Retained", close=101, currency="EUR", previous=dict(date="2025-02-28",close=100), changePct=1, date="2025-03-03", priceStatus="retained"),
        dict(ticker="B", name="Reported", changePct=-2, date="2025-03-03"),
        dict(ticker="C", name="Older", changePct=10, date="2025-02-28"),
        dict(ticker="D", name="Unknown", changePct=None),
    ]
    data = dict(companies=rows, generated="2025-03-04T18:12:00Z", marketComparisonDate="2025-03-03")
    page.route("**/data/signals.json", lambda route: route.fulfill(json=data))
    page.goto(ROOT, wait_until="domcontentloaded")
    page.locator("#sw2-breadth .sw2-bar").wait_for()
    assert "Last available" in page.text_content("#sw2-date")
    assert "2 of 4" in page.inner_text("#sw2-breadth")
    assert page.locator("#move-search").is_hidden()
    assert "Older" not in page.inner_text("#session-board")
    assert "3 March 2025" in page.inner_text("#sw2-breadth") or "3 Mar 2025" in page.inner_text("#sw2-breadth")
    assert "Fresh" not in page.inner_text("#sw2-breadth")
    missing = page.locator('#sw2-heat a[data-t="D"]')
    assert "price unavailable" in missing.get_attribute("aria-label")
    missing.focus()
    assert "price unavailable" in page.inner_text("#sw2-tip")
    assert "retained" in page.inner_text("#session-board").lower()
    assert "Prev close 100" in page.inner_text("#session-board")
    assert "101 EUR" in page.inner_text("#session-board")
    prices = page.evaluate("""async () => {
      const {quoteNumber} = await import('/sw2/common-v2.js?v=2h10');
      return [Math.fround(16.87), Math.fround(0.0226), Math.fround(1.81), 26.805, 0.000012345].map(quoteNumber);
    }""")
    assert prices == ['16.87','0.0226','1.81','26.805','0.000012345'], prices
    data["companies"] = [dict(ticker="X", name="Undated", changePct=5)]
    page.reload(wait_until="domcontentloaded")
    page.locator("#session-board .sw2-empty").wait_for()
    assert "Undated" not in page.inner_text("#session-board")
    assert not page.locator("#sw2-breadth .sw2-bar").count()
    page.locator("#sw2-filings a").first.wait_for()
    print("PASS closed session, retained prices, missing dates and independent filings")
    page.close()


def supply_spotlight(browser, width):
    """Use a separate disclosed award, deliberately unrelated to the top move."""
    page = browser.new_page(viewport={"width": width, "height": 850}, reduced_motion="reduce")
    page.clock.set_fixed_time("2027-02-01T11:00:00Z")
    page.set_default_timeout(20000)
    # The map runs its own independent graph loader. Test the homepage
    # with only the public graph and signed directory fixtures below.
    page.route("**/intelligence-map/globe.html", lambda r: r.fulfill(body="<html></html>", content_type="text/html"))
    page.route("**/data/**", lambda r: r.fulfill(json={}))
    errors = []
    page.on("pageerror", lambda exc: errors.append(str(exc)))
    companies = [dict(id=t,name=t,kind="listed",aliases=[],listingIds=[t]) for t in ["ONE.OL","TWO.OL"]]
    registry = dict(signed=True,generation=1,payloadHash="a"*64,
                    companyCoverage=dict(generation=1,total=2,listed=2,unlisted=0))
    page.route("**/data/company-directory-v1.json", lambda r: r.fulfill(json=dict(
        schema=1,generation=1,payloadHash="a"*64,companies=companies)))
    page.route("**/data/onboarding-registry.json", lambda r: r.fulfill(json=registry))
    entities = [dict(id="one",name="Provider",listingId="ONE.OL"),dict(id="two",name="Operator",listingId="TWO.OL")]
    award = dict(id="reviewed-comparison",type="service_contract",subject="Equipment maintenance",
                 status="award_announced",evidenceStatus="issuer_disclosed",actualCashFlow=False,
                 disclosedOn="2026-11-26",reviewedOn="2026-12-30",sourceLocator="Opening paragraph",
                 sourceUrl="https://issuer.example/notice",**{"from":"one","to":"two"})
    graph = dict(schemaVersion=1,compiledOn="2026-12-30",entities=entities,relationships=[award])
    page.route("**/data/company-relationships.json", lambda r:r.fulfill(json=graph))
    page.goto(ROOT, wait_until="domcontentloaded")
    panel = page.locator("#brief-atlas")
    panel.locator("a").first.wait_for()
    assert "Provider → Operator" in panel.inner_text()
    assert "2026-11-26" in panel.inner_text() and "Equipment maintenance" in panel.inner_text()
    assert panel.locator("a").first.get_attribute("href") == "intelligence-map/?company=ONE.OL&disclosure=reviewed-comparison"
    assert panel.locator("a").last.get_attribute("href") == award["sourceUrl"]
    assert page.evaluate("document.documentElement.scrollWidth <= innerWidth+1")
    if width == 375:
        # Verify omission rather than displaying a weaker or ambiguous match.
        for change in [
            dict(private=True),
            dict(relationships=[dict(award,actualCashFlow=True)]),
            dict(relationships=[dict(award,restricted=True)]),
            dict(relationships=[dict(award,disclosedOn="2027-02-02")]),
            dict(relationships=[dict(award,sourceUrl="javascript:alert(1)")]),
            dict(relationships=[award, award]),
            dict(entities=[entities[0],dict(entities[1],listingId="TWO-B.OL")]),
            dict(entities=[*entities,dict(entities[0],id="another")]),
        ]:
            assert page.evaluate("""async ([data, graph]) => {
                const url = document.querySelector('script[src^="sw2/stockwatch-v2.js"]').src;
                return !(await import(url)).atlasExample(data, graph);
            }""", [dict(issuersV1=dict(schema=1,generation=1,payloadHash="a"*64,companies=companies),
                         onboard=registry), {**graph, **change}]), change
    assert not errors, errors
    print("PASS independent supply spotlight", width)
    page.close()

def move_evidence(browser, width=390):
    """Use a fixed scan, independent of today's order, prices and archive."""
    page = browser.new_page(viewport={"width": width, "height": 900}, reduced_motion="reduce")
    page.set_default_timeout(12000)
    page.clock.set_fixed_time("2025-03-05T05:30:00Z")
    errors, requests = [], []
    page.on("pageerror", lambda exc: errors.append(str(exc)))
    def quote(code, pct, **overrides):
        row = dict(ticker=code+".OL", name=code, sector="Health", exchange="Oslo",
                   date="2025-03-03", changePct=pct, close=100+pct, currency="NOK",
                   thin=False, priceObservedAt="2025-03-04T18:12:00Z",
                   previous=dict(date="2025-02-28", close=100), priceStatus="reported", sessionComplete=True)
        return {**row, **overrides}
    rows = [quote("A", -9, volume=600, medianVolume=200, rvol=3),
            quote("B", 5), quote("C", 1), quote("D", 2),
            quote("OLD", 11, date="2025-02-28", previous=dict(date="2025-02-27", close=100)),
            quote("KEPT", 12, priceStatus="retained"), quote("OPEN", 13, sessionComplete=False),
            quote("THIN", 19, thin=True), quote("FX", 6, currency="EUR"),
            quote("FORECAST", 18, priceObservedAt="2025-03-20T18:12:00Z"),
            quote("STALE", 15, previous=dict(date="2025-02-20",close=100)),
            quote("MIXED", 25, previous=dict(date="2025-02-27", close=100)),
            quote("DUP", 14), quote("DUP", 14), quote("BAD", 19, close=107)]
    rows.extend([quote("ZERO",22,volume=0),quote("NOCMP",20,comparisonEligible=False),
                 quote("OTHER",17,previous=dict(date="2025-02-28",close=100,ticker="B.OL")),
                 quote("ALT",8),quote("E1",6),quote("E2",7)])
    aliases={"A.OL":["ALT.OL"],"E1.OL":["E2.OL"]}
    ids=sorted({r["ticker"] for r in rows}-{"ALT.OL","E2.OL"})
    directory=[dict(id=t,name=t,kind="listed",aliases=[],listingIds=[t]+aliases.get(t,[])) for t in ids]
    registry=dict(signed=True,generation=1,payloadHash="a"*64,
                  companyCoverage=dict(generation=1,total=len(ids),listed=len(ids),unlisted=0))
    page.route("**/data/company-directory-v1.json",lambda r:r.fulfill(json=dict(
        schema=1,generation=1,payloadHash="a"*64,companies=directory)))
    page.route("**/data/onboarding-registry.json",lambda r:r.fulfill(json=registry))
    scan = dict(companies=rows, generated="2025-03-04T18:12:00Z", marketComparisonDate="2025-03-03")
    watch = [dict(ticker=r["ticker"],name=r["name"],sector=r["sector"],exchange=r["exchange"]) for r in rows]
    valid = dict(ticker="B.OL", name="B", sourceIssuer="B", publisher="Oslo NewsWeb",
                 type="disclosure", sourceFeed="newsweb", sourceDomain="newsweb.oslobors.no",
                 identityTier="issuer_verified", match="issuer_code", relevance="strong",
                 url="https://newsweb.oslobors.no/message/12345", published="2025-03-03T06:00:17Z",
                 headline="Company update")
    assert page.viewport_size["width"] == width
    # Any leak would displace B with the larger move A.
    invalid = [dict(valid, ticker="A.OL", name="A", sourceIssuer="A") | change for change in (
        dict(sourceIssuer="B"), dict(ticker="C.OL"), dict(name="Other"), dict(sourceDomain="example.org"),
        dict(published="2025-03-02T06:00:00Z"), dict(published="2025-03-03T15:25:01Z"),
        dict(published="2025-03-03"), dict(duplicate=True), dict(routine=True), dict(private=True),
        dict(reviewOnly=True), dict(reviewStatus="pending"), dict(publishable=False),
        dict(identityTier="review_candidate"), dict(url="https://newsweb.oslobors.no.example.org/message/12345"))]
    page.route("**/data/signals.json", lambda r: r.fulfill(json=scan))
    page.route("**/watchlist.json", lambda r: r.fulfill(json={"tickers":watch}))
    # Keep each negative control independent of the valid message identity.
    for index, notice in enumerate(invalid):
        if notice["url"]==valid["url"]:
            notice["url"]="https://newsweb.oslobors.no/message/"+str(21000+index)
    conflict=dict(valid,ticker="A.OL",name="A",sourceIssuer="A",url="https://newsweb.oslobors.no/message/88888")
    restricted=dict(conflict,url="https://newsweb.oslobors.no/message/77777")
    invalid.extend([conflict,dict(conflict,headline="Contradictory copy"),
                    restricted,dict(restricted,privateOnly=True)])
    page.route("**/data/news-latest.json", lambda r: r.fulfill(json={"items":invalid}))
    def monthly(route):
        requests.append(route.request.url)
        if len(requests) == 1:
            route.fulfill(status=503, body="Unavailable")
        else:
            route.fulfill(json=dict(month="2025-03", items=[conflict,restricted,valid]))
    page.route("**/data/news-store/*.json", monthly)
    page.goto(ROOT, wait_until="domcontentloaded")
    button, title = page.locator("#move-search"), page.locator("#sw2-headline")
    button.wait_for()
    assert title.inner_text() == "A −9.00%" or title.inner_text() == "A -9.00%"
    assert "11.00 percentage points below the median (+2.00%) of 3 sector peers" in page.inner_text("#sw2-lede")
    assert "No verified explanation" in page.inner_text("#sw2-lede")
    assert "1 incomplete reading excluded" in page.inner_text("#sw2-lede")
    assert "3.00×" in page.inner_text("#sw2-lede")
    graphic = page.locator("#move-graphic")
    assert "100 NOK" in graphic.inner_text() and "91 NOK" in graphic.inner_text()
    assert "3.00×" in graphic.inner_text() and "Sector median" in graphic.inner_text()
    assert graphic.locator(".loss").count() == 1 and graphic.locator(".gain").count() == 1
    assert not requests
    button.click()
    page.get_by_text("Oslo archive unavailable.").wait_for()
    assert title.inner_text().startswith("A ")
    button.click()
    page.locator("#move-update a").wait_for()
    assert title.inner_text() == "B +5.00%"
    assert "Volume comparison unavailable" in page.inner_text("#sw2-lede")
    assert "105 NOK" in graphic.inner_text() and "91 NOK" not in graphic.inner_text()
    assert not graphic.locator(".brief-volume").count()
    assert "06:00 UTC" in page.inner_text("#move-update")
    assert page.locator("#move-update a").get_attribute("href") == valid["url"]
    button.click()
    assert title.inner_text().startswith("A ") and not page.inner_text("#move-update")
    button.click()
    assert title.inner_text() == "B +5.00%"
    assert requests == [ROOT+"data/news-store/2025-03.json"]*2
    assert "Cause unconfirmed" in page.inner_text("#move-update") and "Completed sessions" in page.inner_text("#sw2-lede")
    assert "2025-02-28 to 2025-03-03" in page.inner_text("#sw2-lede")
    assert page.evaluate("document.documentElement.scrollWidth <= innerWidth+1")
    # A mixed cohort is not a sector. A disclosure for B must never replace A on load.
    for row in rows+watch:
        row["sector"] = "Original ten"
    page.route("**/data/news-latest.json", lambda r: r.fulfill(json={"items":[valid]}))
    page.reload(wait_until="domcontentloaded")
    button.wait_for()
    assert title.inner_text().startswith("A ") and "3 other stocks" in page.inner_text("#sw2-lede")
    button.click()
    assert title.inner_text() == "B +5.00%" and len(requests) == 2
    for r in rows:
        if r["ticker"]=="D.OL":r["comparisonEligible"]=False
    page.reload(wait_until="domcontentloaded")
    button.wait_for()
    assert "Too few matching stocks" in page.inner_text("#sw2-lede")
    page.clock.set_fixed_time("2025-03-16T05:30:00Z")
    page.reload(wait_until="domcontentloaded")
    page.locator("#sw2-breadth .sw2-bar").wait_for()
    assert title.inner_text() == "Market breadth" and button.is_hidden()
    assert not graphic.inner_text().strip()
    assert page.evaluate("document.documentElement.scrollWidth <= innerWidth+1")
    assert not errors, errors
    page.close()
    print("PASS relative move sample, verified disclosure, archive retry and toggle")



def investor_directory(browser, width):
    page = browser.new_page(viewport={"width":width,"height":850}, reduced_motion="reduce",
                            has_touch=width < 760, is_mobile=width < 760)
    page.set_default_timeout(15000)
    errors = []
    page.on("pageerror",lambda exc: errors.append(str(exc)))
    page.goto(ROOT+"investors.html?investor=INV030",wait_until="domcontentloaded")
    title = page.locator("#iv-detail-title")
    title.wait_for()
    assert title.inner_text() == "Norges Bank"
    roster = page.request.get(ROOT+"data/investors-public-v1.json").json()["investors"]
    assert len(roster) >= 30 and page.locator(".iv-pick").count() == len(roster)
    assert "zero ownership" in page.inner_text("#iv-detail-state")
    for theme in ("dark","light"):
        if theme == "light":
            page.locator(".market-mode").click()
        assert page.locator("html").get_attribute("data-theme") == theme
        assert page.evaluate("document.documentElement.scrollWidth <= innerWidth+1")
        toggle = page.locator(".sw2-menu")
        toggle.press("Enter")
        drawer = page.locator("#sw2-drawer")
        assert drawer.locator("a").count() == 34
        assert page.locator(".market-investors[aria-current]").is_visible()
        drawer.get_by_role("searchbox").fill("macro")
        assert drawer.locator("a:visible").count() == 1
        page.keyboard.press("Escape")
        page.keyboard.press("Escape")
        assert drawer.is_hidden() and toggle.evaluate("el=>el===document.activeElement")
    page.locator("#iv-clear").click()
    assert page.locator('[data-id="INV030"]').evaluate("el=>el===document.activeElement")
    page.locator("#iv-country").select_option("NO")
    assert page.locator(".iv-pick").count() == sum(r["country"] == "NO" for r in roster)
    # A later group can share a family name. Check all results, then open the exact ID.
    import unicodedata
    def fold(name):
        text = unicodedata.normalize("NFD", name.lower()).replace("ø", "o").replace("æ", "ae")
        return "".join(c for c in text if not unicodedata.category(c).startswith("M"))
    page.locator("#iv-search").fill("Rokke")
    expected = [r["id"] for r in roster if r["country"] == "NO" and "rokke" in fold(r["name"])]
    actual = page.locator(".iv-pick").evaluate_all("items => items.map(el => el.dataset.id)")
    assert sorted(actual) == sorted(expected) and "INV004" in actual
    page.locator('.iv-pick[data-id="INV004"]').press("Enter")
    assert title.evaluate("el=>el===document.activeElement && el.getBoundingClientRect().bottom <= innerHeight+1")
    assert "INV004" in page.url and "Røkke" in title.inner_text()
    page.locator("#iv-chart button[value='SE']").click()
    assert "investor=" not in page.url and page.locator(".iv-pick").count() == sum(r["country"] == "SE" for r in roster)
    assert title.inner_text() == f"{len(roster)} groups across {len({r['country'] for r in roster})} countries"
    assert not errors, errors
    print("PASS investor directory",width)
    page.close()


def investor_unavailable(browser):
    page = browser.new_page(viewport={"width":375,"height":820})
    page.set_default_timeout(12000)
    url = ROOT + "investors.html?investor=INV001&investor=INV002"
    page.goto(url,wait_until="domcontentloaded")
    page.locator("#iv-detail-title").wait_for()
    assert "unavailable" in page.inner_text("#iv-detail-title")
    initial = page.request.get(ROOT+"data/investors-public-v1.json").json()
    snapshot = {}
    page.route("**/data/investors-public-v1.json",lambda r:r.fulfill(json=snapshot) if snapshot else r.fulfill(status=503))
    for change in [None, dict(generatedAt="2026-12-31T00:00:00Z"), dict(observations=[{"investorId":"INV001"}]),
                   dict(investors=[dict(initial["investors"][0],name="Renamed"),*initial["investors"][1:]]),
                   dict(investors=initial["investors"][:-1]), dict(private=True)]:
        snapshot = {**initial,**change} if change else {}
        page.reload(wait_until="domcontentloaded")
        page.locator("#iv-status").filter(has_text="unavailable").wait_for()
        assert page.locator("#iv-content").is_hidden() and not page.locator(".iv-pick").count()
        assert page.locator(".sw2-menu").is_visible()
    print("PASS investor unavailable, altered and restricted inputs")
    page.close()

def investor_profile(browser, width):
    from urllib.parse import quote, parse_qs, urlsplit
    page = browser.new_page(viewport={"width":width,"height":850}, reduced_motion="reduce",
                            has_touch=width < 760, is_mobile=width < 760)
    page.set_default_timeout(15000)
    errors = []
    page.on("pageerror",lambda exc: errors.append(str(exc)))
    directory_data = page.request.get(ROOT+"data/company-directory-v1.json").json()
    roster = page.request.get(ROOT+"data/investors-public-v1.json").json()["investors"]
    classes = next(c["listingIds"] for c in directory_data["companies"] if len(c["listingIds"]) > 1)
    def visit(key,params):
        page.goto(ROOT+"company-preview.html?id="+quote(key)+params+"#cp-investors",wait_until="domcontentloaded")
        page.locator("#cp-investors").wait_for()
    target = page.locator("#cp-investor-context")
    link = target.locator("a")
    for key in classes[:2]:
        visit(key,"&investor=INV030")
        link.wait_for()
        assert "Norges Bank" in link.inner_text() and "unpublished" in target.inner_text()
        assert link.get_attribute("href").endswith("/investors.html?investor=INV030")
        assert page.evaluate("document.activeElement.id === 'cp-investors'")
        assert page.evaluate("document.documentElement.scrollWidth <= innerWidth+1")
        href = page.locator("#cp-investor-map").get_attribute("href")
        assert parse_qs(urlsplit(href).query) == {"company":[key],"investor":["INV030"]}
        assert page.locator("#cp-ownership").count() == 1
        page.keyboard.press("Tab")
        assert link.evaluate("el=>el===document.activeElement")
        original = page.url
        link.press("Enter")
        directory = page.frame_locator("#iv-overlay iframe")
        directory.locator("#iv-detail-title").filter(has_text="Norges Bank").wait_for()
        assert page.evaluate("""() => {
          const overlay=document.querySelector('#iv-overlay'), back=overlay.querySelector('button').getBoundingClientRect();
          const frame=overlay.querySelector('iframe').contentDocument.documentElement;
          return overlay.scrollWidth <= overlay.clientWidth+1 && back.left >= 0 && back.right <= innerWidth &&
                 back.top >= 0 && back.bottom <= innerHeight && frame.scrollWidth <= frame.clientWidth+1;
        }""")
        directory.locator("#iv-country").select_option("NO")
        assert directory.locator(".iv-pick").count() == sum(r["country"] == "NO" for r in roster)
        standalone = page.locator("#iv-overlay > a")
        assert standalone.is_visible() and standalone.get_attribute("href") == link.get_attribute("href")
        assert standalone.get_attribute("rel") == "noopener noreferrer"
        if key == classes[0]:
            directory.locator("#iv-search").press("Escape")
        else:
            page.locator("#iv-overlay button").press("Enter")
        page.wait_for_function("!document.querySelector('#iv-overlay')")
        assert page.url == original and link.evaluate("el=>el===document.activeElement")
    size = len(roster)
    for params in (f"&investor=INV{size+1:03d}","&investor=Norges","&investor=INV030&investor=INV030",
                   "&id="+quote(classes[1])+"&investor=INV030"):
        visit(classes[0],params)
        link.wait_for()
        assert "unavailable" in target.inner_text() and "investor=" not in link.get_attribute("href")
        assert "investor=" not in page.locator("#cp-investor-map").get_attribute("href")
    unlisted = next(c["id"] for c in directory_data["companies"] if c["kind"] == "unlisted")
    visit(unlisted,"")
    link.wait_for()
    assert "Holdings unpublished" in target.inner_text()
    assert "investor=" not in page.locator("#cp-investor-map").get_attribute("href")
    page.route("**/investors.html",lambda r:r.fulfill(status=503,body="Offline"))
    link.press("Enter")
    assert page.locator("#iv-overlay > a").is_visible()
    page.locator("#iv-overlay button").press("Enter")
    page.wait_for_function("!document.querySelector('#iv-overlay')")
    assert link.evaluate("el=>document.activeElement===el")
    page.route("**/data/investors-public-v1.json",lambda r:r.fulfill(status=503))
    visit(classes[0],"&investor=INV030")
    target.filter(has_text="unavailable").wait_for()
    page.locator('.cp-actions a[href="#cp-ownership"]').press("Enter")
    assert page.url.endswith("#cp-ownership") and not errors, errors
    print("PASS investor profile and class isolation",width)
    page.close()


if __name__ == "__main__":
    with sync_playwright() as pw:
        browser = pw.chromium.launch(args=["--enable-unsafe-swiftshader"])
        for width in (390, 1440):
            run(browser, width)
        for width in (375, 1440):
            for path in ("", "company-preview.html?id=ref%3AXOSL%3AEQNR"):
                desk_navigation(browser, width, path)
        responsive_wire(browser)
        source_states(browser)
        for width in (375,1440):
            supply_spotlight(browser,width)
        for width in (320,390,1440):
            move_evidence(browser,width)
        for width in (320,390,1024,1440):
            investor_directory(browser,width)
        investor_unavailable(browser)
        for width in (320,375,1440):
            investor_profile(browser,width)
        browser.close()
