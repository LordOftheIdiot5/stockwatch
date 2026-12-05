"""Review-only aggregate intelligence coverage; no company or organization joins."""
from datetime import datetime,timezone,date
from html import escape
import json,hashlib
HOSTS={"sentinel":"https://sentinel.nordl.dev/","crypto":"https://crypto.nordl.dev/"}
def require(ok,msg):
    if not ok:raise ValueError(msg)
def count(n):
    require(type(n) is int and n>=0,"invalid count")
    return n
def source_day(s,as_of):
    require(isinstance(s,str) and date.fromisoformat(s)<=as_of,"future or invalid source date")
    return s
def collect(get_public,as_of,now=None):
    now=now or datetime.now(timezone.utc)
    require(now.tzinfo is not None and now.astimezone(timezone.utc).date()==as_of,"not an as-of replay")
    result={"observedAt":now.isoformat(),"scope":"review_only_aggregate_coverage","platforms":{},"weekly":"Historical daily briefing archive not connected; no weekly changes inferred."}
    for kind,host in HOSTS.items():
        out={"status":"unavailable","source":host,"warnings":[]}
        result["platforms"][kind]=out
        def read(path):
            return json.loads(get_public(host+path,2*1024*1024))
        try:
            raw=get_public(host+"data.json",2*1024*1024);d=json.loads(raw);st=read("api/storage")
            require(st["status"]=="ok" and st["kind"]==kind and st["storage"]=="cloudflare-d1" and st["version"]==d["version"],"archive identity mismatch")
            doc=next((x for x in st["documents"] if x.get("path")=="data.json"),None)
            require(doc and doc["sha256"]==hashlib.sha256(raw).hexdigest(),"archive document mismatch")
            c=st["counts"]
            def match(key,field,minimum):
                n=count(c[key]);require(n==len(d[field]) and n>=minimum,"reference coverage mismatch");return n
            metrics={"indexedReferenceRows":sum(count(x) for x in c.values()),"retainedReferenceReleases":count(st["retainedReleases"])}
            require(metrics["retainedReferenceReleases"]>=1,"no retained releases")
            if kind=="sentinel":
                metrics.update(historicalCases=match("records","records",17),historicalOrganizationProfiles=match("organizations","organizations",7),financialOutcomes=match("financial_enforcement","financialEnforcement",3))
                stat=read("api/national-statistics");p=read("national-statistics.json")
                require(stat["status"]=="ok" and stat["retainedSnapshots"]>=1 and stat["retrievedAt"]==p["retrievedAt"],"statistics archive mismatch")
                n=count(stat["observations"]);k=count(stat["countries"])
                require(n==len(p["rows"]) and k==len({r["code"] for r in p["rows"]}) and n>=1790 and k>=186,"statistics counts mismatch")
                require(stat["sourceUpdated"]==p["sourceUpdated"],"statistics date mismatch")
                metrics.update(nationalAnnualObservations=n,reportingEconomies=k,statisticsSourceDate=source_day(stat["sourceUpdated"],as_of))
            else:
                metrics.update(assetReferences=match("records","records",166),marketIdentityMappings=match("market_mappings","marketMappings",156),historicalCandles=count(st["marketCandles"]),historicalPriceObservations=count(st["marketObservations"]))
                require(metrics["historicalCandles"]>=5981 and metrics["historicalPriceObservations"]>=5981,"historical archive regression")
                out["collectorStatus"]="not enabled" if st.get("marketCollector")=="not-enabled" else "not independently verified"
                if out["collectorStatus"]=="not enabled":out["warnings"].append("Continuous broad-market collection not enabled.")
                mica=read("api/mica-country");p=read("mica-country.json")
                require(mica["status"]=="ok" and mica["retainedSnapshots"]>=1 and mica["commit"]==p["commit"] and mica["rows"]==p["rows"],"MiCA archive mismatch")
                rows=p["rows"];require(len(rows)==30 and len({r["cc"] for r in rows})==30,"EEA coverage mismatch")
                n=sum(count(r["entries"]) for r in rows);f=sum(count(r["future"]) for r in rows)
                require(n==p["totalEntries"]==mica["totalEntries"] and f==p["futureEntries"]==mica["futureEntries"] and f<=n,"MiCA totals mismatch")
                require(mica["lastDataUpdate"]==p["lastDataUpdate"],"MiCA source date mismatch")
                metrics.update(micaStates=30,micaRegisterEntries=n,micaFutureEntries=f,micaSourceDate=source_day(p["lastDataUpdate"],as_of))
            out.update(status="verified",metrics=metrics,version=d["version"])
        except (OSError,ValueError,TypeError,KeyError,AttributeError,OverflowError):
            out["warnings"].append("Archive or source validation failed; counts withheld.")
        try:
            mon=read("api/source-monitor")
            if mon["status"]=="not-run":
                out["warnings"].append("First official-source monitor run not recorded.")
            else:
                require(mon["status"]=="ok" and count(mon["retainedRuns"])>=1,"monitor unavailable")
                stamp=datetime.fromisoformat(mon["checkedAt"].replace("Z","+00:00"))
                age=(now-stamp).total_seconds()/86400
                require(stamp.tzinfo is not None and age>=-0.05,"monitor date invalid")
                rows=mon["rows"];require(len(rows)>=3 and len({x["id"] for x in rows})==len(rows),"monitor coverage incomplete")
                require(all(x["status"] in ("baseline","changed","unchanged","unavailable") for x in rows),"monitor status invalid")
                out["monitor"]={"checkedAt":mon["checkedAt"],"sources":len(rows),"changed":sum(x["status"]=="changed" for x in rows),"unavailable":sum(x["status"]=="unavailable" for x in rows)}
                if age>9:out["warnings"].append("Weekly source monitor is overdue.")
                if out["monitor"]["unavailable"]:out["warnings"].append("Official-source retrieval failures.")
                if out["monitor"]["changed"]:out["warnings"].append("Source fingerprints changed; review required, not verified legal changes.")
        except (OSError,ValueError,TypeError,KeyError,AttributeError,OverflowError):
            out["warnings"].append("Official-source monitor unavailable.")
    return result
LABELS={"indexedReferenceRows":"Indexed reference rows","retainedReferenceReleases":"Retained reference releases","historicalCases":"Historical legal case records","historicalOrganizationProfiles":"Historical organization profiles","financialOutcomes":"Historical financial enforcement outcomes","nationalAnnualObservations":"National annual observations","reportingEconomies":"Reporting economies","statisticsSourceDate":"Statistics source date","assetReferences":"Asset references","marketIdentityMappings":"Market identity mappings","historicalCandles":"Stored historical candles","historicalPriceObservations":"Stored dated price observations","micaStates":"EEA states","micaRegisterEntries":"MiCA register entries (not active licences)","micaFutureEntries":"Future-dated entries included","micaSourceDate":"MiCA source date"}
def render(report):
    if not report:return ""
    require(report["scope"]=="review_only_aggregate_coverage","review scope")
    e=lambda v:escape(str(v),quote=True)
    cards=[]
    for kind,host in HOSTS.items():
        p=report["platforms"][kind];status=p["status"]
        rows="".join(f'<tr><th>{e(LABELS[k])}</th><td>{e(v)}</td></tr>' for k,v in p.get("metrics",{}).items() if k in LABELS) if status=="verified" else ""
        warnings="".join(f'<li>{e(x)}</li>' for x in p["warnings"])
        mon=p.get("monitor")
        monitor=f'<p>Official-source check {e(mon["checkedAt"])} · {e(mon["sources"])} sources · {e(mon["changed"])} fingerprints changed · {e(mon["unavailable"])} unavailable.</p>' if mon else ""
        cards.append(f'<article data-intelligence-platform="{kind}"><h3>{kind.title()}</h3><p>Archive status: {e(status)}</p><table><tbody>{rows}</tbody></table>{monitor}<ul>{warnings}</ul><a href="{host}">Open research platform</a></article>')
    return f'<section id="sentinel-crypto-coverage"><h2>Sentinel and Crypto · verified coverage</h2><p>Observed {e(report["observedAt"])}. Dataset inventory only, not current legal activity, new sanctions, investment signals or live prices. Historical counts are not weekly event totals.</p><div class="graph-grid">{"".join(cards)}</div><p>{e(report["weekly"])}</p></section>'
