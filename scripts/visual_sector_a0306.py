"""A03-06 targeted visual evidence from the actual isolated publication artifact."""
import functools, hashlib, http.server, json, subprocess, tempfile, threading
from pathlib import Path
from playwright.sync_api import sync_playwright
ROOT=Path(__file__).resolve().parents[1]
OUT=ROOT/"visual-audit"/"a0306-public-sector"
OUT.mkdir(parents=True,exist_ok=True)
def rgb(s):
    import re
    return [int(x) for x in re.findall(r"\d+",s)[:3]]
def lum(c):
    a=[v/255 for v in c]
    a=[v/12.92 if v<=.04045 else ((v+.055)/1.055)**2.4 for v in a]
    return sum(x*y for x,y in zip(a,[.2126,.7152,.0722]))
def ratio(a,b):
    x,y=sorted([lum(rgb(a)),lum(rgb(b))])
    return (y+.05)/(x+.05)
receipt={"checkout":subprocess.check_output(["git","rev-parse","HEAD"],cwd=ROOT,text=True).strip(),"cases":[]}
with tempfile.TemporaryDirectory(prefix="a0306-") as d:
    artifact=Path(d)/"public"
    subprocess.run(["python","scripts/build_public_pages_v122.py","--out",str(artifact)],cwd=ROOT,check=True)
    assert not (artifact/"docs").exists()
    server=http.server.ThreadingHTTPServer(("127.0.0.1",0),functools.partial(http.server.SimpleHTTPRequestHandler,directory=str(artifact)))
    threading.Thread(target=server.serve_forever,daemon=True).start()
    base=f"http://127.0.0.1:{server.server_port}/"
    try:
        with sync_playwright() as p:
            browser=p.chromium.launch()
            for route,count in (("medicine-v2",12),("road-rail-v2",9),("aviation-v2",20)):
                for width in (1440,390):
                    for theme in ("light","dark"):
                        page=browser.new_page(viewport={"width":width,"height":1000 if width==1440 else 844},color_scheme=theme,reduced_motion="reduce",device_scale_factor=1)
                        page.route("**/*",lambda r:r.continue_() if r.request.url.startswith(base) else r.abort())
                        errors=[]
                        page.on("pageerror",lambda e:errors.append(str(e)))
                        response=page.goto(base+route+".html")
                        assert response and response.status==200
                        page.locator("#sx-content").wait_for(state="visible")
                        assert page.locator("#sx-rows tr").count()==count
                        assert page.locator(".sw2-nav a").count()==32
                        assert page.evaluate("document.documentElement.scrollWidth <= innerWidth+1")
                        button=page.locator(".sw2-global-search button")
                        button.wait_for(state="visible")
                        styles=button.evaluate("(e)=>({color:getComputedStyle(e).color,background:getComputedStyle(e).backgroundColor})")
                        c=ratio(styles["color"],styles["background"])
                        assert c>=4.5,(route,width,theme,styles,c)
                        page.evaluate("window.scrollTo(0,0)")
                        prefix=f"{route}-{width}-{theme}"
                        shots=[]
                        for label,selector in (("firstfold",None),("expansion","#sector-expansion"),("projects","#sx-projects")):
                            if selector:page.locator(selector).evaluate("(e)=>e.scrollIntoView({block:'start'})")
                            page.wait_for_timeout(150)
                            f=OUT/(prefix+"-"+label+".png")
                            page.screenshot(path=str(f),animations="disabled")
                            shots.append({"file":f.name,"sha256":hashlib.sha256(f.read_bytes()).hexdigest()})
                        assert not errors,errors
                        receipt["cases"].append({"route":route,"width":width,"theme":theme,"rows":count,"button":styles,"contrast":round(c,3),"screenshots":shots})
                        page.close()
            browser.close()
    finally:
        server.shutdown();server.server_close()
(OUT/"receipt.json").write_text(json.dumps(receipt,indent=2)+"\n")
assert len(receipt["cases"])==12
print("A03-06 targeted public screenshots: 12 cases, 36 PNGs, search contrast >=4.5",flush=True)
