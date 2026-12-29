"""Bounded current-only London trade eligibility review. No raw or price output."""
import argparse,csv,io,json,re,os
from collections import Counter,defaultdict
from datetime import datetime,timezone,timedelta
from decimal import Decimal
from zoneinfo import ZoneInfo
from urllib.parse import urlencode,unquote
from price_freshness import YEAR_END_CUTOFF,venue_completed_date
from lseg_source_review_n75 import ROOT,API,read,safe_signed,valid_isin,positive_price
LONDON=ZoneInfo("Europe/London")
def timestamp(v):
    if not re.fullmatch(r"\d{4}-\d\d-\d\d[T ]\d\d:\d\d:\d\d(?:\.\d{1,9})?(?:Z|\+00:00)",v):raise ValueError("UTC timestamp")
    return datetime.fromisoformat(v.replace("Z","+00:00"))
def expected_day(now):
    # This workflow also runs before the market opens. Only the most recent
    # completed cash session can supply its existing 16:25–16:45 sample.
    if now.tzinfo is None:raise ValueError("clock")
    return datetime.fromisoformat(venue_completed_date("LSE",now)).date()

def short_session(day):
    return YEAR_END_CUTOFF.get(("LSE",day),(16,40)) < (16,25)

def choose_window(doc,now):
    rows=doc["result"]["initialPayloadResponse"]["fileDetails"]["LSE Post-Trade Documents"]
    if not isinstance(rows,list) or len(rows)>10000:raise ValueError("inventory bounds")
    files={}
    for r in rows:
        name=r["fileName"];m=re.fullmatch(r"XLON-post-(\d{4}-\d\d-\d\d)T(\d\d)_(\d\d)\.csv",name)
        if not m:continue
        stamp=datetime.fromisoformat(m[1]+"T"+m[2]+":"+m[3]+":00+00:00")
        local=stamp.astimezone(LONDON)
        if not now-timedelta(days=4)<=stamp<=now-timedelta(minutes=16) or local.hour!=16 or not 25<=local.minute<=45:continue
        key=unquote(r["fileKey"])
        if not key or len(key)>1024 or any(ord(x)<32 for x in key):raise ValueError("file key")
        if stamp in files and files[stamp]!=(name,key):raise ValueError("duplicate minute")
        files[stamp]=(name,key)
    if not files:raise ValueError("no offered window")
    session=max(x.astimezone(LONDON).date() for x in files)
    if session!=expected_day(now) or short_session(session):raise ValueError("window session")
    selected=[(s,*files[s]) for s in sorted(files) if s.astimezone(LONDON).date()==session]
    if len(selected)>21:raise ValueError("window bounds")
    return session,selected
def review(batches,targets,session,now,selected_rows=None):
    counts=Counter();observations={};blocked=set();cancel=set()
    fields={"instrumentidentificationcode","instrumentidentificationcodetype","mifidprice","mifidquantity","venueofexecution","sourcevenue","pricecurrency","pricenotation","tradingdateandtime","publicationdateandtime","transactionidentificationcode","type","mifidflags"}
    for raw in batches:
        reader=csv.DictReader(io.StringIO(raw.decode("utf-8-sig")),delimiter=";",strict=True)
        if not reader.fieldnames:raise ValueError("header")
        norm={re.sub(r"[^a-z0-9]","",x.lower()):x for x in reader.fieldnames}
        if len(norm)!=len(reader.fieldnames) or not fields<=set(norm):raise ValueError("header schema")
        for r in reader:
            counts["rows"]+=1
            if counts["rows"]>1000000 or None in r or any(v is None for v in r.values()):raise ValueError("row bounds")
            def get(k):return r[norm[k]].strip()
            code=get("instrumentidentificationcode")
            if code not in targets or not valid_isin(code):continue
            ident=targets[code];counts["identity"]+=1
            if get("venueofexecution")!="XLON":counts["otherVenue"]+=1;continue
            tid=get("transactionidentificationcode")
            if not re.fullmatch(r"[A-Za-z0-9_.:-]{1,80}",tid):blocked.add(ident);counts["invalidId"]+=1;continue
            key=(ident,tid)
            tags={s.strip() for s in get("mifidflags").split(",") if s.strip()}
            typ=get("type")
            if tags&{"CANC","AMND"} or typ in {"CANC","AMND","C","A"}:
                cancel.add(key);blocked.add(ident);counts["corrections"]+=1;continue
            if tags-{"ALGO"} or typ not in {""}:counts["excludedFlagsOrType"]+=1;continue
            # sourceVenue is a numeric feed code, not the execution MIC.
            # Historical public XLON sample reports code 1; retain exact XLON
            # execution-MIC requirement and separately report aggregate codes.
            source=get("sourcevenue")
            counts["sourceVenue_"+(source if re.fullmatch(r"[0-9]{1,4}",source) else "other")]+=1
            if source not in {"1","XLON"}:counts["otherSourceVenue"]+=1;continue
            if get("instrumentidentificationcodetype") not in {"","ISIN","ISIN_CODE"}:counts["typeMismatch"]+=1;continue
            # UK monetary regulatory reports specify major currency units.
            # Do not silently convert GBX/GBp or nonmonetary notation.
            if get("pricecurrency")!="GBP" or get("pricenotation") not in {"","MONE"}:counts["currencyOrNotation"]+=1;continue
            try:
                trade=timestamp(get("tradingdateandtime"));pub=timestamp(get("publicationdateandtime"))
                local=trade.astimezone(LONDON)
                if local.date()!=session or not (local.hour==16 and 25<=local.minute<=40) or not trade<=pub<=now-timedelta(minutes=15):raise ValueError("time")
                if not positive_price(get("mifidprice")) or not positive_price(get("mifidquantity")):raise ValueError("number")
                val=(trade,pub,Decimal(get("mifidprice")))
            except (ValueError,ArithmeticError):counts["invalidTimeOrValue"]+=1;continue
            if key in observations and observations[key]!=val:blocked.add(ident);counts["conflict"]+=1;continue
            observations[key]=val
    by=defaultdict(list)
    for (ident,tid),val in observations.items():
        if ident not in blocked and (ident,tid) not in cancel:by[ident].append(val)
    eligible=[];ambiguous=[]
    for ident,values in by.items():
        latest=max(v[0] for v in values);last=[v for v in values if v[0]==latest]
        if len({v[2] for v in last})!=1:ambiguous.append(ident);continue
        eligible.append(ident)
        if selected_rows is not None:
            trade,pub,value=max(last,key=lambda v:v[1])
            selected_rows.append({"listingId":ident,"isin":next(k for k,v in targets.items() if v==ident),"mic":"XLON","currency":"GBP","price":format(value,"f"),"date":str(session),"tradeTime":trade.isoformat(),"publicationTime":pub.isoformat(),"kind":"observed_xlon_sampled_last_trade","officialClose":False})
    return {"session":str(session),"counts":dict(counts),"eligibleListings":sorted(eligible),"eligibleCount":len(eligible),"blockedListings":sorted(blocked),"ambiguousListings":sorted(ambiguous),"officialClose":False,"completeCorrectionLedger":False,"priceValuesExported":0,"publicPublication":False}
def run(now,publish_current=False):
    stage="targets"
    try:
        records=json.loads((ROOT/"data/listing-coverage-v1.json").read_text())["records"]
        targets={r["isin"]:r["id"] for r in records if r.get("mic")=="XLON" and not r.get("priceDate")}
        if len(targets)!=6 or not all(valid_isin(i) for i in targets):raise ValueError("target cohort")
        stage="calendar"
        day=expected_day(now)
        if short_session(day):
            # There was no normal late window. Never substitute a prior day.
            print("N75_LSEG_HOLD "+json.dumps({"session":str(day),"reason":"short_session_no_window",
                "publicPublication":False,"publicationAccepted":False}),flush=True)
            return day
        stage="inventory_download"
        raw=read(API+"files",16*1024*1024)
        stage="inventory_validation"
        session,files=choose_window(json.loads(raw),now)
        def batches():
            nonlocal stage
            for _,name,key in files:
                stage="download_url"
                url=json.loads(read(API+"download?"+urlencode({"fileName":key}),65536))["result"]["preSignedUrl"]
                checked=safe_signed(url)
                stage="file_download"
                batch=read(checked,32*1024*1024)
                stage="trade_validation"
                yield batch
        rows=[]
        result=review(batches(),targets,session,now,rows)
        stage="snapshot_validation"
        from lseg_current_n75 import snapshot,publish
        doc=snapshot(rows,targets,session,now,len(files))
        if publish_current:
            if not rows:raise ValueError("empty eligible snapshot")
            stage="storage"
            print("N75_LSEG_CURRENT "+json.dumps(publish(doc,os.environ)),flush=True)
        print("N75_LSEG_ELIGIBLE "+json.dumps(result|{"files":len(files),"window":"16:25–16:45 Europe/London","expectedMinuteSlots":21,"targets":len(targets)}),flush=True)
    except Exception as exc:
        known={"target cohort","no offered window","window session","inventory bounds","duplicate minute",
               "file key","header","header schema","row bounds","empty eligible snapshot","readback mismatch"}
        reason=str(exc) if type(exc) is ValueError and str(exc) in known else "unclassified"
        print("N75_LSEG_ELIGIBILITY_FAILED "+json.dumps({"stage":stage,"reason":reason}),flush=True)
        raise SystemExit(1) from None

def main():
    parser=argparse.ArgumentParser();parser.add_argument("--publish-current",action="store_true");args=parser.parse_args()
    now = datetime.now(timezone.utc)
    held = run(now, args.publish_current)
    # Export a receipt only to subsequent steps of this same Actions job.
    if held and args.publish_current and os.environ.get("GITHUB_ENV"):
        proof = hold_receipt(os.environ, now, held)
        with open(os.environ["GITHUB_ENV"], "a", encoding="utf-8") as dest:
            dest.write("N75_LONDON_HOLD=" + proof + "\n")


def hold_receipt(env, now, day):
    run_id, attempt = env["GITHUB_RUN_ID"], env["GITHUB_RUN_ATTEMPT"]
    if (not re.fullmatch("[0-9]+",run_id) or not re.fullmatch("[0-9]+",attempt)
            or env.get("GITHUB_REF")!="refs/heads/main"
            or env.get("GITHUB_EVENT_NAME") not in {"schedule","push","workflow_dispatch"}
            or now.utcoffset()!=timedelta(0) or expected_day(now)!=day or not short_session(day)):
        raise ValueError("invalid London hold")
    return "|".join((run_id,attempt,now.isoformat(),day.isoformat()))

if __name__=="__main__":main()
