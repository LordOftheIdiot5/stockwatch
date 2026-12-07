"""Read-only account metadata preflight. No SQL, resource creation or raw inventory logs."""
import json,os,re,sys
from urllib.error import HTTPError,URLError
from urllib.request import Request,build_opener,HTTPRedirectHandler

PROPOSED="nordl-private-research-index"
MAX_BYTES=262144
class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self,*args,**kwargs):return None

def fetch(account,token):
    url=f"https://api.cloudflare.com/client/v4/accounts/{account}/d1/database?page=1&per_page=100"
    req=Request(url,headers={"Authorization":"Bearer "+token,"Accept":"application/json","User-Agent":"Nordl D1 metadata preflight"},method="GET")
    with build_opener(NoRedirect()).open(req,timeout=20) as response:
        if response.status!=200 or response.geturl()!=url:raise ValueError("response scope")
        raw=response.read(MAX_BYTES+1)
    if not 0<len(raw)<=MAX_BYTES:raise ValueError("response size")
    return json.loads(raw)

def classify(doc):
    if not isinstance(doc,dict) or doc.get("success") is not True or not isinstance(doc.get("result"),list) or len(doc["result"])>100:
        raise ValueError("inventory schema")
    rows=doc["result"];ids=set();names=set()
    for row in rows:
        if not isinstance(row,dict):raise ValueError("database schema")
        ident=row.get("uuid");name=row.get("name")
        if not isinstance(ident,str) or not re.fullmatch(r"[a-fA-F0-9]{8}(?:-[a-fA-F0-9]{4}){3}-[a-fA-F0-9]{12}",ident) or not isinstance(name,str) or not 0<len(name)<=128 or ident.lower() in ids or name in names:
            raise ValueError("database identity")
        ids.add(ident.lower());names.add(name)
    info=doc.get("result_info")
    # Do not claim a missing name from a truncated inventory.
    if not isinstance(info,dict) or info.get("page")!=1 or type(info.get("total_count")) is not int or info["total_count"]<len(rows) or info.get("count")!=len(rows):
        raise ValueError("pagination schema")
    complete=info["total_count"]==len(rows)
    present=PROPOSED in names
    return {"status":"inventory_verified" if complete else "inventory_partial","databaseCount":info["total_count"],"returnedCount":len(rows),"proposedTarget":"present" if present else "absent" if complete else "unknown","resourceCreated":False,"sqlExecuted":False,"accountUsageVerified":False}

def run(env,get=fetch):
    if env.get("GITHUB_REF")!="refs/heads/main" or env.get("GITHUB_EVENT_NAME") not in {"push","workflow_dispatch"}:
        return {"status":"untrusted_ref","resourceCreated":False,"sqlExecuted":False}
    account=env.get("CLOUDFLARE_ACCOUNT_ID","").strip()
    token=env.get("CLOUDFLARE_D1_READ_TOKEN","").strip() or env.get("CLOUDFLARE_API_TOKEN","").strip()
    if not re.fullmatch(r"[a-fA-F0-9]{32}",account) or not token:
        return {"status":"credentials_missing","resourceCreated":False,"sqlExecuted":False}
    try:return classify(get(account,token))
    except HTTPError as exc:
        status="permission_denied" if exc.code in (401,403) else "rate_limited" if exc.code==429 else "http_error"
        return {"status":status,"httpStatus":exc.code,"resourceCreated":False,"sqlExecuted":False}
    except (URLError,TimeoutError,OSError):
        return {"status":"transport_error","resourceCreated":False,"sqlExecuted":False}
    except (ValueError,TypeError,KeyError):
        return {"status":"invalid_inventory","resourceCreated":False,"sqlExecuted":False}

def main():
    out=run(dict(os.environ))
    print("CF01_D1_PLACEMENT "+json.dumps(out,sort_keys=True),flush=True)
    return 0 if out["status"] in {"inventory_verified","inventory_partial","permission_denied","credentials_missing"} else 1
if __name__=="__main__":sys.exit(main())
