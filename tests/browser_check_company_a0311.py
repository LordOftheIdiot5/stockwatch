"""Approved company journey, isolated public artifact; no provider or account calls."""
import functools,hashlib,http.server,json,subprocess,tempfile,threading
from pathlib import Path
from playwright.sync_api import sync_playwright,expect
ROOT=Path(__file__).resolve().parents[1]
OUT=ROOT/"visual-audit/a0311-company"
OUT.mkdir(parents=True,exist_ok=True)
receipt={"checkout":subprocess.check_output(["git","rev-parse","HEAD"],cwd=ROOT,text=True).strip(),"cases":[]}
with tempfile.TemporaryDirectory() as tmp:
    artifact=Path(tmp)/"public"
    subprocess.run(["python","scripts/build_public_pages_v122.py","--out",str(artifact)],cwd=ROOT,check=True)
    assert not (artifact/"docs").exists()
    raw=(artifact/"data/company-relationships.json").read_bytes()
    assert hashlib.sha1(b"blob "+str(len(raw)).encode()+b"\0"+raw).hexdigest()=="94df56300223c8d5e6f948d5085dbe929d6b7432"
    server=http.server.ThreadingHTTPServer(("127.0.0.1",0),functools.partial(http.server.SimpleHTTPRequestHandler,directory=str(artifact)))
    threading.Thread(target=server.serve_forever,daemon=True).start()
    base=f"http://127.0.0.1:{server.server_port}/"
    try:
        with sync_playwright() as p:
            browser=p.chromium.launch()
            for width in (1440,390):
                for theme in ("light","dark"):
                    page=browser.new_page(viewport={"width":width,"height":900},color_scheme=theme,reduced_motion="reduce")
                    page.route("**/*",lambda r:r.continue_() if r.request.url.startswith(base) else r.abort())
                    errors=[];page.on("pageerror",lambda e:errors.append(str(e)))
                    page.goto(base+"company-preview.html?id=DOFG.OL")
                    row=page.locator("[data-relationship-id=dof-amplitude-surf]")
                    expect(row).to_be_visible()
                    expect(row).to_contain_text("50,000,000–100,000,000")
                    row.locator("summary").click()
                    expect(row.get_by_role("link",name="Original issuer disclosure")).to_be_visible()
                    expect(page.locator(".cp-capability-list [data-capability]")).to_have_count(13)
                    page.locator("#cp-watch-local").click()
                    expect(page.locator("#cp-watch-local")).to_have_attribute("aria-pressed","true")
                    page.reload()
                    expect(page.locator("#cp-watch-local")).to_have_attribute("aria-pressed","true")
                    page.locator("#cp-watch-local").click()
                    expect(page.locator("#cp-watch-local")).to_have_attribute("aria-pressed","false")
                    page.goto(base+"company-preview.html?id=HAUTO.OL")
                    expect(page.locator("#cp-evidence-count")).to_have_text("6 / 6 disclosed records")
                    page.locator("#cp-evidence-query").fill("battery")
                    expect(page.locator("#cp-evidence-count")).to_have_text("1 / 6 disclosed records")
                    page.locator("#cp-evidence-query").fill("no-match-0311")
                    expect(page.locator("#cp-evidence-count")).to_have_text("0 / 6 disclosed records")
                    page.locator("#cp-evidence-query").fill("")
                    expect(page.locator("#cp-evidence-rows")).to_contain_text("Amount not disclosed")
                    page.locator("#cp-commercial").scroll_into_view_if_needed()
                    assert page.evaluate("document.documentElement.scrollWidth<=innerWidth+1")
                    shot=OUT/f"company-{width}-{theme}.png";page.screenshot(path=str(shot),animations="disabled")
                    assert not errors,errors
                    receipt["cases"].append({"width":width,"theme":theme,"screenshot":shot.name,"sha256":hashlib.sha256(shot.read_bytes()).hexdigest()})
                    page.close()
            browser.close()
    finally:server.shutdown();server.server_close()
(OUT/"receipt.json").write_text(json.dumps(receipt,indent=2)+"\n")
print("A03-11 existing company evidence and local watchlist: 4 browser cases")
