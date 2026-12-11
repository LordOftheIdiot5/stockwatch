"""Read-only exact-origin verification of #542; no provider call or private body read."""
import hashlib,json,time
from pathlib import Path
from urllib.request import Request,build_opener,HTTPRedirectHandler
from urllib.error import HTTPError
class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self,*args,**kwargs):return None
opener=build_opener(NoRedirect())
base="https://stocks.nordl.dev/"
expected=json.loads("[[\"aviation-v2.html\",20568,\"f6ce0df15ae2848adab1c0f244773afe59017cbd2e7ef43d807f1a428ed64c46\"],[\"road-rail-v2.html\",9834,\"83a8f7d9a21c351874bf94bddc83e027ef141219f8acd90bea3ccc0cfa41d1c3\"],[\"medicine-v2.html\",8488,\"090ed3689428fce2d93a1ba1b3447a95ed7bf02db33cad52e5f186457226dfdf\"],[\"data/aviation-av01.json\",11885,\"13acdccbce40c7022e9415f93a6e63e5b38d7edf532f6824687b56053370640a\"],[\"data/ssb-transport-public-v1.json\",55167,\"69ccfad76420f2352e02f8b7ffd0a04256eded81d896475df6a95e4c945c8bc3\"],[\"data/medicine-public-v1.json\",15934,\"a43b9e9bedca50db85461ea9a45a317214a9a9454286bdd92da58370ec494c77\"],[\"data/sector-expansion-a0305.json\",47197,\"9e7faed68ff89f8c7230a966088852f5bdd7c23a37baf5fb4934d5f006be852c\"],[\"sw2/sector-public-v1.css\",5384,\"6ea07456720fee74c41caa818093c02bee8106b1d046b4df82b54d7c708348c5\"]]")
out=Path("visual-audit/a0308-origin-receipt.json")
out.parent.mkdir(parents=True,exist_ok=True)
receipt={"release":"2f3c47f11f2cdd69401413bc82fe159a3d2b0600","artifactId":16536264698,"method":"independent SHA256 from downloaded GitHub Pages TAR compared with fresh exact-origin identity-encoded response","files":[],"denials":[]}
def request(path,method="GET"):
    url=base+path+"?a0308_receipt="+str(time.time_ns())
    return url,Request(url,method=method,headers={"Cache-Control":"no-cache","Pragma":"no-cache","Accept-Encoding":"identity","User-Agent":"Nordl-Release-Verification/1.0"})
for path,size,digest in expected:
    row={"path":path,"expectedBytes":size,"expectedSHA256":digest,"match":False}
    try:
        url,req=request(path)
        with opener.open(req,timeout=15) as r:
            assert r.geturl()==url and r.status==200
            assert r.headers.get("Content-Encoding","identity")=="identity"
            body=r.read(size+1)
        row.update(actualBytes=len(body),actualSHA256=hashlib.sha256(body).hexdigest())
        row["match"]=len(body)==size and row["actualSHA256"]==digest
    except Exception as exc:row["error"]=type(exc).__name__
    receipt["files"].append(row)
for path in ["docs/NORDL-N04-ARCHIVE-CONTRACT.md","scripts/nordl-private-storage-v122.mjs","tests/test_nordl_runtime_v122.mjs","database/0001_core.sql","data/seen.json","data/gleif-isin-lei/index.json"]:
    for method in ["GET","HEAD"]:
        row={"path":path,"method":method,"match":False}
        try:
            url,req=request(path,method)
            with opener.open(req,timeout=15) as r:row["status"]=r.status
        except HTTPError as e:
            row["status"]=e.code;row["match"]=e.geturl()==url and e.code in (404,410);e.close()
        except Exception as exc:row["error"]=type(exc).__name__
        receipt["denials"].append(row)
out.write_text(json.dumps(receipt,indent=2)+"\n")
print(json.dumps(receipt,sort_keys=True),flush=True)
assert all(r["match"] for r in receipt["files"]+receipt["denials"]), "Origin discrepancy remains; inspect receipt"
