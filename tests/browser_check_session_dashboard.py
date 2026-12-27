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

if __name__ == "__main__":
    with sync_playwright() as pw:
        browser = pw.chromium.launch(args=["--enable-unsafe-swiftshader"])
        for width in (390, 1440):
            run(browser, width)
        source_states(browser)
        browser.close()
