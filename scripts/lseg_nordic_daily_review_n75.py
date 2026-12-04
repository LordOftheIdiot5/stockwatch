"""Review offered TGHE/ECEU daily post-trade files for existing Nordic gaps.
Read-only metadata, no raw files saved or prices published.
"""
import csv,gzip,io,json,re
from collections import Counter,defaultdict
from datetime import datetime,timezone,timedelta,date
from urllib.parse import unquote,urlencode
from urllib.error import HTTPError
from lseg_source_review_n75 import ROOT,API,read,safe_signed,valid_isin,positive_price
from lseg_eligible_trade_n75 import timestamp
SECTIONS={"TGHE":"Turquoise Europe Post-Trade Documents","ECEU":"TRADEcho EU Post-Trade Documents"}
CCY={"XSTO":"SEK","XCSE":"DKK","XHEL":"EUR"}
def discover(doc,now):
    data=doc["result"]["initialPayloadResponse"]["fileDetails"]
    out={}
    for venue,section in SECTIONS.items():
        rows=data.get(section,[])
        if not isinstance(rows,list) or len(rows)>10000:raise ValueError("inventory bounds")
        found=[];gzip_names=[]
        for r in rows:
            name=r.get("fileName","")
            if not isinstance(name,str) or not re.fullmatch(r"[A-Za-z0-9_.-]{1,120}\.gz",name):continue
            gzip_names.append(name)
            # Official Turquoise Europe section currently advertises TQEX
            # daily filenames; do not infer execution MIC from the file prefix.
            prefixes=("TGHE-","TQEX-") if venue=="TGHE" else ("ECEU-",)
            if not name.upper().startswith(prefixes):continue
            m=re.search(r"(?<!\d)(\d{4}-\d{2}-\d{2}|\d{8})(?!\d)",name)
            if not m:continue
            s=m[1];day=date.fromisoformat(s if "-" in s else s[:4]+"-"+s[4:6]+"-"+s[6:])
            if not 0<=(now.date()-day).days<=4:continue
            if re.search(r"T\d{2}[_:]\d{2}",name):continue
            key=unquote(r["fileKey"])
            if not key or len(key)>1024 or any(ord(x)<32 for x in key):raise ValueError("file key")
            found.append((day,name,key))
        if found:
            latest=max(r[0] for r in found);matches=set(r for r in found if r[0]==latest)
            if len(matches)==1:out[venue]=next(iter(matches))
        print("N75_LSEG_NORDIC_INVENTORY "+json.dumps({"section":venue,"inventory":len(rows),"dailyCandidates":len(found),"gzipInventory":len(gzip_names),"gzipNames":sorted(gzip_names)[-5:],"selected":out[venue][1] if venue in out else None}),flush=True)
    return out
def targets_for(inventory,extra,missing):
    by_id={r["id"]:r for r in inventory if r.get("mic") in CCY and r["id"] in missing}
    values={}
    for x in [dict(r,listingId=r["id"],currency=CCY[r["mic"]]) for r in by_id.values() if valid_isin(r.get("isin") or "")]+list(extra):
        i=x["listingId"];mic=x.get("mic");isin=x.get("isin") or "";ccy=x.get("currency")
        if i not in by_id or by_id[i]["mic"]!=mic or CCY.get(mic)!=ccy or not valid_isin(isin):continue
        key=(isin,ccy)
        if i in values and values[i]!=key:raise ValueError("identity conflict")
        values[i]=key
    groups=defaultdict(list)
    for i,k in values.items():groups[k].append(i)
    return {k:v[0] for k,v in groups.items() if len(v)==1}
def review(raw,targets,venue,session,now):
    counts=Counter();matches=set();positive=set();valid=set();mics=Counter();flags=Counter()
    with gzip.GzipFile(fileobj=io.BytesIO(raw)) as z:
        def lines():
            size=0
            for line in z:
                size+=len(line)
                if size>512*1024*1024 or len(line)>32768:raise ValueError("decompressed bounds")
                yield line.decode("utf-8-sig")
        reader=csv.DictReader(lines(),delimiter=";",strict=True)
        if not reader.fieldnames:raise ValueError("header")
        norm={re.sub(r"[^a-z0-9]","",x.lower()):x for x in reader.fieldnames}
        if len(norm)!=len(reader.fieldnames):raise ValueError("duplicate headers")
        def field(names):
            found=[norm[k] for k in names if k in norm]
            if len(found)!=1:raise ValueError("source schema")
            return found[0]
        isin=field(("instrumentidentificationcode","isin"));ccy=field(("pricecurrency","currency"));price=field(("mifidprice","price","tradeprice"));mic=field(("venueofexecution","executionvenue"));trade=field(("tradingdateandtime",));pub=field(("publicationdateandtime",))
        print("N75_LSEG_NORDIC_FIELDS "+json.dumps({"venue":venue,"fields":sorted(norm)}),flush=True)
        for r in reader:
            counts["rows"]+=1
            if counts["rows"]>4000000:raise ValueError("row count bound")
            if None in r or any(v is None for v in r.values()):raise ValueError("row width")
            ident=targets.get((r[isin].strip(),r[ccy].strip()))
            if not ident:continue
            matches.add(ident);counts["matched"]+=1
            code=r[mic].strip();mics[code if re.fullmatch(r"[A-Z0-9]{4}",code) else "other"]+=1
            flag_field=norm.get("mifidflags") or norm.get("flags")
            if flag_field:
                for tag in r[flag_field].split(","):
                    tag=tag.strip();flags[tag if re.fullmatch(r"[A-Z0-9]{1,8}",tag) else "blank" if not tag else "other"]+=1
            if not positive_price(r[price]):continue
            positive.add(ident)
            try:
                t,p=timestamp(r[trade].strip()),timestamp(r[pub].strip())
                if t.date()==session and t<=p<=now-timedelta(minutes=15):valid.add(ident)
            except ValueError:pass
    return {"venue":venue,"session":str(session),"counts":dict(counts),"exactMatches":sorted(matches),"positiveMatches":sorted(positive),"timestampMatches":sorted(valid),"executionMics":dict(mics),"flags":dict(flags),"publicPublication":False}
def main():
    from live_coverage_readback_n51 import load
    from aquis_daily_recovery import private_records
    now=datetime.now(timezone.utc)
    _,missing=load()
    inv=json.loads((ROOT/"data/listing-coverage-v1.json").read_text())["records"]
    fixed=json.loads((ROOT/"scripts/nasdaq_official_csv_targets.json").read_text())["records"]
    target=targets_for(inv,fixed+private_records(now),missing)
    if not target:raise ValueError("no mapped Nordic gap targets")
    offered=discover(json.loads(read(API+"files",16*1024*1024)),now)
    reports=[]
    for venue,(session,name,key) in offered.items():
        u=json.loads(read(API+"download?"+urlencode({"fileName":key}),65536))["result"]["preSignedUrl"]
        reports.append(review(read(safe_signed(u),64*1024*1024),target,venue,session,now))
    print("N75_LSEG_NORDIC "+json.dumps({"targets":len(target),"files":len(reports),"reports":reports,"matchedUnique":len(set(x for r in reports for x in r["timestampMatches"])),"published":False}),flush=True)
if __name__=="__main__":
    try:main()
    except HTTPError as e:print("N75_LSEG_NORDIC_HTTP "+str(e.code),flush=True);raise SystemExit(1)
    except Exception as e:
        known={"inventory bounds","file key","identity conflict","decompressed bounds","header","duplicate headers","source schema","row count bound","row width","no mapped Nordic gap targets","source size","unexpected source response"}
        print("N75_LSEG_NORDIC_FAILURE "+json.dumps({"type":type(e).__name__,"reason":str(e) if type(e) is ValueError and str(e) in known else "unclassified"}),flush=True);raise SystemExit(1)
