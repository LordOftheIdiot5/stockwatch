"""Download advertised public CSV files using the normal browser UI.
No guessed endpoints, no raw history, no proxy, no website JSON.
Write only a current candidate snapshot to an external temporary location.
"""
import argparse,json,re,time
from pathlib import Path
from datetime import datetime,timezone,timedelta
from zoneinfo import ZoneInfo
from nasdaq_official_csv import ROOT,MAX_BYTES,load_targets,select,parse,stamp
PORTAL="https://tradereports.nasdaq.com/shares/trade-reports/post-trade"
NAME=re.compile(r"^NordicEquity-posttrade-(\d{4}-\d{2}-\d{2}T\d{4})(?:\.csv)?$")
def file_minute(name):
    m=NAME.fullmatch(name)
    if not m:raise ValueError("Unexpected report name")
    return datetime.strptime(m.group(1),"%Y-%m-%dT%H%M")
def check_batch(items,now):
    if not items or len(items)>10:raise ValueError("Expected 1–10 advertised files")
    times=[file_minute(name) for name,_ in items]
    if len(set(times))!=len(times) or any(b-a!=timedelta(minutes=1) for a,b in zip(times,times[1:])):raise ValueError("Report batch must be consecutive and unique")
    for (name,raw),minute in zip(items,times):
        local=minute.replace(tzinfo=ZoneInfo("Europe/Stockholm")).astimezone(timezone.utc)
        if not timedelta(minutes=15)<=now-local<=timedelta(hours=48):raise ValueError("File age outside current display window")
        for r in parse(raw):
            pub=stamp(r[9])
            if not local<=pub<local+timedelta(minutes=1):raise ValueError("Publication minute differs from file name")
def download(count,channel,visible):
    from playwright.sync_api import sync_playwright
    with sync_playwright() as p:
        browser=p.chromium.launch(channel=channel,headless=not visible)
        try:
            ctx=browser.new_context(accept_downloads=True)
            page=ctx.new_page()
            response=page.goto(PORTAL,wait_until="domcontentloaded",timeout=45000)
            if not response or response.status!=200:raise ValueError("Official portal did not return HTTP 200")
            if page.url!=PORTAL:raise ValueError("Unexpected portal redirect")
            page.get_by_text(NAME).first.wait_for(state="visible",timeout=25000)
            links=page.get_by_text(NAME)
            names=sorted(set(x.strip() for x in links.all_text_contents() if NAME.fullmatch(x.strip())),key=file_minute)
            if len(names)<count:raise ValueError("Not enough advertised reports")
            chosen=names[-count:];items=[]
            for name in chosen:
                if page.url!=PORTAL:raise ValueError("Unexpected navigation")
                link=page.get_by_text(name,exact=True)
                if link.count()!=1 or not link.is_visible():raise ValueError("Ambiguous advertised report")
                with page.expect_download(timeout=30000) as info:link.click(timeout=10000)
                dl=info.value
                if dl.suggested_filename!=name.removesuffix(".csv")+".csv":raise ValueError("Unexpected downloaded filename")
                if not dl.url.startswith("https://tradereports.nasdaq.com/") and not dl.url.startswith("blob:https://tradereports.nasdaq.com/"):raise ValueError("Unexpected download origin")
                path=Path(dl.path())
                with path.open("rb") as f:raw=f.read(MAX_BYTES+1)
                if len(raw)>MAX_BYTES:raise ValueError("Report exceeds limit")
                items.append((name,raw));dl.delete();time.sleep(1)
            return items
        finally:browser.close()
def make_snapshot(items,now,targets):
    check_batch(items,now)
    rows,counts=select((raw for _,raw in items),targets,now)
    if not rows:raise ValueError("No eligible observations; existing display preserved")
    return {"schemaVersion":1,"checkedAt":now.isoformat(),"fileCount":len(items),"firstFile":items[0][0],"lastFile":items[-1][0],"rows":[{k:r[k] for k in ("listingId","symbol","isin","mic","currency","price","tradeTime","publicationTime")} for r in rows]},counts
def main():
    a=argparse.ArgumentParser(description=__doc__)
    a.add_argument("--out",type=Path,required=True)
    a.add_argument("--csv",type=Path,nargs="+")
    a.add_argument("--count",type=int,default=5,choices=range(1,11))
    a.add_argument("--channel",choices=["msedge","chrome"],default="msedge")
    a.add_argument("--visible",action="store_true")
    args=a.parse_args();out=args.out.resolve()
    if ROOT==out or ROOT in out.parents:raise ValueError("Snapshot must remain outside repository")
    if args.csv:
        items=[]
        for path in args.csv:
            path=path.resolve()
            if ROOT==path or ROOT in path.parents:raise ValueError("Source file must remain outside repository")
            with path.open("rb") as f:items.append((path.name,f.read(MAX_BYTES+1)))
        items.sort(key=lambda i:file_minute(i[0]))
    else:items=download(args.count,args.channel,args.visible)
    snapshot,counts=make_snapshot(items,datetime.now(timezone.utc),load_targets())
    out.write_text(json.dumps(snapshot,ensure_ascii=True,separators=(",",":")),encoding="utf-8")
    print("NASDAQ_CSV_CURRENT "+json.dumps(counts,sort_keys=True))
    return 0
if __name__=="__main__":raise SystemExit(main())
