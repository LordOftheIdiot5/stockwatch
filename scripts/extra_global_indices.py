"""Official additional daily Taiwan benchmarks, independent retained snapshots."""
import argparse,json,math,re
from datetime import datetime,timezone,date,timedelta
from pathlib import Path
from urllib.request import Request,urlopen
from global_indices import ROOT,LICENSE
SOURCES={
 "tpex":{"key":"tpex:TPEx","name":"TPEx","market":"Taipei Exchange","provider":"Taipei Exchange / Financial Supervisory Commission","endpoint":"https://www.tpex.org.tw/openapi/v1/tpex_index","sourceUrl":"https://data.gov.tw/dataset/11391","dateFormat":"gregorian","closeField":"Close","changeField":"Change"},
 "formosa":{"key":"twse:FORMOSA","name":"Formosa Index","market":"Taiwan combined markets","provider":"Taiwan Stock Exchange / Financial Supervisory Commission","endpoint":"https://openapi.twse.com.tw/v1/indicesReport/FRMSA","sourceUrl":"https://data.gov.tw/dataset/11669","dateFormat":"roc","closeField":"FormosaIndex","changeField":None}
}
def number(s):
    n=float(str(s).replace(",",""))
    if not math.isfinite(n):raise ValueError("nonfinite observation")
    return n
def parse(spec,raw,today,previous=None):
    if not isinstance(raw,list) or not 1<=len(raw)<=400:raise ValueError("invalid payload")
    history={x["date"]:x for x in previous or []};fresh={}
    for row in raw:
        rawdate=str(row["Date"])
        if spec["dateFormat"]=="roc":
            if not re.fullmatch("[0-9]{7}",rawdate):raise ValueError("invalid ROC date")
            rawdate=str(int(rawdate[:3])+1911)+rawdate[3:]
        if not re.fullmatch("[0-9]{8}",rawdate):raise ValueError("invalid date")
        d=datetime.strptime(rawdate,"%Y%m%d").date().isoformat()
        if d>today.isoformat():raise ValueError("future observation")
        value=number(row[spec["closeField"]])
        change=number(row[spec["changeField"]]) if spec["changeField"] else None
        if value<=0 or (change is not None and value-change<=0):raise ValueError("invalid close")
        item=(value,change)
        if d in fresh and fresh[d]!=item:raise ValueError("conflicting close")
        fresh[d]=item
    if history and max(fresh)<max(history):raise ValueError("source regressed")
    values={k:(v["close"],v.get("changePoints")) for k,v in history.items()}
    values.update(fresh)
    out=[];prior=None
    for d,(value,change) in sorted(values.items()):
        # Formosa reports levels only. Do not infer a cross-gap day change.
        if spec["changeField"] is None:
            if prior and (date.fromisoformat(d)-date.fromisoformat(prior[0])).days<=4:
                change=round(value-prior[1],6)
            else:change=None
        pct=round(100*change/(value-change),6) if change is not None and value-change>0 else None
        out.append({"date":d,"close":value,"changePoints":change,"changePct":pct})
        prior=(d,value)
    return out
def fetch(spec):
    url=spec["endpoint"]
    with urlopen(Request(url,headers={"User-Agent":"Nordl Stockwatch (+https://stocks.nordl.dev/)","Accept":"application/json"}),timeout=30) as r:
        if r.geturl()!=url:raise ValueError("unexpected redirect")
        raw=r.read(1000001)
    if len(raw)>1000000:raise ValueError("response too large")
    return json.loads(raw)
def save(path,data):
    path.parent.mkdir(parents=True,exist_ok=True)
    tmp=path.with_suffix(".tmp");tmp.write_text(json.dumps(data,ensure_ascii=False,indent=2)+chr(10),encoding="utf-8");tmp.replace(path)
# TPEx 2027 calendar p.1: Jan 1 holiday, Jan 4 first trading day.
# https://dsp.tpex.org.tw/storage/eb_data/11511/115008038711-1.pdf
# https://www.tpex.org.tw/en-us/mainboard/trading/rules/system.html
# Taiwan is UTC+08 year round. Bound this exception to the reviewed opening,
# even for a probe before our usual 06:00 UTC collection.
TAIPEI = timezone(timedelta(hours=8))
LAST_SESSION = date(2026, 12, 31)
MONTH_START = datetime(2027, 1, 1, tzinfo=TAIPEI)
REOPEN = datetime(2027, 1, 4, 9, tzinfo=TAIPEI)


def tpex_closed(now):
    return now.tzinfo is not None and MONTH_START <= now.astimezone(TAIPEI) < REOPEN


def closed_tpex(old, raw, now):
    spec = SOURCES["tpex"]
    identity = ("key", "name", "market", "provider", "endpoint", "sourceUrl")
    if (type(old.get("schemaVersion")) is not int or old["schemaVersion"] != 1 or any(old.get(k) != spec[k] for k in identity)
            or old.get("status") not in ("ok", "retained_after_error", "market_closed")):
        raise ValueError("invalid TPEx identity")
    success = datetime.fromisoformat(old["lastSuccessAt"])
    if (success.tzinfo is None or success > now or success >= MONTH_START or
            success.astimezone(TAIPEI) < datetime(2026, 12, 31, 13, 30, tzinfo=TAIPEI)):
        raise ValueError("invalid TPEx receipt")
    history = old["history"]
    if not isinstance(history, list) or not history or history[-1] != old.get("latest"):
        raise ValueError("missing TPEx history")
    # Reuse the source parser to verify the dates, levels, reported changes,
    # derived percentages and ordering before trusting the retained snapshot.
    observations = []
    for row in history:
        if not all(type(row[k]) in (float, int) for k in ("close", "changePoints", "changePct")):
            raise ValueError("invalid TPEx observation")
        observations.append({"Date":row["date"].replace("-", ""), "Close":row["close"],
                             "Change":row["changePoints"]})
    if history[-1]["date"] != LAST_SESSION.isoformat() or parse(spec, observations, LAST_SESSION) != history:
        raise ValueError("invalid TPEx history")
    # Only an empty array is excused. A normal response must still pass the
    # parser, match the last session and leave every retained row unchanged.
    if not isinstance(raw, list):
        raise ValueError("invalid TPEx response")
    if any(not isinstance(item, dict) or any(item.get(k, spec[k]) != spec[k] for k in identity) for item in raw):
        raise ValueError("conflicting TPEx identity")
    if raw and parse(spec, raw, LAST_SESSION, history) != history:
        raise ValueError("conflicting TPEx history")
    out = {**old, "status":"market_closed", "lastAttempt":now.isoformat()}
    out.pop("errorType", None)
    return out


def build(root=ROOT,now=None,get=fetch,probe=False):
    now=now or datetime.now(timezone.utc);today=now.date();stamp=now.isoformat();results={};failures=[]
    for slug,spec in SOURCES.items():
        path=root/"data"/("global-index-"+slug+".json")
        old=json.loads(path.read_text()) if path.exists() else {}
        closure = slug == "tpex" and tpex_closed(now)
        if not probe and old.get("history") and (now.hour<6 or (not closure and old.get("status")=="ok" and old.get("latest",{}).get("date")==today.isoformat())):
            results[slug]=old;continue
        metadata={k:v for k,v in spec.items() if k not in ("dateFormat","closeField","changeField")}
        base={"schemaVersion":1,**metadata,"license":"Taiwan Open Government Data License 1.0; attribution required","licenseUrl":LICENSE,"notice":"Dated official closing observations. Formosa changes are calculated from adjacent retained source observations when the date gap is at most four calendar days; not live quotes."}
        try:
            raw=get(spec)
            if closure:
                out=closed_tpex(old,raw,now)
            else:
                history=parse(spec,raw,today,old.get("history"))
                out={**base,"status":"ok","lastAttempt":stamp,"lastSuccessAt":stamp,"history":history,"latest":history[-1]}
        except Exception as e:
            failures.append(slug)
            out={**base,**old,"status":"retained_after_error" if old.get("history") else "unavailable","lastAttempt":stamp,"errorType":type(e).__name__}
        if not probe:save(path,out)
        results[slug]=out
        print("EXTRA_GLOBAL_INDEX "+json.dumps({"key":spec["key"],"status":out["status"],"latest":out.get("latest"),"observations":len(out.get("history",[]))}))
    if failures:raise RuntimeError("index source failures: "+",".join(failures))
    return results
if __name__=="__main__":
    p=argparse.ArgumentParser();p.add_argument("--probe",action="store_true");a=p.parse_args();build(probe=a.probe)
