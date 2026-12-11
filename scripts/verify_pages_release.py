"""Verify GitHub Pages serves this deployment's HTML, not a stale prior build."""
import argparse,hashlib,json,re,sys,time
from pathlib import Path
from urllib.parse import urlencode
from urllib.request import Request,urlopen,build_opener,HTTPRedirectHandler
from urllib.error import HTTPError
from esef_publication_hold import PATH as ESEF_PATH, expected_public_bytes
from build_public_pages_v122 import MANIFEST, public_paths

ROOT=Path(__file__).resolve().parents[1]
BASE="https://stocks.nordl.dev/"
def release_paths(root):
    return tuple(sorted(public_paths(root, json.loads(MANIFEST.read_text(encoding="utf-8")))))

PATHS=release_paths(ROOT)
EXCLUDED_PATHS=("docs/NORDL-N04-ARCHIVE-CONTRACT.md","scripts/nordl-private-storage-v122.mjs","tests/test_nordl_runtime_v122.mjs","database/0001_core.sql","data/seen.json","data/gleif-isin-lei/index.json")
TITLE=re.compile(rb"<title>(.*?)</title>",re.I|re.S)

def matched(local,remote):
    """Pages serves static files; compare bytes to catch stale code and cache."""
    return local==remote

class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self,req,fp,code,msg,headers,newurl):
        return None

def exclusion_status(base,path,attempt,*,opener=None):
    """Only direct not-found/gone is accepted. Never read private response bodies."""
    if base!=BASE or path not in EXCLUDED_PATHS:raise ValueError("Unexpected exclusion probe")
    opener=opener or build_opener(NoRedirect()).open
    url=base+path+"?"+urlencode({"deployment_check":str(attempt)+"-"+str(int(time.time()))})
    req=Request(url,headers={"Cache-Control":"no-cache","Pragma":"no-cache","User-Agent":"Stockwatch-Release-Verification/1.0"})
    try:
        with opener(req,timeout=15) as response:
            if response.geturl()!=url:raise ValueError("Unexpected exclusion redirect")
            return response.status
    except HTTPError as error:
        try:
            if error.geturl()!=url:raise ValueError("Unexpected exclusion redirect")
            return error.code
        finally:error.close()

def read_public_response(response, url, expected_size):
    """Do not truncate valid large assets; detect extra bytes without unbounded reads."""
    if response.geturl()!=url or response.status!=200:
        raise ValueError("Unexpected public release response")
    return response.read(expected_size+1)


def check(base=BASE,attempts=12,interval=10,fetch=None,probe=None):
    if base!=BASE:raise ValueError("Production origin must be exact")
    expected={p:expected_public_bytes(p,(ROOT/p).read_bytes()) for p in release_paths(ROOT)}
    if set(expected) & set(EXCLUDED_PATHS):raise ValueError("Excluded path in publication manifest")
    if fetch is None:
        opener=build_opener(NoRedirect()).open
        def fetch(path,attempt):
            url=base+path+"?"+urlencode({"deployment_check":str(attempt)+"-"+str(int(time.time()))})
            req=Request(url,headers={"Cache-Control":"no-cache","Pragma":"no-cache","User-Agent":"Stockwatch-Release-Verification/1.0"})
            with opener(req,timeout=15) as r:
                return read_public_response(r,url,len(expected[path]))
    if probe is None:probe=lambda path,n:exclusion_status(base,path,n)
    for n in range(1,attempts+1):
        statuses={}
        for path,blob in expected.items():
            try:
                actual=fetch(path,n)
                statuses[path]={"match":matched(blob,actual),"expectedSHA256":hashlib.sha256(blob).hexdigest()[:12],"actualSHA256":hashlib.sha256(actual).hexdigest()[:12]}
            except Exception as e:
                statuses[path]={"match":False,"error":type(e).__name__}
        for path in EXCLUDED_PATHS:
            try:
                status=probe(path,n)
                statuses[path]={"match":status in (404,410),"excluded":True,"status":status}
            except Exception as e:
                statuses[path]={"match":False,"excluded":True,"error":type(e).__name__}
        if all(v["match"] for v in statuses.values()):
            print(f"Stockwatch release verified: all {len(expected)} manifest public files exactly match deployed artifact; {len(EXCLUDED_PATHS)} excluded paths return 404/410",statuses,flush=True)
            return statuses
        print("Public deployment not consistent yet:",n,statuses,flush=True)
        if n<attempts:time.sleep(interval)
    raise RuntimeError("Public GitHub Pages files do not match this deployment; investigate Pages workflow/caching before claiming live")

if __name__=="__main__":
    p=argparse.ArgumentParser(description=__doc__);p.add_argument("--attempts",type=int,default=12);p.add_argument("--interval",type=int,default=10);a=p.parse_args()
    if a.attempts<1 or a.attempts>25 or a.interval<0 or a.interval>30:raise SystemExit("Invalid retry bound")
    check(attempts=a.attempts,interval=a.interval)
