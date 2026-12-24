"""Read only the existing private collector operational status; never price rows."""
import json
import os
import re
from datetime import datetime,timezone
from urllib.request import Request, urlopen
from urllib.error import HTTPError

KV="6950c351f37445bdb26ad854422a4573"
CATEGORIES={"ok","browser_error","browser_result_invalid","browser_response_limit",
    "csv_validation_failed","snapshot_write_failed","corrected_version_trial",
    "portal_unavailable","insufficient_reports","unexpected_navigation","ambiguous_report",
    "unexpected_download","download_stream_unsupported","download_stream_unavailable","download_limit"}
STAGES={"navigation","report_list","report_control","download_event","download_stream"}
NETWORK={"request_not_seen","request_pending","response_received","failed_dns","failed_connection",
    "failed_timeout","failed_tls","failed_blocked","failed_aborted","failed_other"}

def sanitize(doc):
    if not isinstance(doc,dict):raise ValueError("invalid status")
    result={}
    status=doc.get("status")
    if isinstance(status,str) and (status in CATEGORIES or re.fullmatch(r"browser_http_[1-5]\d\d",status)
        or any(status==s+"_"+k for s in STAGES for k in ("timeout","type_error","unsupported","exception"))):
        result["status"]=status
    else:result["status"]="unclassified"
    if type(doc.get("paused")) is bool:result["paused"]=doc["paused"]
    if doc.get("stage") in STAGES:result["stage"]=doc["stage"]
    if doc.get("errorKind") in ("timeout","unsupported","compile","exception","non_json"):
        result["errorKind"]=doc["errorKind"]
    for k in ("elapsedMs","browserMs","browserErrorCode","portalHttp","completed","targetCount","currentListings"):
        v=doc.get(k)
        if type(v) is int and 0<=v<=100000000:result[k]=v
    if doc.get("revision") in ("browser-422-v2","navigation-timeout-v3","navigation-network-v4"):result["revision"]=doc["revision"]
    if doc.get("network") in NETWORK:result["network"]=doc["network"]
    stamp=doc.get("checkedAt")
    if isinstance(stamp,str) and len(stamp)<=40:
        try:
            checked=datetime.fromisoformat(stamp.replace("Z","+00:00"))
            if checked.tzinfo is not None:result["checkedAt"]=checked.astimezone(timezone.utc).isoformat()
        except (ValueError,OverflowError):pass
    return result

def sanitize_connectivity(doc):
    if not isinstance(doc,dict) or doc.get("schemaVersion")!=1 or doc.get("scope")!="worker_http_connectivity_only" or doc.get("method")!="HEAD":raise ValueError("connectivity receipt schema")
    status=doc.get("status")
    if status not in {"started","http_reachable","redirect_not_followed","access_denied","rate_limited","http_unavailable","timeout","request_failed"}:raise ValueError("connectivity state")
    out={"status":status,"scope":"worker_http_connectivity_only"}
    for k in ("checkedAt","priorCheckedAt"):
        value=doc.get(k)
        if not isinstance(value,str) or len(value)>40:raise ValueError("connectivity timestamp")
        stamp=datetime.fromisoformat(value.replace("Z","+00:00"))
        if stamp.tzinfo is None:raise ValueError("connectivity timestamp")
        out[k]=stamp.astimezone(timezone.utc).isoformat()
    for k,lo,hi in (("httpStatus",100,599),("elapsedMs",0,600000)):
        v=doc.get(k)
        if type(v) is int and lo<=v<=hi:out[k]=v
    return out

def main():
    account=os.environ.get("CLOUDFLARE_ACCOUNT_ID","")
    token=os.environ.get("CLOUDFLARE_API_TOKEN","")
    if not re.fullmatch(r"[a-fA-F0-9]{32}",account) or not token:
        print("NASDAQ_DIAGNOSTIC credentials_unavailable")
        return 1
    url="https://api.cloudflare.com/client/v4/accounts/"+account+"/storage/kv/namespaces/"+KV+"/values/cloud-collector-status"
    try:
        # Never forward the bearer token through redirects.
        from urllib.request import build_opener, HTTPRedirectHandler
        class NoRedirect(HTTPRedirectHandler):
            def redirect_request(self,*args,**kwargs):return None
        with build_opener(NoRedirect()).open(Request(url,headers={"Authorization":"Bearer "+token}),timeout=20) as r:
            raw=r.read(16385)
            if len(raw)>16384:raise ValueError("status bound")
        print("NASDAQ_DIAGNOSTIC "+json.dumps(sanitize(json.loads(raw)),sort_keys=True))
        try:
            probe_url=url.rsplit("/",1)[0]+"/cloud-collector-connectivity-v1"
            with build_opener(NoRedirect()).open(Request(probe_url,headers={"Authorization":"Bearer "+token}),timeout=15) as p:
                probe=p.read(16385)
                if len(probe)>16384:raise ValueError("connectivity receipt bound")
            print("NASDAQ_CONNECTIVITY_DIAGNOSTIC "+json.dumps(sanitize_connectivity(json.loads(probe)),sort_keys=True))
        except HTTPError as e:
            print("NASDAQ_CONNECTIVITY_DIAGNOSTIC "+json.dumps({"status":"not_recorded" if e.code==404 else "read_unavailable","httpStatus":e.code}))
        except (OSError,ValueError,TypeError,OverflowError):
            print("NASDAQ_CONNECTIVITY_DIAGNOSTIC "+json.dumps({"status":"read_unavailable"}))
        return 0
    except HTTPError as e:
        print("NASDAQ_DIAGNOSTIC "+json.dumps({"httpStatus":e.code,"result":"read_unavailable"}))
        return 1
    except Exception as e:
        print("NASDAQ_DIAGNOSTIC "+json.dumps({"result":"read_failed","errorType":type(e).__name__}))
        return 1
if __name__=="__main__":raise SystemExit(main())
