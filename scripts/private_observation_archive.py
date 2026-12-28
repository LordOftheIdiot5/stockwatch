"""Private source-aware archive of dated observations (never a Pages output).

Eurostat data is archived with attribution. Scanner quotes are separately
permission-gated, because retaining a copy does not grant market-data rights.
No quote records are created from sparks or synthetic dates.
"""
from __future__ import annotations
import hashlib
import json
import math
import os
import re
import sys
from datetime import date, datetime, timezone
from pathlib import Path
from urllib.parse import urlparse

from private_r2_archive import BUCKET, configuration, immutable_put

ROOT=Path(__file__).resolve().parents[1]

def dated(d):
    try:
        return isinstance(d,str) and date.fromisoformat(d).isoformat()==d
    except (TypeError,ValueError):
        return False

def positive(v):
    return type(v) in (int,float) and math.isfinite(v) and v>0

def payload(obj):
    return json.dumps(obj,ensure_ascii=False,sort_keys=True,separators=(",",":"),allow_nan=False).encode("utf8")

def scanner_observations(snapshot):
    stamp=snapshot.get("generated")
    try:
        parsed=datetime.fromisoformat(stamp)
        if parsed.tzinfo is None:
            raise ValueError("Missing timestamp offset")
        today=parsed.astimezone(timezone.utc).date().isoformat()
    except (TypeError,ValueError):
        raise ValueError("Invalid scanner snapshot timestamp") from None
    rows=[]
    seen=set()
    for r in snapshot.get("companies",[]):
        if not isinstance(r,dict) or r.get("unavailable") or r.get("priceStatus")!="reported" or not dated(r.get("date")) or r["date"]>today or not positive(r.get("close")):
            continue
        if not all(isinstance(r.get(k),str) and r[k] for k in ("ticker","currency","exchange","name")):
            continue
        if r.get("priceObservedAt")!=stamp:
            continue
        key=(r["exchange"],r["ticker"],r["currency"],r["date"])
        if key in seen:
            raise ValueError("Duplicate listing observation")
        seen.add(key)
        row={k:r[k] for k in ("ticker","name","exchange","currency","date","close")}
        row.update({"firstObservedAt":stamp,"source":"Existing Stockwatch scanner; upstream market data; not certified EOD","officialClose":False})
        if isinstance(r.get("isin"),str) and r["isin"]:
            row["isin"]=r["isin"]
        if isinstance(r.get("mic"),str) and r["mic"]:
            row["mic"]=r["mic"]
        rows.append(row)
    return sorted(rows,key=lambda r:(r["exchange"],r["ticker"],r["currency"],r["date"]))

# Explicit source/series allowlist. Never archive arbitrary mixed-provider files.
OFFICIAL_FILES = {
    "usda-grain-indices":"shipping-open.json",
    "worldbank-port-traffic":"shipping-ports.json",
    "unctad-connectivity":"shipping-connectivity.json",
    "official-energy-macro":"economic-feeds.json",
    "official-fx-macro":"open-data.json",
    "entsoe-open":"entsoe-open.json",
}
def host_is(url,host):
    try:
        u=urlparse(url)
        return u.scheme=="https" and u.hostname==host and not u.username and not u.password
    except (TypeError,ValueError):
        return False

def eligible_series(kind,r):
    if not isinstance(r,dict):
        return False
    key=r.get("key","")
    if not isinstance(key,str):
        return False
    url=r.get("sourceUrl")
    if not isinstance(r.get("license"),str) or not r["license"] or not isinstance(r.get("unit"),str):
        return False
    if kind=="usda-grain-indices":
        return key in ("usda:gulf-japan-index","usda:pnw-japan-index") and host_is(url,"agtransport.usda.gov") and r["unit"]=="index, 2017 = 100"
    if kind=="worldbank-port-traffic":
        return key.startswith("worldbank:container-port-teu:") and host_is(url,"data.worldbank.org") and r["unit"]=="TEU" and "CC BY 4.0" in r["license"]
    if kind=="unctad-connectivity":
        return key.startswith("unctad:lsci-monthly:") and host_is(url,"unctadstat.unctad.org") and "CC BY 3.0 IGO" in r["license"]
    if kind=="official-energy-macro":
        # EIA STEO Table 2 attributes Brent/WTI/Henry Hub spot prices to Refinitiv.
        # Publicly accessible EIA tables do not establish third-party retention rights.
        # Keep the existing approved BLS series; preserve old archives unchanged.
        return key in {"fred:PCU483111483111","fred:WPU301301","fred:WPU301302","fred:WPU1017","fred:WPU0652"} and host_is(url,"fred.stlouisfed.org") and "public domain" in r["license"]
    if kind=="official-fx-macro":
        return (key in ("fx:EUR/NOK","fx:USD/NOK") and host_is(url,"data.norges-bank.no") and r["license"]=="NLOD 2.0") or (key=="fx:EUR/USD" and host_is(url,"data-api.ecb.europa.eu") and r.get("provider")=="ecb") or (key.startswith("hicp_yoy:") and host_is(url,"ec.europa.eu") and r.get("provider")=="eurostat") or (key.split(":")[0] in ("NE.EXP.GNFS.ZS","NY.GDP.MKTP.KD.ZG") and host_is(url,"api.worldbank.org") and "CC BY 4.0" in r["license"])
    return False

def official_snapshot(kind,data):
    if not isinstance(data,dict) or not isinstance(data.get("series"),list):
        raise ValueError("Invalid official data envelope")
    if kind=="entsoe-open":
        if data.get("license")!="CC BY 4.0" or not host_is(data.get("sourceUrl"),"transparency.entsoe.eu"):
            raise ValueError("Unexpected ENTSO-E license")
        rows=[r for r in data["series"] if isinstance(r,dict) and (r.get("kind"),r.get("article")) in {("day_ahead_load_forecast","6.1.b"),("physical_flow","12.1.g")} and r.get("unit")=="MW" and r.get("points")]
        # Retain the published metadata and eligible series only.
        meta={k:data[k] for k in ("schemaVersion","generated","source","sourceUrl","license","licenseUrl","termsUrl","reuseListDate","changes") if k in data}
    else:
        rows=[r for r in data["series"] if eligible_series(kind,r) and isinstance(r.get("history"),list) and r["history"]]
        meta={k:data[k] for k in ("generated","notice") if k in data}
    if not rows:
        raise ValueError("No eligible observations")
    return {**meta,"archiveDataset":kind,"series":rows}

def verified_put(client,raw,key,metadata,content_type):
    """Verify actual remote bytes, not merely an upload response or metadata."""
    status=immutable_put(client,raw,key,metadata,content_type)
    response=client.get_object(Bucket=BUCKET,Key=key)
    body=response["Body"]
    try:
        digest=hashlib.sha256()
        size=0
        while True:
            chunk=body.read(1024*1024)
            if not chunk:break
            size+=len(chunk)
            if size>len(raw):raise ValueError("Archive readback exceeds expected length")
            digest.update(chunk)
        if size!=len(raw) or digest.hexdigest()!=hashlib.sha256(raw).hexdigest():
            raise ValueError("Archive readback checksum mismatch")
    finally:
        body.close()
    return status

def archive_dataset(client,kind,obj,day):
    if not dated(day) or kind not in {"eurostat-roro","scanner-observations",*OFFICIAL_FILES}:
        raise ValueError("Invalid archive partition")
    raw=payload(obj)
    digest=hashlib.sha256(raw).hexdigest()
    key=f"observations/{kind}/{day}/{digest}.json"
    status=verified_put(client,raw,key,{"type":kind,"publicpublication":"false"},"application/json")
    return {"dataset":kind,"day":day,"storageStatus":status,"readbackVerified":True,"bytes":len(raw),"publicPublication":False}

# Only the already published, individually reviewed official index feeds.
INDEX_FILES={
    "twse:TAIEX":("global-indices-v1.json","https://openapi.twse.com.tw/v1/exchangeReport/FMTQIK","https://data.gov.tw/en/datasets/11672"),
    "tpex:TPEx":("global-index-tpex.json","https://www.tpex.org.tw/openapi/v1/tpex_index","https://data.gov.tw/dataset/11391"),
    "twse:FORMOSA":("global-index-formosa.json","https://openapi.twse.com.tw/v1/indicesReport/FRMSA","https://data.gov.tw/dataset/11669"),
}
def index_objects(root,today):
    for ident,(filename,endpoint,source) in INDEX_FILES.items():
        path=root/"data"/filename
        if not path.exists():continue
        d=json.loads(path.read_text(encoding="utf8"))
        if d.get("key")!=ident or d.get("endpoint")!=endpoint or d.get("sourceUrl")!=source or d.get("license")!="Taiwan Open Government Data License 1.0; attribution required" or d.get("licenseUrl")!="https://data.gov.tw/en/license":
            raise ValueError("unreviewed index source")
        history=d.get("history")
        if not isinstance(history,list) or not history or len(history)>20000:raise ValueError("invalid history")
        dates=set();allowed={"date","close","changePoints","changePct"}
        for row in history:
            day=row.get("date")
            if set(row)!=allowed or not dated(day) or day>today or day in dates or not positive(row.get("close")):raise ValueError("invalid index record")
            dates.add(day)
            for k in ("changePoints","changePct"):
                v=row.get(k)
                if v is not None and (type(v) not in (float,int) or not math.isfinite(v)):raise ValueError("invalid index movement")
        if d.get("latest")!=max(history,key=lambda x:x["date"]):raise ValueError("index latest mismatch")
        # Retrieval telemetry remains outside the immutable observation object.
        obj={k:d[k] for k in ("key","name","market","provider","endpoint","sourceUrl","license","licenseUrl","notice")}
        obj.update({"schemaVersion":1,"observations":sorted(history,key=lambda x:x["date"]),"throughDate":max(dates),"publicPublication":False})
        yield ident.replace(":","-").lower(),obj
def esma_object(root,today):
    p=root/"data/esma-equity-history/index.json"
    if not p.exists():return None
    idx=json.loads(p.read_text(encoding="utf8"));rel=idx.get("snapshot","")
    if not re.fullmatch(r"data/esma-equity-history/[0-9]{4}-[0-9]{2}-[0-9]{2}-[a-f0-9]{64}[.]json",rel):raise ValueError("invalid identity pointer")
    raw=(root/rel).read_bytes()
    if len(raw)>16_000_000 or hashlib.sha256(raw).hexdigest()!=idx.get("snapshotSha256"):raise ValueError("identity checksum or size")
    obj=json.loads(raw)
    if obj.get("source")!="ESMA FIRDS" or obj.get("sourceRights")!="https://registers.esma.europa.eu/publication/legalNoticePage" or obj.get("sourceDate")!=idx.get("sourceDate") or not dated(obj["sourceDate"]) or obj["sourceDate"]>today or obj.get("currentStateEstablished") is not False:raise ValueError("unreviewed identity snapshot")
    return raw,obj["sourceDate"]
def archive_reviewed_snapshots(client,root,today):
    result=[]
    for ident,obj in index_objects(root,today):
        raw=payload(obj);digest=hashlib.sha256(raw).hexdigest()
        key="official-index/v1/"+ident+"/objects/"+digest+".json"
        state=verified_put(client,raw,key,{"dataset":ident,"publicpublication":"false"},"application/json")
        result.append({"dataset":ident,"storageStatus":state,"readbackVerified":True,"bytes":len(raw),"observations":len(obj["observations"]),"throughDate":obj["throughDate"],"publicPublication":False})
    e=esma_object(root,today)
    if e:
        raw,day=e;digest=hashlib.sha256(raw).hexdigest()
        state=verified_put(client,raw,"esma-identity/v1/"+day+"/"+digest+".json",{"dataset":"esma-identity","publicpublication":"false"},"application/json")
        result.append({"dataset":"esma-identity","storageStatus":state,"readbackVerified":True,"bytes":len(raw),"sourceDate":day,"publicPublication":False})
    return result

def collect(client,env,root=ROOT,now=None):
    now=(now or datetime.now(timezone.utc)).astimezone(timezone.utc)
    day=now.date().isoformat()
    statuses=[]
    official=json.loads((root/"data/shipping-roro-traffic.json").read_text(encoding="utf8"))
    if official.get("schemaVersion")!=1 or official.get("provider")!="Eurostat" or official.get("datasetCode")!="mar_go_qmc" or not official.get("licenseUrl") or not official.get("series"):
        raise ValueError("Unrecognized official dataset")
    statuses.append(archive_dataset(client,"eurostat-roro",official,day))
    for kind,filename in OFFICIAL_FILES.items():
        try:
            data=json.loads((root/"data"/filename).read_text(encoding="utf8"))
            obj=official_snapshot(kind,data)
            result=archive_dataset(client,kind,obj,day)
            result["series"]=len(obj["series"])
            result["observations"]=sum(len(r.get("history",r.get("points",[]))) for r in obj["series"])
            statuses.append(result)
        except Exception as exc:
            statuses.append({"dataset":kind,"storageStatus":"failed","errorType":type(exc).__name__,"publicPublication":False})
    try:
        statuses.extend(archive_reviewed_snapshots(client,root,day))
    except Exception as exc:
        statuses.append({"dataset":"reviewed-index-identity","storageStatus":"failed","errorType":type(exc).__name__,"publicPublication":False})
    if env.get("STOCKWATCH_SCANNER_RETENTION_APPROVED")!="true":
        statuses.append({"dataset":"scanner-observations","storageStatus":"permission_pending","publicPublication":False})
        return statuses
    snapshot=json.loads((root/"data/signals.json").read_text(encoding="utf8"))
    rows=scanner_observations(snapshot)
    if not rows:
        statuses.append({"dataset":"scanner-observations","storageStatus":"no_valid_observations","publicPublication":False})
        return statuses
    # Partition by original market observation date, not collection date.
    for observed in sorted({r["date"] for r in rows}):
        obj={"schemaVersion":1,"collectedAt":snapshot["generated"],"observationDate":observed,"notice":"Private retention only; not licensed for public distribution or verified official closes.","records":[r for r in rows if r["date"]==observed]}
        statuses.append(archive_dataset(client,"scanner-observations",obj,observed))
    return statuses


FI_PAGE = "https://www.fi.se/sv/vara-register/fondinnehav/fondinnehav-per-kvartal/"
FI_PATH = r"/FondInnehavLista/download\?filnamn=Fondinnehav_([0-9]{4})Q([1-4])_([0-9]{4}-[0-9]{2}-[0-9]{2})(?: |%20)([0-9]{2}\.[0-9]{2})\.zip"


def discovery_fetch(url, limit=None):
    """Only constructed provider URLs. No redirects, user configuration or credentials."""
    import subprocess
    if url == FI_PAGE:
        maximum = 1500000
    elif re.fullmatch(r"https://www\.fi\.se"+FI_PATH,url):
        maximum = 16*1024**2
    elif re.fullmatch(r"https://filings\.xbrl\.org/indexes/filings-[0-9]{4}\.json",url):
        maximum = 64*1024**2
    else:
        raise ValueError("Unapproved discovery URL")
    size = maximum if limit is None else min(limit, maximum)
    raw = subprocess.check_output([
        "curl", "--disable", "--silent", "--fail", "--proto", "=https",
        "--ipv4","--connect-timeout","45","--max-time","85","--max-filesize",str(size),
        "--user-agent","Nordl Stockwatch (+https://stocks.nordl.dev/)",
        "--write-out","%{http_code}",url], timeout=90, stderr=subprocess.DEVNULL,
        env={k:os.environ[k] for k in ("PATH","SystemRoot","WINDIR") if k in os.environ})
    if raw[-3:] != b"200" or not 0 < len(raw)-3 <= size:
        raise ValueError("Unavailable discovery source")
    return raw[:-3]


def fund_release(page, today):
    from calendar import monthrange
    releases = []
    for m in re.finditer(r'href=["\']('+FI_PATH+r')["\']', page.decode("utf-8")):
        path, year, quarter, stamp, clock = m.groups()
        try:
            revised = datetime.strptime(stamp+" "+clock,"%Y-%m-%d %H.%M")
            month = 3*int(quarter)
            end = date(int(year), month, monthrange(int(year), month)[1])
        except ValueError:
            continue
        if end <= revised.date() <= today and (today-end).days <= 200:
            releases.append((end, revised, path.replace(" ", "%20")))
    if not releases:
        raise ValueError("No current fund report")
    end, _, path = max(releases)
    return "https://www.fi.se"+path, end.isoformat()


def store_discovery(client, result, day):
    """A failed refresh never replaces a previously verified snapshot."""
    raw = payload(result)
    digest = hashlib.sha256(raw).hexdigest()
    key = f"listing-identity/discovery/v1/{day}/{digest}.json"
    immutable_put(client,raw,key,{"publicpublication":"false"},"application/json")
    stream = client.get_object(Bucket=BUCKET, Key=key)["Body"]
    try:
        if stream.read(len(raw)+1) != raw:
            raise ValueError("Private discovery readback mismatch")
    finally:
        stream.close()


def discover_private(client, root, today, fetch=discovery_fetch):
    import io
    from company_history import archive, research_backlog, retained_filings
    from esef_filing_index import private_review
    from listing_identity_r2 import private_inputs
    from relationship_discovery import ownership_review, swedish_funds

    directory, listings, _ = private_inputs(root)
    data = root/"data"
    history = archive(data, directory)
    backlog = research_backlog(directory, history)
    as_of = today.isoformat()
    sources = {"funds":{"status":"unavailable"}, "filings":{"status":"unavailable"}}
    positions = []
    try:
        url, period = fund_release(fetch(FI_PAGE), today)
        raw = fetch(url)
        # Consume the entire report before using a single position.
        candidates = list(swedish_funds(io.BytesIO(raw), period))
        if not candidates:
            raise ValueError("Empty holdings")
        revised = re.fullmatch(r"https://www[.]fi[.]se"+FI_PATH, url).group(3)
        sources["funds"] = dict(status="ok", url=url, period=period, revisedOn=revised,
                                sha256=hashlib.sha256(raw).hexdigest())
        positions = candidates
    except Exception:
        pass

    def notices():
        for folder in ("news-store", "news-universe"):
            for p in sorted((data/folder).glob("????-??.json")):
                yield from json.loads(p.read_bytes())["items"]

    try:
        classes = json.loads((root/"scripts/reviewed-share-classes.json").read_bytes())
        grid = json.loads((data/"grid-listing-expansion-v1.json").read_bytes())["records"]
        if not isinstance(classes, list) or not isinstance(grid, list):
            raise ValueError("Invalid class references")
        sources["classes"] = dict(status="ok")
    except (OSError, ValueError, KeyError, TypeError):
        # Legacy snapshots can still review primary routes without guessing secondary classes.
        classes, grid = [], []
        sources["classes"] = dict(status="unavailable")
    ownership = ownership_review(directory["companies"], notices(), positions, as_of,
                                 listings=[*listings, *grid], reviewed_classes=classes,
                                 fund_period=sources["funds"].get("period"))
    retained = json.loads((data/"fundamentals-esef-v1.json").read_bytes())["companies"]
    year = today.year-1
    url = f"https://filings.xbrl.org/indexes/filings-{year}.json"
    try:
        raw = fetch(url)
        plan = private_review(root, directory, history, json.loads(raw), year, as_of, retained=retained)
        sources["filings"] = dict(status="ok", url=url, year=year, sha256=hashlib.sha256(raw).hexdigest())
    except Exception:
        for r in backlog:
            r.update(filings=[], reviewRequired=True)
        plan = retained_filings(backlog, directory, retained, as_of)
    work = {r["id"]:r for r in plan}
    if set(work) != {r["id"] for r in backlog} or set(ownership) != set(history["coverage"]):
        raise ValueError("Incomplete discovery")
    results = {key:dict(reviewRequired=True, positions=rows, filingReview=work.get(key))
               for key, rows in ownership.items()}
    snapshot = dict(schema=1, asOf=as_of, generation=directory["generation"],
                    payloadHash=directory["payloadHash"], publicPublication=False,
                    sources=sources, issuers=results)
    store_discovery(client, snapshot, as_of)
    complete = all(x["status"]=="ok" for x in sources.values())
    return "verified" if complete else "partial"


def optional_discovery(client, env, root=ROOT):
    if not private_review_allowed(env):
        return
    import signal
    class BudgetExpired(BaseException):
        pass
    def expire(*args):
        raise BudgetExpired()
    result = "unavailable"
    try:
        old = signal.signal(signal.SIGALRM, expire)
        try:
            signal.alarm(210)
            result = discover_private(client, root, datetime.now(timezone.utc).date())
        finally:
            signal.alarm(0)
            signal.signal(signal.SIGALRM, old)
    except (Exception, BudgetExpired):
        pass
    print("Private fund and filing review: "+result, file=sys.stderr)


def private_review_allowed(env):
    ref = "LordOftheIdiot5/stockwatch/.github/workflows/private-observation-archive.yml@refs/heads/main"
    return (env.get("GITHUB_ACTIONS") == "true" and env.get("GITHUB_WORKFLOW_REF") == ref
            and env.get("GITHUB_REF") == "refs/heads/main"
            and env.get("GITHUB_EVENT_NAME") in ("schedule","workflow_dispatch"))


def optional_global_review(client, env, root=ROOT):
    """Run after ordinary archive outputs. Keep the receipt JSON stream unchanged."""
    if not private_review_allowed(env):
        return
    import signal
    class BudgetExpired(BaseException):
        pass
    def expire(*args):
        raise BudgetExpired()
    result = "unavailable"
    try:
        from listing_identity_r2 import daily_review
        old = signal.signal(signal.SIGALRM, expire)
        try:
            signal.alarm(165)
            result = daily_review(client,root,datetime.now(timezone.utc))
        finally:
            signal.alarm(0)
            signal.signal(signal.SIGALRM,old)
    except BudgetExpired:
        result = "budget reached"
    except Exception:
        # Never put private error strings, identifiers or provider responses in Actions logs.
        pass
    print("Private identity review: " + result, file=sys.stderr)

def main():
    try:
        account=configuration(os.environ,smoke_only=True)
        import boto3
        from botocore.config import Config
        client=boto3.client("s3",endpoint_url=f"https://{account}.r2.cloudflarestorage.com",
            region_name="auto",aws_access_key_id=os.environ["STOCKWATCH_R2_ACCESS_KEY_ID"],
            aws_secret_access_key=os.environ["STOCKWATCH_R2_SECRET_ACCESS_KEY"],
            config=Config(signature_version="s3v4",connect_timeout=15,read_timeout=60,retries={"max_attempts":3,"mode":"standard"}))
        rows=collect(client,os.environ)
        for row in rows:
            print(json.dumps(row))
        if any(r["storageStatus"]=="failed" for r in rows):
            return 1
        optional_global_review(client,os.environ)
        optional_discovery(client,os.environ)
        return 0
    except Exception as exc:
        print(json.dumps({"status":"failed","errorType":type(exc).__name__,"publicPublication":False}))
        return 1

if __name__=="__main__":
    sys.exit(main())
