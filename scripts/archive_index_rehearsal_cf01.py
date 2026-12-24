"""Read the current private R2 receipt and rehearse indexing locally; never write cloud D1."""
import base64,hashlib,json,os,subprocess,sys
from datetime import datetime,timezone,timedelta
from pathlib import Path
from archive_run_receipt_cf01 import read_pointer,checked_pointer
from private_r2_archive import BUCKET
from lseg_current_n75 import storage_client
ROOT=Path(__file__).resolve().parents[1]

def read_current(client,now):
    pointer=read_pointer(client)
    if pointer is None:raise ValueError("archive pointer missing")
    stamp=checked_pointer(pointer)
    if not timedelta(0)<=now-stamp<=timedelta(days=3):raise ValueError("archive pointer stale or future")
    key=pointer["receiptKey"]
    body=client.get_object(Bucket=BUCKET,Key=key)["Body"]
    try:raw=body.read(65537)
    finally:body.close()
    if not 0<len(raw)<=65536 or hashlib.sha256(raw).hexdigest()!=key.rsplit("/",1)[1][:-5]:raise ValueError("receipt integrity")
    doc=json.loads(raw)
    if not isinstance(doc,dict) or doc.get("checkedAt")!=pointer["checkedAt"]:raise ValueError("receipt timestamp")
    return key,raw

def rehearse(key,raw):
    env=json.dumps({"key":key,"receipt":base64.b64encode(raw).decode("ascii")})
    proc=subprocess.run(["node",str(ROOT/"scripts/nordl-archive-index-rehearsal-cf01.mjs")],input=env,text=True,capture_output=True,timeout=30,check=False)
    if proc.returncode!=0 or len(proc.stdout)>4096:raise ValueError("local index rehearsal failed")
    out=json.loads(proc.stdout)
    if out.get("status")!="rehearsal_passed" or out.get("productionD1Written") is not False or out.get("replayVerified") is not True:raise ValueError("local index receipt")
    return out

def main():
    env=dict(os.environ)
    if env.get("GITHUB_REF")!="refs/heads/main" or env.get("GITHUB_EVENT_NAME") not in {"push","workflow_dispatch"}:raise ValueError("trusted main required")
    key,raw=read_current(storage_client(env),datetime.now(timezone.utc))
    print("CF01_LIVE_RECEIPT_REHEARSAL "+json.dumps(rehearse(key,raw),sort_keys=True),flush=True)

if __name__=="__main__":
    try:main()
    except Exception as exc:
        print("CF01_LIVE_RECEIPT_REHEARSAL_FAILED "+type(exc).__name__,flush=True)
        sys.exit(1)
