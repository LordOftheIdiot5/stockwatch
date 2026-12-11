"""Browser route and boundary acceptance; use existing authorized isolated Chromium job."""
import functools,hashlib,http.server,json,sys,tempfile,threading,subprocess
from pathlib import Path
from playwright.sync_api import sync_playwright,expect
ROOT=Path(__file__).resolve().parents[1]
OUT=Path(sys.argv[1]);OUT.mkdir(parents=True,exist_ok=True)
cases=[]
with tempfile.TemporaryDirectory() as temp:
    artifact=Path(temp)/"public"
    subprocess.run([sys.executable,"scripts/build_public_pages_v122.py","--out",str(artifact)],cwd=ROOT,check=True)
    server=http.server.ThreadingHTTPServer(("127.0.0.1",0),functools.partial(http.server.SimpleHTTPRequestHandler,directory=str(artifact)))
    threading.Thread(target=server.serve_forever,daemon=True).start()
    base=f"http://127.0.0.1:{server.server_port}/"
    try:
        with sync_playwright() as pw:
            b=pw.chromium.launch()
            for width in (1440,390):
                for theme in ("light","dark"):
                    p=b.new_page(viewport={"width":width,"height":900},color_scheme=theme)
                    p.route("**/*",lambda r:r.continue_() if r.request.url.startswith(base) else r.abort())
                    errors=[];p.on("pageerror",lambda e:errors.append(str(e)))
                    p.goto(base+"briefings-v2.html#daily")
                    expect(p.locator("#br-reader [role=status]")).to_contain_text("No approved edition available")
                    expect(p.locator("#br-reader button")).to_be_disabled()
                    for k in ("daily","weekly","archive"):assert p.locator(f'.sw2-nav a[href="briefings-v2.html#{k}"]').count()==1
                    if width==390:
                        p.locator(".sw2-menu").click()
                        expect(p.locator("#sw2-drawer")).to_be_visible()
                        expect(p.locator('#sw2-drawer a[href="briefings-v2.html#weekly"]')).to_be_visible()
                        p.locator(".sw2-menu").click()
                    p.locator("[data-view=weekly]").click()
                    expect(p.locator("#br-reader h2")).to_have_text("Weekly Brief")
                    expect(p.locator("#br-reader button")).to_be_disabled()
                    p.locator("[data-view=archive]").click()
                    expect(p.locator("#br-reader h2")).to_have_text("Briefing Archive")
                    expect(p.locator("#br-reader [role=status]")).to_contain_text("No approved editions")
                    assert p.evaluate("document.documentElement.scrollWidth <= innerWidth+1")
                    shot=OUT/f"archive-{width}-{theme}.png";p.screenshot(path=str(shot),animations="disabled")
                    assert not errors,errors
                    cases.append({"width":width,"theme":theme,"file":shot.name,"sha256":hashlib.sha256(shot.read_bytes()).hexdigest()})
                    p.close()
            p=b.new_page();p.route("**/*",lambda r:r.continue_() if r.request.url.startswith(base) else r.abort())
            p.goto(base+"intelligence-v2.html")
            expect(p.locator('.ig-jump a[href="briefings-v2.html#daily"]')).to_be_visible()
            p.locator('.ig-jump a[href="briefings-v2.html#daily"]').click()
            expect(p.locator("#br-reader h2")).to_have_text("Daily Brief")
            for path in ("docs/research/a03-12-briefing-preview/README.md","scripts/nordl_briefing_preview_a0312.py","pdf-preview/daily.pdf","daily.pdf","data/briefing-index-v1.json"):
                assert p.request.get(base+path).status==404
            p.close();b.close()
    finally:server.shutdown();server.server_close()
(OUT/"receipt.json").write_text(json.dumps({"cases":cases,"privateDenials":5,"scope":"isolated candidate static UI, no real approved manifest"},indent=2)+"\n")
