"""Read the existing Nasdaq collector's operational receipt, never quote data.
Do not reset, retry or modify KV. Only fixed diagnostic categories are logged.
"""
import json,re,subprocess
from datetime import datetime,timezone
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1]
STAGES={"navigation","report_list","report_control","download_event","download_stream"}
STATUS={"ok","corrected_version_trial","browser_error","browser_response_limit","browser_result_invalid","portal_unavailable","insufficient_reports","unexpected_navigation","ambiguous_report","unexpected_download","download_stream_unsupported","download_stream_unavailable","download_limit","csv_validation_failed","snapshot_write_failed"}
STATUS|={s+"_"+k for s in STAGES for k in ("timeout","type_error","unsupported","exception")}
REVISIONS={"browser-422-v2","navigation-timeout-v3","navigation-network-v4"}
def project(d):
    if not isinstance(d,dict):raise ValueError("receipt schema")
    status=d.get("status")
    if status not in STATUS and not (isinstance(status,str) and re.fullmatch(r"browser_http_[1-5]\d\d",status)):status="unrecognized"
    revision=d.get("revision")
    result={"status":status,"revision":revision if revision in REVISIONS else "unrecognized","paused":d.get("paused") is True}
    s=d.get("checkedAt")
    if isinstance(s,str) and len(s)<=40:
        try:
            t=datetime.fromisoformat(s.replace("Z","+00:00"))
            if t.tzinfo is not None:result["checkedAt"]=t.astimezone(timezone.utc).isoformat()
        except ValueError:pass
    if d.get("stage") in STAGES:result["stage"]=d["stage"]
    if d.get("errorKind") in {"timeout","unsupported","compile","exception","non_json"}:result["errorKind"]=d["errorKind"]
    for k,lo,hi in (("completed",0,5),("portalHttp",100,599),("browserErrorCode",0,999999),("elapsedMs",0,600000),("browserMs",0,600000)):
        v=d.get(k)
        if type(v) is int and lo<=v<=hi:result[k]=v
    return result
def main():
    cmd=["npx","--yes","wrangler@4.164.0","kv","key","get","cloud-collector-status","--binding","NASDAQ_CURRENT","--remote","--config","deploy/nasdaq-cloud/wrangler.toml"]
    try:r=subprocess.run(cmd,cwd=ROOT,capture_output=True,timeout=90,check=False)
    except (OSError,subprocess.TimeoutExpired):
        print("NASDAQ_PAUSE_DIAGNOSIS_UNAVAILABLE command_failure");raise SystemExit(1) from None
    if r.returncode or not 0<len(r.stdout)<=16384:
        print("NASDAQ_PAUSE_DIAGNOSIS_UNAVAILABLE kv_read_or_permission_failure");raise SystemExit(1)
    try:out=project(json.loads(r.stdout))
    except (ValueError,TypeError):
        print("NASDAQ_PAUSE_DIAGNOSIS_UNAVAILABLE invalid_receipt");raise SystemExit(1) from None
    print("NASDAQ_PAUSE_DIAGNOSIS "+json.dumps(out,sort_keys=True))
if __name__=="__main__":main()
