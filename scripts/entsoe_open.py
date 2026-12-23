"""Single bounded ENTSO-E open-data collector, free re-use list items only.
Forecast load (6.1.b), physical flows (12.1.g), imbalance prices (17.1.g) and
transmission unavailability (10.1) for selected Nordic areas. Never day-ahead
prices (12.1.d), actual load (6.1.a), generation (16.1) or generation outages
(15.1): those are not on the free re-use list.
No secret URLs, raw responses, or unlicensed datasets in public output.
"""
from datetime import datetime, timedelta, timezone
from decimal import Decimal, InvalidOperation
import io
import json
import os
import re
import sys
import threading
import time
import zipfile
from pathlib import Path
import urllib.request
import urllib.parse
import urllib.error
import xml.etree.ElementTree as ET

ROOT = Path(__file__).resolve().parents[1]
PATH = "data/entsoe-open.json"
API = "https://web-api.tp.entsoe.eu/api"
SOURCE = "ENTSO-E Transparency Platform"
TERMS = "https://transparencyplatform.zendesk.com/hc/en-us/articles/40921911218961-Legal-Terms-and-Conditions"
LICENSE = "https://creativecommons.org/licenses/by/4.0/"
ZONES = {"NO1":"10YNO-1--------2","NO2":"10YNO-2--------T",
         "NO3":"10YNO-3--------J","NO4":"10YNO-4--------9","NO5":"10Y1001A1001A48H",
         "SE1":"10Y1001A1001A44P","SE2":"10Y1001A1001A45N","SE3":"10Y1001A1001A46L",
         "SE4":"10Y1001A1001A47J","DK1":"10YDK-1--------W","DK2":"10YDK-2--------M",
         "FI":"10YFI-1--------U","DE-LU":"10Y1001A1001A82H",
         "FR":"10YFR-RTE------C","NL":"10YNL----------L"}
BORDERS = (("NO1","SE3"),("NO4","SE1"),("NO2","DK1"))
# 10.1 borders: Nordic zones and their links to zones already in ZONES.
OUTAGE_BORDERS = BORDERS+(("SE3","FI"),("SE4","DK2"),("DK1","SE3"),("NO2","NL"),("DK1","DE-LU"),("SE4","DE-LU"))
RES = {"PT15M":15,"PT30M":30,"PT60M":60,"PT1H":60}
MAX_XML = 2_000_000
# Imbalance price areas: the Nordic bidding zones already listed in ZONES.
NORDIC = ("NO1","NO2","NO3","NO4","NO5","SE1","SE2","SE3","SE4","DK1","DK2","FI")
OUTAGE_DAYS = 7          # transmission unavailability looks ahead one week
MAX_ZIP_FILES = 300
MAX_UNZIPPED = 8_000_000
MAX_EVENTS = 100
# Outage capacity periods can last months and use minute resolution (seen live on NO1-SE3).
OUTAGE_RES = {**RES,"PT1M":1}
OUTAGE_LONGEST = timedelta(days=5*366)
REQUEST_SECONDS = 45     # hard wall-clock limit per request
RUN_SECONDS = 600        # whole collector budget; outages are planned last, so only they are skipped
CATCH_UP_HOUR = 7        # UTC; the weekday run (04:40) has normally published by then
IMBALANCE_CATEGORY = {"A04":"excess_balance","A05":"insufficient_balance"}
OUTAGE_TYPE = {"A53":"planned","A54":"forced"}
INACTIVE_DOC = {"A09","A13"}  # cancelled, withdrawn

class NoData(Exception):
    """ENTSO-E acknowledged the query but holds no matching data."""

class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self,*args,**kwargs):
        return None

def stamp(t):
    return t.astimezone(timezone.utc).isoformat().replace("+00:00","Z")

def parse_time(s):
    t=datetime.fromisoformat(s.replace("Z","+00:00"))
    if t.utcoffset()!=timedelta(0) or t.second or t.microsecond:
        raise ValueError("utc_required")
    return t

def read(params, token, start, end):
    if not token or not timedelta(days=1)<=end-start<=timedelta(days=1+OUTAGE_DAYS):
        raise ValueError("invalid_request")
    query={**params,"securityToken":token,"periodStart":start.strftime("%Y%m%d%H%M"),"periodEnd":end.strftime("%Y%m%d%H%M")}
    req=urllib.request.Request(API+"?"+urllib.parse.urlencode(query),
             headers={"User-Agent":"StockwatchResearch/1.0 (+https://stocks.nordl.dev)","Accept":"application/xml"})
    result={}
    def fetch_once():
        try:
            with urllib.request.build_opener(urllib.request.ProxyHandler({}),NoRedirect()).open(req,timeout=30) as response:
                result["raw"]=response.read(MAX_XML+1)
        except BaseException as err:  # handed to the caller below
            result["error"]=err
    # The socket timeout bounds each read, not the whole response: a slowly
    # trickling answer could otherwise hold the job for minutes.
    worker=threading.Thread(target=fetch_once,daemon=True)
    worker.start()
    worker.join(REQUEST_SECONDS)
    if worker.is_alive():
        raise TimeoutError("request_deadline")
    if "error" in result:
        raise result["error"]
    raw=result["raw"]
    if len(raw)>MAX_XML:
        raise ValueError("size")
    return raw

def xml_root(raw):
    if len(raw)>MAX_XML or b"<!DOCTYPE" in raw.upper() or b"<!ENTITY" in raw.upper():
        raise ValueError("xml_guard")
    root=ET.fromstring(raw)
    for el in root.iter():
        el.tag=el.tag.rsplit("}",1)[-1]
    return root

def documents(raw):
    """Plain XML, or the ZIP of XML files ENTSO-E returns for 17.1.g and 10.1."""
    if raw[:4]!=b"PK\x03\x04":
        return [raw]
    out,total=[],0
    with zipfile.ZipFile(io.BytesIO(raw)) as archive:
        members=archive.infolist()
        if not members or len(members)>MAX_ZIP_FILES:
            raise ValueError("zip_members")
        for info in members:
            name=info.filename
            if info.is_dir() or "/" in name or "\\" in name or ".." in name or info.file_size>MAX_XML:
                raise ValueError("zip_member")
            with archive.open(info) as member:
                data=member.read(MAX_XML+1)
            total+=len(data)
            if len(data)>MAX_XML or total>MAX_UNZIPPED:
                raise ValueError("zip_size")
            out.append(data)
    return out

def roots(raw, expected, doc_type):
    """Parsed documents of the expected type; NoData when only acknowledgements."""
    found=[]
    for doc in documents(raw):
        root=xml_root(doc)
        if root.tag=="Acknowledgement_MarketDocument":
            continue
        if root.tag!=expected or root.findtext("type")!=doc_type:
            raise ValueError("document_type")
        found.append(root)
    if not found:
        raise NoData()
    return found

def periods(ts, tag="Period", resolutions=RES, longest=timedelta(days=2+OUTAGE_DAYS)):
    """Validated (start, step minutes, interval count, Period) for one TimeSeries."""
    for p in ts.findall(tag):
        a=parse_time(p.findtext("timeInterval/start") or "")
        b=parse_time(p.findtext("timeInterval/end") or "")
        minutes=resolutions.get(p.findtext("resolution"))
        if not minutes or not a<b or b-a>longest:
            raise ValueError("period")
        step=timedelta(minutes=minutes)
        if (b-a)%step:
            raise ValueError("period_alignment")
        yield a,minutes,(b-a)//step,p

def parse_imbalance(raw, params, start, end):
    """17.1.g imbalance prices in EUR/MWh; reported points only, A03 not expanded."""
    eic=params["controlArea_Domain"]
    rows={}
    for root in roots(raw,"Balancing_MarketDocument","A85"):
        areas={(el.text or "").strip() for el in root.iter() if el.tag in ("area_Domain.mRID","controlArea_Domain.mRID")}
        if areas!={eic}:
            raise ValueError("wrong_area")
        series=root.findall("TimeSeries")
        if not series or len(series)>30:
            raise ValueError("series")
        for ts in series:
            if ts.findtext("currency_Unit.name")!="EUR" or ts.findtext("price_Measure_Unit.name")!="MWH":
                raise ValueError("not_eur_mwh")
            curve=ts.findtext("curveType") or "A01"
            if curve not in ("A01","A03") or ts.find("cancelledTS") is not None:
                raise ValueError("unsupported_curve")
            for a,minutes,count,p in periods(ts):
                seen=set()
                for point in p.findall("Point"):
                    i=int(point.findtext("position") or "")
                    code=point.findtext("imbalance_Price.category")
                    if i<1 or i>count or (i,code) in seen:
                        raise ValueError("position")
                    seen.add((i,code))
                    value=Decimal(point.findtext("imbalance_Price.amount") or "")
                    if not value.is_finite() or abs(value)>Decimal("100000"):
                        raise ValueError("price")
                    t=a+(i-1)*timedelta(minutes=minutes)
                    if not start<=t<end:
                        continue
                    row={"startUtc":stamp(t),"resolutionMinutes":minutes,"price":float(value),"curveType":curve}
                    if code:
                        row["category"]=IMBALANCE_CATEGORY.get(code,code)
                    key=(row["startUtc"],row.get("category"))
                    if key in rows and rows[key]["price"]!=row["price"]:
                        raise ValueError("overlap")
                    rows[key]=row
    if not rows or len(rows)>96*3:
        raise ValueError("no_or_excess_points")
    return [rows[k] for k in sorted(rows,key=lambda k:(k[0],k[1] or ""))]

def clean_text(value, limit=280):
    text=re.sub(r"[\x00-\x1f\x7f]+"," ",value or "").strip()
    return text[:limit]

def instant(date, time):
    if not re.fullmatch(r"\d{4}-\d\d-\d\d",date or "") or not re.fullmatch(r"\d\d:\d\d(:\d\d)?Z",time or ""):
        raise ValueError("outage_time")
    return parse_time(date+"T"+time)

def parse_unavailability(raw, params, start, end):
    """10.1 transmission unavailability events for one border, keyed by mRID."""
    pair={params["in_Domain"],params["out_Domain"]}
    events={}
    for root in roots(raw,"Unavailability_MarketDocument","A78"):
        mrid=clean_text(root.findtext("mRID"),80)
        revision=int(root.findtext("revisionNumber") or "0")
        if not mrid or revision<0:
            raise ValueError("outage_identity")
        status=root.findtext("docStatus/value") or "A05"
        reasons=[(r.findtext("code") or "",clean_text(r.findtext("text"))) for r in root.findall("Reason")]
        series=root.findall("TimeSeries")
        if not series or len(series)>30:
            raise ValueError("series")
        for ts in series:
            if {ts.findtext("in_Domain.mRID"),ts.findtext("out_Domain.mRID")}!=pair:
                raise ValueError("wrong_border")
            if ts.findtext("quantity_Measure_Unit.name") not in (None,"MAW"):
                raise ValueError("not_mw")
            a=instant(ts.findtext("start_DateAndOrTime.date"),ts.findtext("start_DateAndOrTime.time"))
            b=instant(ts.findtext("end_DateAndOrTime.date"),ts.findtext("end_DateAndOrTime.time"))
            if not a<b:
                raise ValueError("outage_interval")
            available=[]
            for _,_,count,p in periods(ts,"Available_Period",OUTAGE_RES,OUTAGE_LONGEST):
                for point in p.findall("Point"):
                    value=Decimal(point.findtext("quantity") or "")
                    if not value.is_finite() or value<0 or value>Decimal("100000"):
                        raise ValueError("quantity")
                    available.append(value)
            assets=[{"mRID":clean_text(x.findtext("mRID"),40),"name":clean_text(x.findtext("name"),120)}
                    for x in ts.findall("Asset_RegisteredResource")][:20]
            reasons+= [(r.findtext("code") or "",clean_text(r.findtext("text"))) for r in ts.findall("Reason")]
            event={"mRID":mrid,"revision":revision,"active":status not in INACTIVE_DOC,
                   "type":OUTAGE_TYPE.get(ts.findtext("businessType"),ts.findtext("businessType") or "unknown"),
                   "startUtc":stamp(a),"endUtc":stamp(b),"assets":assets}
            if available:
                event["minAvailableMw"]=float(min(available))
            codes=[c for c,_ in reasons if c]
            texts=[t for _,t in reasons if t]
            if codes:
                event["reasonCode"]=codes[0]
            if texts:
                event["reasonText"]=texts[0]
            prior=events.get(mrid)
            if prior is None or revision>prior["revision"]:
                events[mrid]=event
            elif revision==prior["revision"]:
                # Several series in one revision: widen the interval, keep the lowest capacity.
                prior["startUtc"]=min(prior["startUtc"],event["startUtc"])
                prior["endUtc"]=max(prior["endUtc"],event["endUtc"])
                if "minAvailableMw" in event:
                    prior["minAvailableMw"]=min(prior.get("minAvailableMw",event["minAvailableMw"]),event["minAvailableMw"])
                prior["assets"]=(prior["assets"]+[x for x in assets if x not in prior["assets"]])[:20]
    return events

def merge_events(parts, start, end):
    """Latest revision per mRID across both directions; active and in the window only."""
    latest={}
    for part in parts:
        for mrid,event in part.items():
            if mrid not in latest or event["revision"]>latest[mrid]["revision"]:
                latest[mrid]=event
    window=[e for e in latest.values() if e["active"] and e["startUtc"]<stamp(end) and e["endUtc"]>stamp(start)]
    window.sort(key=lambda e:(e["startUtc"],e["mRID"]))
    return [{k:v for k,v in e.items() if k!="active"} for e in window[:MAX_EVENTS]]

def parse(raw, params, start, end):
    root=xml_root(raw)
    forecast=params["documentType"]=="A65"
    expected_root="GL_MarketDocument" if forecast else "Publication_MarketDocument"
    if root.tag!=expected_root or root.findtext("type")!=params["documentType"]:
        raise ValueError("document_type")
    if forecast and root.findtext("process.processType")!="A01":
        raise ValueError("not_day_ahead")
    rows={}
    series=root.findall("TimeSeries")
    if not series or len(series)>30:
        raise ValueError("series")
    for ts in series:
        if forecast:
            if ts.findtext("outBiddingZone_Domain.mRID")!=params["outBiddingZone_Domain"]:
                raise ValueError("wrong_area")
        else:
            if any(ts.findtext(k+".mRID")!=params[k.replace(".","_")] for k in ("in_Domain","out_Domain")):
                raise ValueError("wrong_direction")
        if ts.findtext("quantity_Measure_Unit.name")!="MAW":
            raise ValueError("not_mw")
        curve=ts.findtext("curveType")
        if curve not in ("A01","A03") or ts.find("cancelledTS") is not None:
            raise ValueError("unsupported_curve")
        for p in ts.findall("Period"):
            a=parse_time(p.findtext("timeInterval/start") or "")
            b=parse_time(p.findtext("timeInterval/end") or "")
            minutes=RES.get(p.findtext("resolution"))
            if not minutes or not a<b or b-a>timedelta(days=2):
                raise ValueError("period")
            step=timedelta(minutes=minutes)
            if (b-a)%step:
                raise ValueError("period_alignment")
            count=(b-a)//step
            values={}
            for point in p.findall("Point"):
                i=int(point.findtext("position") or "")
                if i<1 or i>count or i in values:
                    raise ValueError("position")
                value=Decimal(point.findtext("quantity") or "")
                if not value.is_finite() or abs(value)>Decimal("1000000") or forecast and value<0:
                    raise ValueError("quantity")
                values[i]=value
            # Preserve only explicit reported blocks: A03 missing points are
            # not automatically expanded until missing-block semantics validated.
            # For A01 each reported point is one interval, gaps remain gaps.
            for i,v in values.items():
                t=a+(i-1)*step
                if not start<=t<end:
                    continue
                key=stamp(t)
                if key in rows:
                    raise ValueError("overlap")
                rows[key]={"startUtc":key,"resolutionMinutes":minutes,
                           "mw":float(v),"curveType":curve}
    if not rows or len(rows)>96:
        raise ValueError("no_or_excess_points")
    return [rows[k] for k in sorted(rows)]

def plan():
    """(metadata, requests, parser, look-ahead days) for each published series."""
    for zone,eic in ZONES.items():
        yield {"id":"load-forecast:"+zone,"kind":"day_ahead_load_forecast","zone":zone,
               "article":"6.1.b"}, [{"documentType":"A65","processType":"A01","outBiddingZone_Domain":eic}],parse,0
    for a,b in BORDERS:
        for source,dest in ((a,b),(b,a)):
            yield {"id":"flow:"+source+":"+dest,"kind":"physical_flow","from":source,"to":dest,
                   "article":"12.1.g"},[{"documentType":"A11","out_Domain":ZONES[source],"in_Domain":ZONES[dest]}],parse,0
    for zone in NORDIC:
        yield {"id":"imbalance-price:"+zone,"kind":"imbalance_price","zone":zone,"article":"17.1.g"},\
              [{"documentType":"A85","controlArea_Domain":ZONES[zone]}],parse_imbalance,0
    for a,b in OUTAGE_BORDERS:
        # Both directions, merged into one border list by event mRID.
        yield {"id":"transmission-unavailability:"+a+":"+b,"kind":"transmission_unavailability","from":a,"to":b,
               "article":"10.1"},[{"documentType":"A78","out_Domain":ZONES[x],"in_Domain":ZONES[y]} for x,y in ((a,b),(b,a))],\
              parse_unavailability,OUTAGE_DAYS

UNITS={"imbalance_price":"EUR/MWh"}

def clock():
    return time.monotonic()

def fetch(meta, requests, parser, token, start, stop, reader):
    parts=[]
    for params in requests:
        try:
            parts.append(parser(reader(params,token,start,stop),params,start,stop))
        except NoData:
            continue
    if parser is parse_unavailability:
        # An acknowledged empty answer is a real "no outages" result.
        return {"events":merge_events(parts,start,stop),"status":"ok"}
    if not parts:
        return {"status":"no_data"}
    return {"points":parts[0],"status":"ok"}

def collect(token, now=None, reader=read):
    now=now or datetime.now(timezone.utc)
    end=now.replace(hour=0,minute=0,second=0,microsecond=0)
    start=end-timedelta(days=1)
    rows=[]
    blocked=False
    deadline=clock()+RUN_SECONDS
    for meta,requests,parser,ahead in plan():
        stop=end+timedelta(days=ahead)
        row={**meta,"startUtc":stamp(start),"endUtc":stamp(stop),"unit":UNITS.get(meta["kind"],"MW")}
        if not token:
            row["status"]="awaiting_token"
        elif blocked:
            row["status"]="skipped_provider_limit"
        elif clock()>deadline:
            row["status"]="skipped_time_budget"
        else:
            try:
                row.update(fetch(meta,requests,parser,token,start,stop,reader))
            except urllib.error.HTTPError as e:
                row.update(status="unavailable",httpStatus=int(e.code))
                if e.code in (401,403,429):
                    blocked=True
            except (ValueError,InvalidOperation,ET.ParseError,OSError):
                row["status"]="unavailable"
            except Exception:
                row["status"]="unavailable"
        rows.append(row)
    return {"schemaVersion":1,"generated":stamp(now),"source":SOURCE,
            "sourceUrl":"https://transparency.entsoe.eu/","license":"CC BY 4.0",
            "licenseUrl":LICENSE,"termsUrl":TERMS,"reuseListDate":"2023-10-18",
            "changes":"Selected Nordic/European areas, normalized UTC, MW and EUR/MWh, explicit reported points only; A03 not expanded. Imbalance prices are settlement prices, not day-ahead prices. Transmission unavailability: latest active revision per event, one week ahead. Not actual load, generation or complete interval coverage.",
            "series":rows}

def reported(doc, day=None):
    """True when a load forecast or flow was reported (for that UTC delivery day)."""
    return any(s.get("status")=="ok" and s.get("points") and s.get("article") in ("6.1.b","12.1.g")
               and (day is None or s.get("startUtc","")[:10]==day) for s in doc["series"])

def missing(root, now):
    """Yesterday is still not collected after CATCH_UP_HOUR: a weekend, or a failed weekday run."""
    if now.hour<CATCH_UP_HOUR:
        return False
    path=root/PATH
    yesterday=(now-timedelta(days=1)).strftime("%Y-%m-%d")
    return not path.exists() or not reported(json.loads(path.read_text(encoding="utf-8")),yesterday)

def catch_up(root=ROOT, now=None):
    """For the hourly job: collect only a missing day, and never replace the file with an empty one."""
    now=now or datetime.now(timezone.utc)
    if not missing(root,now):
        print("ENTSO-E open: previous day already collected, or before",CATCH_UP_HOUR,"UTC; no request made")
        return None
    return build(root,now,keep_if_empty=True)

def build(root=ROOT, now=None, keep_if_empty=False):
    doc=collect(os.getenv("STOCKWATCH_ENTSOE_TOKEN","").strip(),now)
    if keep_if_empty and not reported(doc):
        print("ENTSO-E open: nothing reported; previous file kept")
        return None
    path=root/PATH
    path.parent.mkdir(exist_ok=True,parents=True)
    path.write_text(json.dumps(doc,indent=2,allow_nan=False)+"\n",encoding="utf-8")
    catalog=root/"data/dataset-catalog.json"
    d=json.loads(catalog.read_text(encoding="utf-8"))
    count=sum(len(s.get("points",[]))+len(s.get("events",[])) for s in doc["series"])
    d["datasets"]=[x for x in d["datasets"] if x.get("path")!=PATH]+[
        {"name":"ENTSO-E open energy reference series","path":PATH,"records":count,
         "license":"CC BY 4.0; selected load forecasts, physical flows, imbalance prices and transmission unavailability; ENTSO-E Transparency Platform"}]
    catalog.write_text(json.dumps(d,indent=2,ensure_ascii=False)+"\n",encoding="utf-8")
    print("ENTSO-E open: successful series",sum(s["status"]=="ok" for s in doc["series"]),
          "of",len(doc["series"]),"explicit points and events",count)
    return doc

if __name__=="__main__":
    catch_up() if "--if-missing" in sys.argv[1:] else build()
