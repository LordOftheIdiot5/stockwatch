"""V105: Data Health daily coverage rendering on real 500-listing snapshot, desktop/mobile."""
from __future__ import annotations

import functools
import http.server
import json
import threading
import sys
from pathlib import Path

from playwright.sync_api import sync_playwright

ROOT = Path(__file__).resolve().parents[1]


sys.path.insert(0, str(ROOT / "scripts"))
from daily_price_coverage_v105 import build, attach_directory


def main():
    def read(path):
        return json.loads((ROOT / path).read_text(encoding="utf-8"))
    score, queue = build(read("data/listing-coverage-v1.json"), read("data/signals.json"),
                         read("data/source-health.json"), read("scripts/source_entitlements_v102.json"),
                         grid=read("data/grid-listing-expansion-v1.json"))
    attach_directory(score, queue)
    server = http.server.ThreadingHTTPServer(
        ("127.0.0.1", 0),
        functools.partial(http.server.SimpleHTTPRequestHandler, directory=str(ROOT))
    )
    threading.Thread(target=server.serve_forever, daemon=True).start()
    results = []
    try:
        with sync_playwright() as pw:
            browser = pw.chromium.launch(headless=True, args=["--no-sandbox"])
            for width in (390, 1440):
                page = browser.new_page(viewport={"width": width, "height": 900})
                errors = []
                page.route("**/*", lambda route: route.continue_() if route.request.url.startswith(
                    f"http://127.0.0.1:{server.server_port}/") else route.abort())
                page.on("pageerror", lambda err: errors.append(str(err)))
                page.goto(f"http://127.0.0.1:{server.server_port}/health.html",
                          wait_until="domcontentloaded", timeout=30000)
                root = page.locator("#dailyPriceCoverage")
                root.locator(".sw105-table tbody tr").first.wait_for(timeout=25000)
                assert root.locator(".sw105-stat").count() == 6
                assert "Research listings" in root.inner_text()
                assert "Still without a price" in root.inner_text()
                assert "Monitored session comparable" in root.inner_text()
                assert root.locator(".sw105-table tbody tr").count() >= 10
                assert page.locator("#marketCoverage").count() == 1
                assert page.locator("#venuePriceEvidence").count() == 1
                assert page.locator('a[href="data/daily-price-recovery-v105.json"]').count() == 0  # unpublished operator queue (B6)
                assert page.evaluate("document.documentElement.scrollWidth <= innerWidth + 2")
                # Exercise the same aggregate component on the menu destination.
                # Use a fresh in-memory report so no generated snapshot changes.
                desk = browser.new_page(viewport={"width": width, "height": 900})
                desk.on("pageerror", lambda err: errors.append(str(err)))
                requests = []
                def serve(route):
                    requests.append(route.request.url)
                    if "daily-price-coverage-v105.json" in route.request.url:
                        return route.fulfill(json=score)
                    if route.request.url.startswith(f"http://127.0.0.1:{server.server_port}/"):
                        return route.continue_()
                    return route.abort()
                desk.route("**/*", serve)
                desk.goto(f"http://127.0.0.1:{server.server_port}/health-v2.html",
                          wait_until="domcontentloaded")
                panel = desk.locator("#dailyPriceCoverage section")
                panel.get_by_text("Price gaps across the full directory").wait_for()
                d = score["directory"]
                assert f"{d['dated']} of {d['listings']} listings" in panel.inner_text()
                assert "display, retention and export" in panel.inner_text()
                assert "BBG" not in panel.inner_text() and "MERK" not in panel.inner_text()
                assert desk.evaluate("document.documentElement.scrollWidth <= innerWidth + 2")
                d["gapReview"]["counts"]["mapping"] += 1
                desk.reload(wait_until="domcontentloaded")
                panel.get_by_text("The full directory review is unavailable", exact=False).wait_for()
                assert desk.locator("#dailyPriceCoverage .sw105-stat").count() == 6
                assert not any("daily-price-recovery" in url for url in requests)
                d["gapReview"]["counts"]["mapping"] -= 1
                desk.close()
                assert not errors, errors
                output = ROOT / "workspace-previews"
                output.mkdir(exist_ok=True)
                page.screenshot(path=str(output/f"v105-daily-coverage-{width}.png"),
                                animations="disabled")
                results.append({"width": width, "venueRows": root.locator(".sw105-table tbody tr").count(),
                                "errors": errors})
                page.close()
            browser.close()
    finally:
        server.shutdown()
        server.server_close()
    print(json.dumps({"result": "passed", "devices": results}))


if __name__ == "__main__":
    main()
