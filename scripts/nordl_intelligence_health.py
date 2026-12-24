"""DB06: independent production data-health checks; no new scheduler or financial relationship inference."""
from __future__ import annotations
import argparse,json,hashlib
from datetime import datetime,timezone
from pathlib import Path
from production_health import fetch
HOSTS={"sentinel":"https://sentinel.nordl.dev/","crypto":"https://crypto.nordl.dev/"}
def audit(get=fetch,now=None):
    now=now or datetime.now(timezone.utc)
    issues=[]; metrics={}; checks=[]
    def issue(code,level,message):issues.append({"code":code,"severity":level,"message":message})
    def require(ok,message):
        if not ok:raise ValueError(message)
    def age(value):
        t=datetime.fromisoformat(value.replace("Z","+00:00"))
        if t.tzinfo is None:raise ValueError("Missing timezone")
        days=(now-t).total_seconds()/86400
        require(days>=-0.05,"Future observation")
        return max(0,days)
    def read(kind,path):
        body,_=get(HOSTS[kind]+path)
        return json.loads(body)
    def check(code,fn):
        try:fn();checks.append({"id":code,"ok":True})
        except Exception as e:
            checks.append({"id":code,"ok":False})
            issue(code,"critical",type(e).__name__+": "+str(e).splitlines()[0][:180])
    for kind in HOSTS:
        m={};metrics[kind]=m
        def storage():
            raw,_=get(HOSTS[kind]+"data.json");data=json.loads(raw)
            require(data.get("kind")==kind and isinstance(data.get("version"),str),"Static reference identity mismatch")
            m["staticVersion"]=data["version"]
            try:s=read(kind,"api/storage")
            except Exception as exc:
                m["archiveHttp"]=getattr(exc,"code",None)
                raise
            m["archiveHttp"]=200
            m["archiveVersion"]=s.get("version")
            require(s.get("kind")==kind and s.get("storage")=="cloudflare-d1" and s.get("status")=="ok","D1 unavailable or wrong service")
            require(s.get("version")==data.get("version"),"Deployed archive version differs from reference data")
            require(s.get("retainedReleases",0)>=1 and len(s.get("documents",[]))>=1,"Missing retained archive")
            document=next((x for x in s["documents"] if x.get("path")=="data.json"),None)
            require(document and document.get("sha256")==hashlib.sha256(raw.encode("utf-8")).hexdigest(),"Deployed data.json content hash differs from D1 archive")
            counts=s["counts"]
            if kind=="sentinel" and "financialEnforcement" in data:
                require(counts.get("financial_enforcement")==len(data["financialEnforcement"]),"Financial enforcement archive coverage mismatch")
            for key,field,minimum in ([("records","records",17),("organizations","organizations",7),("organization_evidence","organizationEvidence",2)] if kind=="sentinel" else [("records","records",166),("market_mappings","marketMappings",156),("jurisdiction_research","jurisdictionResearch",11)]):
                require(counts.get(key)==len(data[field]) and counts[key]>=minimum,key+" archive coverage mismatch")
            m.update({"version":s["version"],"indexedRows":sum(counts.values()),"retainedReleases":s["retainedReleases"],"referenceCounts":counts})
            if kind=="crypto":
                require(s.get("marketObservations",0)>=5981 and s.get("marketCandles",0)>=5981,"Historical market archive below baseline")
                m.update({"marketObservations":s["marketObservations"],"marketCandles":s["marketCandles"],"marketCollector":s.get("marketCollector","unknown")})
                if s.get("marketCollector")=="not-enabled":
                    m["knownCoverageGap"]="Continuous broad-market collection not enabled"
                elif s.get("marketCollector")!="configured; schedule not verified":
                    issue("crypto_collector_unknown","warning","Unexpected collector state; verify configuration")
        check(kind+"_d1",storage)
        if kind=="crypto":
            def worker():
                # Independently detect old Worker code even when D1 is unavailable.
                h=read(kind,"api/health")
                m["workerVersion"]=h.get("version")
                require(h.get("service")=="nordl-crypto" and h.get("status")=="ok","Worker health unavailable")
                require(isinstance(m.get("staticVersion"),str) and h.get("version")==m["staticVersion"],"Worker and static reference versions differ")
            check("crypto_worker_cutover",worker)
        def monitor():
            p=read(kind,"source-monitor.json")
            if p.get("status")!="not-run":
                require(p.get("schema")==1 and isinstance(p.get("rows"),list) and isinstance(p.get("checkedAt"),str),"Static monitor report invalid")
                m["staticMonitorRows"]=len(p["rows"])
                m["staticMonitorCheckedAt"]=p["checkedAt"]
                # JSON.stringify-compatible for this schema (ordered fields, integer HTTP status, text/null).
                require(all(type(r.get("http")) is int for r in p["rows"]),"Static monitor HTTP values invalid")
                m["staticMonitorHash"]=hashlib.sha256(json.dumps(p,ensure_ascii=False,separators=(",",":"),allow_nan=False).encode("utf-8")).hexdigest()
            try:s=read(kind,"api/source-monitor")
            except Exception as exc:
                m["monitorHttp"]=getattr(exc,"code",None)
                raise
            m["monitorHttp"]=200
            if s.get("status")=="not-run":
                require(p.get("status")=="not-run","Static monitor report exists but archive reports not-run")
                m["sourceMonitor"]="not-run"
                issue(kind+"_source_monitor_pending","warning","First scheduled source check not yet recorded")
                return
            require(s.get("status")=="ok" and s.get("retainedRuns",0)>=1,"Source monitor archive unavailable")
            m["archiveMonitorHash"]=s.get("reportId")
            require(p.get("status")!="not-run" and s.get("reportId")==m.get("staticMonitorHash") and all(s.get(k)==v for k,v in p.items()),"Static monitor report differs from archived report")
            rows=s["rows"];require(len(rows)>=3 and len({r["id"] for r in rows})==len(rows),"Source coverage incomplete")
            # Sentinel distinguishes an explicit publisher refusal from a transient outage.
            known=("baseline","changed","unchanged","unavailable")
            require(all(r["status"] in known or
                        (kind=="sentinel" and r["status"]=="blocked" and r.get("http")==403)
                        for r in rows),"Invalid source status")
            if kind=="sentinel":
                m["sourcesBlocked"]=sum(r["status"]=="blocked" for r in rows)
            days=age(s["checkedAt"])
            m.update({"sourceMonitor":"ok","sourceMonitorAgeDays":round(days,2),"sourceMonitorReports":s["retainedRuns"],"sourcesUnavailable":sum(r["status"]=="unavailable" for r in rows),"sourcesChanged":sum(r["status"]=="changed" for r in rows)})
            if days>9:issue(kind+"_source_monitor_stale","warning","Weekly source-monitor report older than nine days")
            if m.get("sourcesBlocked"):
                issue(kind+"_source_monitor_blocked","warning",
                      f'{m["sourcesBlocked"]} official source checks blocked by publishers (HTTP 403)')
            if m["sourcesUnavailable"]:issue(kind+"_source_monitor_failures","warning","One or more official source probes unavailable")
        check(kind+"_source_monitor",monitor)
        def dataset():
            if kind=="sentinel":
                p=read(kind,"national-statistics.json");s=read(kind,"api/national-statistics")
                require(s.get("status")=="ok" and s.get("retainedSnapshots",0)>=1 and s.get("retrievedAt")==p.get("retrievedAt"),"Historical statistics archive missing or mismatched")
                rows=p["rows"];countries=len({r["code"] for r in rows})
                require(s["observations"]==len(rows) and len(rows)>=1790 and s["countries"]==countries and countries>=186,"Historical statistics below accepted coverage")
                m.update({"nationalObservations":len(rows),"reportingEconomies":countries,"statisticsSourceUpdated":s["sourceUpdated"],"statisticsSnapshots":s["retainedSnapshots"]})
                # A source-date lag is different from a failed monthly fetch. The updater
                # intentionally does not rewrite an unchanged snapshot.
                m["statisticsContentAgeDays"]=round(age(p["retrievedAt"]),2)
            else:
                p=read(kind,"mica-country.json");s=read(kind,"api/mica-country")
                require(s.get("status")=="ok" and s.get("retainedSnapshots",0)>=1 and s.get("commit")==p.get("commit"),"MiCA archive missing or mismatched")
                rows=p["rows"];require(len(rows)==30 and len({r["cc"] for r in rows})==30,"EEA coverage incomplete")
                require(s["rows"]==rows and s["totalEntries"]==p["totalEntries"]==sum(r["entries"] for r in rows),"MiCA aggregate mismatch")
                require(s["futureEntries"]==p["futureEntries"]==sum(r["future"] for r in rows),"Future-dated entry mismatch")
                m.update({"micaStates":len(rows),"micaRegisterEntries":p["totalEntries"],"micaFutureEntries":p["futureEntries"],"micaSourceDate":p["lastDataUpdate"],"micaSnapshots":s["retainedSnapshots"]})
                m["micaContentAgeDays"]=round(age(p["generatedAt"]),2)
        check(kind+"_structured_dataset",dataset)
    return {"generated":now.isoformat(),"status":"critical" if any(i["severity"]=="critical" for i in issues) else "degraded" if issues else "ok","checks":checks,"metrics":metrics,"issues":issues}
def main():
    p=argparse.ArgumentParser();p.add_argument("--report",default="production-health.json");a=p.parse_args()
    f=Path(a.report);d=json.loads(f.read_text());result=audit()
    d["checks"].extend(result["checks"]);d["metrics"]["sentinelCrypto"]=result["metrics"];d["issues"].extend(result["issues"])
    if result["status"]=="critical":d["status"]="critical"
    elif result["status"]=="degraded" and d["status"]!="critical":d["status"]="degraded"
    f.write_text(json.dumps(d,indent=2)+"\n")
    print(json.dumps(result,indent=2))
if __name__=="__main__":main()
