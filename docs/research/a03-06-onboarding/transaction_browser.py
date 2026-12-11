"""Actual Chromium clicks against the exact A02 mounted loopback handler."""
import sys,json,hashlib,subprocess
from pathlib import Path
from playwright.sync_api import sync_playwright
base,session=sys.argv[1:]
out=Path("visual-audit/a0309-transaction");out.mkdir(parents=True,exist_ok=True)
cases=[]
with sync_playwright() as p:
    browser=p.chromium.launch()
    page=browser.new_page(viewport={"width":1440,"height":900},color_scheme="dark")
    page.route("**/*",lambda r:r.continue_() if r.request.url.startswith(base+"/") else r.abort())
    page.goto(base+"/private/scratch-operator.html?session="+session)
    page.locator("#tx-add").wait_for()
    page.wait_for_function("!document.getElementById('tx-add').disabled")
    def step(name,selector,expected):
        page.locator(selector).click()
        page.get_by_text(expected,exact=False).first.wait_for()
        shot=out/(name+".png");page.screenshot(path=str(shot),animations="disabled")
        cases.append({"name":name,"status":page.locator("#tx-result").inner_text(),"state":page.locator("#tx-state").inner_text(),"sha256":hashlib.sha256(shot.read_bytes()).hexdigest(),"screenshot":shot.name})
    step("01-response-loss","#tx-add","HTTP 409")
    step("02-bound-retry","#tx-retry","Signed duplicate transaction receipt reused")
    assert "522 listed" in page.locator("#tx-state").inner_text()
    step("03-duplicate","#tx-retry","Signed duplicate transaction receipt reused")
    assert "1 admission receipts" in page.locator("#tx-state").inner_text()
    step("04-unlisted-review","#tx-next","Reviewed candidate loaded")
    step("05-unlisted-admission","#tx-add","Signed admission committed")
    assert "1 unlisted" in page.locator("#tx-state").inner_text()
    step("06-cross-review","#tx-next","Reviewed candidate loaded")
    step("07-cross-admission","#tx-add","Signed admission committed")
    assert "523 listed" in page.locator("#tx-state").inner_text() and "39 tasks" in page.locator("#tx-state").inner_text()
    for k in ("cycle1","cycle2","replay2","backfill","refresh","replayHistory"):
        step("08-"+k,f"[data-step={k}]","Verified scratch step: "+k)
    assert "184 metadata revisions" in page.locator("#tx-state").inner_text()
    assert "3 synthetic history bars" in page.locator("#tx-history").inner_text() # replay original immutable backfill receipt
    assert "duplicate receipt reused" in page.locator("#tx-history").inner_text()
    assert "rights revoked" in page.locator("#tx-tasks").inner_text()
    page.set_viewport_size({"width":390,"height":844})
    assert page.evaluate("document.documentElement.scrollWidth<=innerWidth+1")
    shot=out/"mobile.png";page.screenshot(path=str(shot));cases.append({"name":"mobile","screenshot":shot.name,"sha256":hashlib.sha256(shot.read_bytes()).hexdigest()})
    browser.close()
(out/"receipt.json").write_text(json.dumps({"checkout":subprocess.check_output(["git","rev-parse","HEAD"],text=True).strip(),"cases":cases,"scope":"actual loopback A02 HTTP handler, fictional approvals, actual retained metadata replay, synthetic history importer; no provider execution"},indent=2)+"\n")
print("A03-09 authenticated scratch transaction browser: "+str(len(cases))+" evidence captures")
