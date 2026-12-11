"""Actual Chromium clicks against the exact A02 mounted loopback handler."""
import sys,os,json,hashlib,subprocess
from pathlib import Path
from playwright.sync_api import sync_playwright, expect
base=sys.argv[1]
session=os.environ["A03_SCRATCH_SESSION"]
auth={'Authorization':'Bearer '+session}
checks=[]
out=Path("visual-audit/a0309-transaction");out.mkdir(parents=True,exist_ok=True)
cases=[]
with sync_playwright() as p:
    browser=p.chromium.launch()
    page=browser.new_page(viewport={"width":1440,"height":900},color_scheme="dark",extra_http_headers=auth)
    page.route("**/*",lambda r:r.continue_() if r.request.url.startswith(base+"/") else r.abort())
    # Credentials are injected into the isolated test context, never URL, HTML or browser storage.
    unauth=p.request.new_context()
    for path in ("/control/","/private/scratch-bootstrap","/private/scratch-state"):
        assert unauth.get(base+path).status==403
        checks.append("unauthenticated "+path+" denied")
    assert unauth.get(base+"/private/company-admission").status==404
    checks.append("wrong method denied")
    assert unauth.get(base+"/docs/research/a03-06-onboarding/transaction.html").status==404
    checks.append("research source not served")
    unauth.dispose()
    page.goto(base+"/control/")
    bootstrap=page.request.get(base+"/private/scratch-bootstrap").json()
    request={k:bootstrap["approval"][k] for k in ("approvalId","generation","witnessDigest")}
    headers={**auth,"Origin":base,"X-CSRF-Token":bootstrap["csrf"]}
    for label,override in (("wrong session",{"Authorization":"Bearer invalid"}),("wrong CSRF",{"X-CSRF-Token":"invalid"}),("wrong origin",{"Origin":"https://other.invalid"})):
        assert page.request.post(base+"/private/company-admission",headers={**headers,**override},data=request).status==403
        checks.append(label+" denied")
    assert page.request.post(base+"/private/company-admission",headers=headers,data={**request,"operatorKey":"forged"}).status==400
    checks.append("client trust injection denied")
    assert page.request.post(base+"/private/company-admission",headers=headers,data={**request,"extra":"x"*9000}).status==413
    checks.append("oversize body denied")
    assert page.request.get(base+"/private/scratch-state").json()["body"]["witness"]["generation"]==0
    checks.append("denied requests leave journal unchanged")
    page.locator("#tx-add").wait_for()
    expect(page.locator("#tx-add")).to_be_enabled()
    def step(name,selector,expected):
        page.locator(selector).click()
        expect(page.locator("#tx-result")).to_contain_text(expected)
        expect(page.locator("#tx-next")).to_be_enabled()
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
        if k=="backfill":assert "3 synthetic history bars" in page.locator("#tx-history").inner_text()
        if k=="refresh":assert "4 synthetic history bars" in page.locator("#tx-history").inner_text()
    assert "184 metadata revisions" in page.locator("#tx-state").inner_text()
    assert "3 synthetic history bars" in page.locator("#tx-history").inner_text() # replay original immutable backfill receipt
    assert "duplicate receipt reused" in page.locator("#tx-history").inner_text()
    assert "rights revoked" in page.locator("#tx-tasks").inner_text()
    final=page.request.get(base+"/private/scratch-state").json()["body"]
    assert final["witness"]["generation"]==9 and final["operatorReceiptCount"]==3
    assert final["projection"]["body"]["revisionCount"]==184
    assert final["projection"]["body"]["executionAuthorized"] is False
    assert final["projection"]["body"]["publicationAuthorized"] is False
    assert final["projection"]["body"]["admissionAuthorized"] is False
    assert len([x for x in final["projection"]["body"]["tasks"] if x["capability"]=="news" and x["status"]=="rights_revoked"])>=1
    checks.append("final signed state scope and revocation")
    assert page.evaluate("location.search === '' && sessionStorage.length === 0 && localStorage.length === 0")
    checks.append("no test credential in URL or storage")
    page.set_viewport_size({"width":390,"height":844})
    assert page.evaluate("document.documentElement.scrollWidth<=innerWidth+1")
    shot=out/"mobile.png";page.screenshot(path=str(shot));cases.append({"name":"mobile","screenshot":shot.name,"sha256":hashlib.sha256(shot.read_bytes()).hexdigest()})
    browser.close()
(out/"receipt.json").write_text(json.dumps({"checkout":subprocess.check_output(["git","rev-parse","HEAD"],text=True).strip(),"cases":cases,"negativeChecks":checks,"sourceCommit":"0eb4a984ab0f04f35e638fae7fc1463755f286f1","scope":"actual loopback A02 HTTP handler, fictional approvals, actual retained metadata replay, synthetic history importer; no provider execution"},indent=2)+"\n")
print("A03-09 authenticated scratch transaction browser: "+str(len(cases))+" evidence captures")
