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
    scanner = kind == "scanner-observations"
    if scanner:
        records = obj.get("records")
        if (obj.get("observationDate") != day or not isinstance(records,list)
                or not 0 < len(records) <= 1_000_000
                or any(not isinstance(r,dict) or r.get("date") != day for r in records)):
            raise ValueError("Invalid scanner partition")
    raw=payload(obj)
    digest=hashlib.sha256(raw).hexdigest()
    key=f"observations/{kind}/{day}/{digest}.json"
    status=verified_put(client,raw,key,{"type":kind,"publicpublication":"false"},"application/json")
    result = {"dataset":kind,"day":day,"storageStatus":status,"readbackVerified":True,"bytes":len(raw),"publicPublication":False}
    if scanner:
        result["records"] = len(records)
    return result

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


_ANNUAL_COUNTS = frozenset((
    "withheld_rows", "conflicting_periods", "issuer_periods", "issuers",
    "filing_receipts", "listing_references", "reported_facts", "revised_periods",
    "unreviewed_periods", "unverified_consolidation", "adjacent_period_pairs",
    "shared_tags", "currency_changes", "gaps", "reviewed_pairs",
))


def _evidence_time(value):
    if not isinstance(value, str) or not re.fullmatch(
            r"[0-9]{4}-[0-9]{2}-[0-9]{2}T[0-9]{2}:[0-9]{2}:[0-9]{2}(?:\.[0-9]{1,6})?(?:Z|[+-][0-9]{2}:[0-9]{2})", value):
        raise ValueError("Invalid source timestamp")
    return datetime.fromisoformat(value.replace("Z", "+00:00")).astimezone(timezone.utc)


def private_annual_gap_review(root, as_of, index_bytes, read_report, *, limit=5):
    """Explicit in-memory review only. No timer, archive writes or default reader.

    The caller supplies a single official annual index and a bounded reader that
    returns (final URL, response bytes). Stop on transport errors or redirects.
    """
    from esef_filing_index import annual_gap_plan, annual_gap_facts
    if type(limit) is not int or not 0 <= limit <= 5:
        raise ValueError("Invalid report allowance")
    plan = annual_gap_plan(root, as_of, index_bytes)
    candidates = plan.pop("candidates")
    attempted, held, records, stopped = 0, {}, [], False
    for candidate in candidates[:limit]:
        attempted += 1
        try:
            url, raw = read_report(candidate["jsonUrl"])
        except (OSError, TimeoutError, TypeError, ValueError):
            stopped = True
            break
        if url != candidate["jsonUrl"]:
            stopped = True
            break
        try:
            records.append(annual_gap_facts(candidate, raw, as_of))
        except (KeyError, TypeError, AttributeError, ValueError, ArithmeticError, RecursionError) as exc:
            reason = {"Conflicting annual facts": "conflicting_facts",
                      "insufficient core annual facts": "missing_facts",
                      "ambiguous annual period": "period_hold",
                      "ambiguous or missing reporting currency": "currency_hold"}.get(str(exc), "report_hold")
            held[reason] = held.get(reason, 0) + 1
    return dict(**plan, attempted=attempted, held=sum(held.values()), holdReasons=held, stopped=stopped,
                deferred=len(candidates)-attempted, records=records,
                publicPublication=False, financialFactsPublished=0)


def annual_history_evidence(raw, as_of):
    """Use the filing projection's cutoff even on a later archive run."""
    doc = json.loads(raw)
    generated, cutoff = doc["generated"], doc["asOf"]
    rows, coverage = doc["companies"], doc["coverage"]
    if (type(doc["schemaVersion"]) is not int or doc["schemaVersion"] != 1
            or doc["dataset"] != "esef-annual-fundamentals"
            or doc["source"] != "https://filings.xbrl.org/"
            or not dated(cutoff) or not dated(as_of)
            or not cutoff <= _evidence_time(generated).date().isoformat() <= as_of
            or not isinstance(rows, list) or not rows
            or type(coverage["companies"]) is not int or coverage["companies"] != len(rows)
            or type(coverage["listings"]) is not int
            or coverage["listings"] != len({lid for r in rows for lid in r["listingIds"]})):
        raise ValueError("Invalid filing projection")
    try:
        from financial_history import esef_history_coverage
        counts = esef_history_coverage(as_of=cutoff, statements=rows)
        if (not isinstance(counts, dict) or counts.keys() != _ANNUAL_COUNTS
                or any(type(v) is not int or v < 0 for v in counts.values())
                or counts["issuer_periods"] + counts["withheld_rows"] > len(rows)
                or not (counts["issuer_periods"] or counts["withheld_rows"] or counts["conflicting_periods"])
                or counts["reviewed_pairs"] > counts["adjacent_period_pairs"]
                or counts["adjacent_period_pairs"] > counts["issuer_periods"] - counts["issuers"]):
            raise ValueError("Invalid annual coverage")
    except Exception:
        # An audit failure must not discard the existing filing review's valid input.
        return rows, {"status": "unavailable"}
    return rows, dict(status="ok", asOf=cutoff, generated=generated,
                      sha256=hashlib.sha256(raw).hexdigest(), counts=counts)


def _indexed_notices(folder, as_of):
    """Validate the complete month manifest. Never substitute the rolling feed."""
    raw_index = (folder / "index.json").read_bytes()
    index = json.loads(raw_index)
    months, total = index["months"], index["total"]
    generation = _evidence_time(index["generated"])
    if (not dated(as_of) or generation.date().isoformat() > as_of
            or not isinstance(months, list) or not months or type(total) is not int or total < 1):
        raise ValueError("Invalid news archive")
    partitions = {}
    for meta in months:
        month, count = meta["month"], meta["count"]
        if (not isinstance(month, str) or not re.fullmatch(r"[0-9]{4}-(?:0[1-9]|1[0-2])", month)
                or month in partitions or type(count) is not int or count < 1):
            raise ValueError("Invalid news month")
        partitions[month] = meta
    if (sum(p["count"] for p in months) != total or
            set(partitions) != {p.stem for p in folder.glob("????-??.json")}):
        raise ValueError("Incomplete month index")

    digest = hashlib.sha256(hashlib.sha256(raw_index).digest())
    notices = []
    for month, meta in sorted(partitions.items()):
        raw = (folder / (month + ".json")).read_bytes()
        partition = json.loads(raw)
        rows = partition["items"]
        if (partition.get("month") != month or not isinstance(rows, list) or len(rows) != meta["count"]
                or any(not isinstance(row, dict) for row in rows)):
            raise ValueError("Inconsistent disclosure partition")
        dates, ids = [], set()
        for row in rows:
            key, url = row.get("id"), row.get("url")
            if (not isinstance(key, str) or not key.strip() or key in ids
                    or not isinstance(url, str) or not re.match(r"https://[^/?#\s]+", url)):
                raise ValueError("Invalid disclosure identity")
            ids.add(key)
            published = _evidence_time(row["published"])
            if "available" in row and not published <= _evidence_time(row["available"]) <= generation:
                raise ValueError("Invalid source availability")
            dates.append(published)
        if (min(dates) != _evidence_time(meta["first"]) or max(dates) != _evidence_time(meta["last"])
                or max(dates) > generation or any(t.isoformat()[:7] != month for t in dates)):
            raise ValueError("Disclosure date mismatch")
        digest.update(month.encode("ascii") + hashlib.sha256(raw).digest())
        notices.extend(rows)
    return generation, notices, dict(archiveRows=total, partitionCount=len(partitions),
                                     archiveSha256=digest.hexdigest())


def pair_snapshot(directory, data, as_of):
    """Undirected review pointers only. Co-mentions never create map edges."""
    from collections import Counter, defaultdict
    from datetime import date
    from company_history import _excluded
    from relationship_discovery import private_pair_review

    graph = json.loads((data / "company-relationships.json").read_bytes())
    review = json.loads((data / "relationship-review.json").read_bytes())
    generated = _evidence_time(review["generated"])
    # Daily discovery can straddle midnight. Never reuse older queues as fresh.
    if not 0 <= (date.fromisoformat(as_of) - generated.date()).days <= 1:
        raise ValueError("Outdated relationship review")
    groups = private_pair_review(graph, review, generated.isoformat())

    def blocked(row):
        return (_excluded(row) or "rights" in row or
                any(row.get(k, False) is not False for k in ("denied","withheld","ambiguous","held","revoked")) or
                any(row.get(k, True) is not True for k in ("eligible","permitted","allowed")))

    if blocked(directory) or blocked(review) or blocked(graph):
        raise ValueError("Unavailable pair inputs")

    def aliases(key):
        if not isinstance(key, str) or not key.strip():
            raise ValueError("Invalid company identifier")
        yield key
        if re.fullmatch(r"(?:grid|ref|listing):[A-Z0-9]{4}:[^:]+", key):
            yield key.split(":", 1)[1]

    routes = defaultdict(set)
    companies = {}
    for company in directory["companies"]:
        issuer = company["id"]
        if issuer in companies:
            raise ValueError("Duplicate directory issuer")
        companies[issuer] = company
        for key in [issuer, *company.get("listingIds", []), *company.get("members", [])]:
            for alias in aliases(key):
                routes[alias].add(issuer)

    def resolve(node):
        keys = [node[k] for k in ("listingId", "memberId", "profileId") if node.get(k) is not None]
        if not keys:
            return None
        hits = [routes.get(alias, set()) for key in keys for alias in aliases(key)]
        if any(len(h) != 1 for h in hits) or len(set.union(*hits)) != 1:
            return None
        issuer = next(iter(hits[0]))
        row = companies[issuer]
        if (blocked(row) or
                node.get("memberId") and node["memberId"] not in row.get("members", []) or
                any(k in node and node[k] != row.get(k) for k in ("isin","mic"))):
            return None
        return issuer

    resolved = {node["id"]: resolve(node) for node in graph["entities"]}
    # A second graph node for the same issuer can disguise a known pair
    # as a new one. Count held aliases too, before withholding them.
    counts = Counter(resolved.values())
    for node in graph["entities"]:
        key = node["id"]
        if blocked(node) or counts[resolved[key]] != 1:
            resolved[key] = None
    pointers = {}
    receipt = dict(status="ok", generated=generated.isoformat(), compiledOn=graph["compiledOn"],
                   unmatchedPairs=0)
    for group, pairs in groups.items():
        matched = []
        for pair in pairs:
            refs = [resolved[k] for k in pair["entityIds"]]
            if None in refs or len(set(refs)) != 2:
                receipt["unmatchedPairs"] += 1
                continue
            matched.append(dict(pair, issuerIds=refs, reviewRequired=True, relationshipVerified=False))
        pointers[group] = sorted(matched, key=lambda r: (-r["sourceCount"], r["entityIds"]))
        receipt[group] = len(matched)
    return receipt, pointers


def commercial_snapshot(directory, listings, data, as_of):
    from relationship_discovery import commercial_review

    generation, notices, counts = _indexed_notices(data / "news-store", as_of)
    observed = generation.date().isoformat()
    leads = commercial_review(directory["companies"], notices, observed, listings=listings)
    if set(leads) != {c["id"] for c in directory["companies"]}:
        raise ValueError("Incomplete issuer projection")
    urls = set()
    allowed = {"routeId", "sourceIssuer", "sourceUrl", "published", "available",
               "topics", "reviewRequired", "relationshipVerified"}
    for key, items in leads.items():
        if not isinstance(items, list):
            raise ValueError("Invalid commercial review")
        for item in items:
            url = item["sourceUrl"]
            if (set(item) != allowed or item["routeId"] != key or item["sourceIssuer"] + ".OL" != key
                    or not re.fullmatch(r"https://newsweb[.]oslobors[.]no/message/[1-9][0-9]{0,9}", url)
                    or url in urls or item["reviewRequired"] is not True or item["relationshipVerified"] is not False
                    or not isinstance(item["topics"], list) or not item["topics"]
                    or not set(item["topics"]) <= {"supply","customer","contract","financing","repayment"}):
                raise ValueError("Unsafe commercial projection")
            published = _evidence_time(item["published"])
            available = published if item["available"] is None else _evidence_time(item["available"])
            if not published <= available <= generation:
                raise ValueError("Invalid disclosure availability")
            urls.add(url)
    return dict(status="ok", generated=generation.isoformat(), through=observed,
                reviewLeads=len(urls), issuersWithLeads=sum(map(bool, leads.values())), **counts), leads


def _register_bindings(rows, roster):
    """Require an unambiguous identity layer even for a zero-result review."""
    from relationship_discovery import _registry_key, _register_lei

    common = {"public", "checkedOn", "validUntil"}
    entities, registry = {}, {}
    for row in rows["entities"]:
        lei = row["lei"]
        if (not _register_lei(lei) or row.get("active") is not True or row.get("status") != "ISSUED"
                or row.keys() - common - {"lei", "registry", "status", "active"}
                or entities.setdefault(lei, row) != row):
            return False
        if "registry" in row:
            key = _registry_key(row["registry"])
            if not key or registry.setdefault(key, lei) != lei:
                return False

    by_issuer, by_lei = {}, {}
    for row in rows["matches"]:
        issuer = row["issuer"]
        lei = row.get("lei")
        if "registry" in row:
            resolved = registry.get(_registry_key(row["registry"]))
            if not resolved or ("lei" in row and lei != resolved):
                return False
            lei = resolved
        if (issuer not in roster or not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_:.-]{0,127}", issuer)
                or lei not in entities or row.get("reviewed") is not True
                or row.keys() - common - {"issuer", "lei", "registry", "reviewed"}
                or by_issuer.setdefault(issuer, lei) != lei or by_lei.setdefault(lei, issuer) != issuer):
            return False
    return bool(by_issuer)


def register_snapshot(directory, batches, approved_digests, as_of):
    """Pure offline projection. Pass private_inputs' directory and separately approved pins.

    Each pin covers the entire normalized public batch (including its source,
    revision, directory and dates) in canonical payload encoding. No retrieval,
    persistence or publication. Missing inputs are not empty search results.
    """
    from relationship_discovery import register_review

    generation, digest = directory["generation"], directory["payloadHash"]
    ids = [c["id"] for c in directory["companies"]]
    if (not dated(as_of) or type(generation) is not int or generation < 0
            or not isinstance(digest, str) or not re.fullmatch("[0-9a-f]{64}", digest)
            or not ids or any(not isinstance(k, str) or not k for k in ids)
            or len(set(ids)) != len(ids)):
        raise ValueError("Invalid register review directory")
    roster = set(ids)
    sources = {name: {"status": "unavailable"} for name in ("register", "events")}
    result = dict(schema=1, asOf=as_of, generation=generation, payloadHash=digest,
                  publicPublication=False, reviewRequired=True, sources=sources, status="partial")

    def read(name, source, fields):
        batch = batches[name]
        if (not isinstance(batch, dict) or set(batch) != {
                "source", "revision", "generation", "payloadHash", "public", "checkedOn",
                "validUntil", "counts", "rows"}
                or batch["source"] != source or batch["public"] is not True
                or type(batch["revision"]) is not int or batch["revision"] < 1
                or type(batch["generation"]) is not int or batch["generation"] != generation
                or batch["payloadHash"] != digest
                or not dated(batch["checkedOn"]) or not dated(batch["validUntil"])
                or not batch["checkedOn"] <= as_of < batch["validUntil"]
                or (date.fromisoformat(as_of) - date.fromisoformat(batch["checkedOn"])).days > 30):
            raise ValueError("Unusable review manifest")
        pin = hashlib.sha256(payload(batch)).hexdigest()
        rows, counts = batch["rows"], batch["counts"]
        if (pin != approved_digests[name] or not isinstance(rows, dict)
                or not isinstance(counts, dict) or set(rows) != fields or set(counts) != fields):
            raise ValueError("Unapproved review batch")
        for field, items in rows.items():
            if (not isinstance(items, list) or type(counts[field]) is not int
                    or counts[field] != len(items)):
                raise ValueError("Invalid review count")
            for row in items:
                if (not isinstance(row, dict) or row.get("public") is not True
                        or not dated(row.get("checkedOn")) or not dated(row.get("validUntil"))
                        or not row["checkedOn"] <= batch["checkedOn"]
                        or (date.fromisoformat(as_of) - date.fromisoformat(row["checkedOn"])).days > 30
                        or row["validUntil"] <= as_of):
                    raise ValueError("Restricted or expired review row")
        receipt = dict(source=source, revision=batch["revision"], sha256=pin, counts=counts.copy(),
                       checkedOn=batch["checkedOn"], validUntil=batch["validUntil"], status="ok")
        return rows, receipt

    try:
        rows, receipt = read("register", "GLEIF", {"entities", "matches", "relationships"})
        if not _register_bindings(rows, roster):
            return result
        projection = register_review(**rows, events=[], as_of=as_of)
    except (KeyError, ValueError, TypeError, OverflowError):
        return result
    result["accounting"] = projection["accounting"]
    sources["register"] = receipt
    receipt["pairs"] = len(result["accounting"])
    retained = sum(len(pair["references"]) for pair in result["accounting"])
    if retained != len({payload(row) for row in rows["relationships"]}):
        receipt["status"] = "partial"

    try:
        cases, receipt = read("events", "Sentinel", {"events"})
        # Never convert a register parent into a party to a case.
        events = register_review(rows["entities"], rows["matches"], [], cases["events"],
                                 as_of=as_of)["events"]
    except (KeyError, ValueError, TypeError, OverflowError):
        return result
    result["events"] = events
    sources["events"] = receipt
    receipt["subjects"] = len(events)
    if len(events) != len({payload(row) for row in cases["events"]}):
        receipt["status"] = "partial"
    if all(s["status"] == "ok" for s in sources.values()):
        result["status"] = "inputs_checked"
    return result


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
    try:
        retained, sources["annualHistory"] = annual_history_evidence(
            (data/"fundamentals-esef-v1.json").read_bytes(), as_of)
    except (OSError, ValueError, KeyError, TypeError, OverflowError):
        retained, sources["annualHistory"] = [], {"status":"unavailable"}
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
    try:
        commercial, pointers = commercial_snapshot(directory, listings, data, as_of)
        if set(pointers) != set(results):
            raise ValueError("Commercial review directory mismatch")
    except Exception:
        # Missing evidence is distinct from an empty, successfully checked list.
        sources["commercial"] = {"status":"unavailable"}
    else:
        sources["commercial"] = commercial
        for key, result in results.items():
            result["commercialReview"] = pointers[key]
    snapshot = dict(schema=1, asOf=as_of, generation=directory["generation"],
                    payloadHash=directory["payloadHash"], publicPublication=False,
                    sources=sources, issuers=results)
    try:
        sources["pairs"], snapshot["pairReview"] = pair_snapshot(directory, data, as_of)
    except (ValueError, KeyError, TypeError, OSError, AttributeError, OverflowError):
        sources["pairs"] = {"status":"unavailable"}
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
