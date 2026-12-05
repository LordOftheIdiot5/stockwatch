"""H117: bounded official Eurostat national rent and residential permit history."""
import argparse
import hashlib
import itertools
import json
import math
import re
from datetime import datetime, timezone
from pathlib import Path
from urllib.parse import urlencode, urlparse
from urllib.request import Request, urlopen

COUNTRIES = set("AT BE BG CH CY CZ DE DK EE EL ES FI FR HR HU IE IS IT LI LT LU LV MT NL NO PL PT RO SE SI SK UK".split())
SOURCES = {
    "rents": ("prc_hicp_minr", {"freq":"M","unit":"I25","coicop18":"CP041"}, "monthly actual rental payments index, 2025=100; not market asking rent or absolute rent"),
    "permits": ("sts_cobp_q", {"freq":"Q","indic_bt":"BPRM_DW","cpa2_1":"CPA_F41001_X_410014","s_adj":"NSA","unit":"I21"}, "quarterly residential building permits (excluding residences for communities) for dwellings index, 2021=100, unadjusted; not completed dwellings")
}
TERMS = "https://ec.europa.eu/eurostat/help/copyright-notice"
BASE = "https://ec.europa.eu/eurostat/api/dissemination/statistics/1.0/data/"
MAX_BYTES = 8 * 1024 * 1024

def source_url(name):
    dataset, filters, _ = SOURCES[name]
    return BASE + dataset + "?" + urlencode([("lang","en"),("sinceTimePeriod","2010")] + list(filters.items()) + [("geo",g) for g in sorted(COUNTRIES)])

def normalize(name, payload):
    _, filters, scope = SOURCES[name]
    ids, sizes = payload["id"], payload["size"]
    if len(ids) != len(set(ids)) or set(ids) != set(filters) | {"geo","time"} or len(ids) != len(sizes):
        raise ValueError("unexpected dimensions")
    if any(type(n) is not int or n < 1 for n in sizes) or math.prod(sizes) > 50000:
        raise ValueError("dimension bounds")
    dimensions = payload["dimension"]
    categories = {}
    for d, n in zip(ids, sizes):
        cat = dimensions[d]["category"]
        idx = cat["index"]
        if isinstance(idx, list):
            codes = idx
        elif isinstance(idx, dict):
            if sorted(idx.values()) != list(range(n)):
                raise ValueError("category index")
            codes = sorted(idx, key=idx.get)
        else:
            raise ValueError("category index")
        if len(codes) != n or len(set(codes)) != n:
            raise ValueError("category size")
        categories[d] = codes
        if d in filters and codes != [filters[d]]:
            raise ValueError("filter mismatch")
    if not set(categories["geo"]) <= COUNTRIES:
        raise ValueError("geographic scope")
    # Verify semantic metadata, not just a code reused in another classification.
    measure = "coicop18" if name == "rents" else "indic_bt"
    label = dimensions[measure]["category"]["label"][filters[measure]].lower()
    if name == "rents" and not ("rental" in label and "housing" in label):
        raise ValueError("rent label mismatch")
    if name == "permits" and not ("permit" in label and "dwelling" in label):
        raise ValueError("permit label mismatch")
    period_pattern = r"20\d\d-(0[1-9]|1[0-2])" if name == "rents" else r"20\d\d-Q[1-4]"
    if any(not re.fullmatch(period_pattern,t) or t[:4] < "2010" for t in categories["time"]):
        raise ValueError("period scope")
    values, flags = payload["value"], payload.get("status", {})
    cells = math.prod(sizes)
    def validate_store(store):
        if isinstance(store, list):
            if len(store) != cells: raise ValueError("array size")
        elif isinstance(store, dict):
            if any(not k.isdigit() or str(int(k)) != k or int(k) >= cells for k in store):
                raise ValueError("cell offset")
        else: raise ValueError("cell store")
    validate_store(values)
    validate_store(flags)
    def get(store, i):
        return store[i] if isinstance(store, list) else store.get(str(i))
    groups = {}
    for i, coords in enumerate(itertools.product(*(categories[d] for d in ids))):
        cell = dict(zip(ids, coords))
        v = get(values, i)
        if v is None:
            continue
        if type(v) not in (int,float) or not math.isfinite(v) or v < 0 or (name == "rents" and v == 0):
            raise ValueError("invalid index")
        flag = get(flags, i)
        if flag is not None and not isinstance(flag,str):
            raise ValueError("invalid status")
        groups.setdefault(cell["geo"], []).append([cell["time"],v,flag or ""])
    if not groups:
        raise ValueError("no observations")
    return {"schemaVersion":1,"source":"Eurostat","dataset":SOURCES[name][0],"sourceUrl":source_url(name),"terms":TERMS,"scope":scope,"sourceUpdated":payload.get("updated"),"publication":"private_review_only","series":[{"geo":g,"observations":sorted(rows)} for g,rows in sorted(groups.items())],"observationCount":sum(map(len,groups.values())),"missingCells":cells-sum(map(len,groups.values())),"missingCountries":sorted(COUNTRIES-set(groups))}

def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("source",choices=SOURCES)
    name = parser.parse_args().source
    url = source_url(name)
    with urlopen(Request(url,headers={"Accept":"application/json","User-Agent":"Nordl public statistics research"}),timeout=90) as r:
        if r.status != 200 or urlparse(r.geturl()).hostname != "ec.europa.eu":
            raise ValueError("source response")
        raw = r.read(MAX_BYTES+1)
    if not 0 < len(raw) <= MAX_BYTES:
        raise ValueError("source size")
    result = normalize(name,json.loads(raw))
    result["sourceSha256"] = hashlib.sha256(raw).hexdigest()
    result["retrievedAt"] = datetime.now(timezone.utc).isoformat()
    encoded = (json.dumps(result,ensure_ascii=True,separators=(",",":"),allow_nan=False)+"\n").encode()
    Path("h117-"+name+"-source.json").write_bytes(raw)
    Path("h117-"+name+"-normalized.json").write_bytes(encoded)
    print("H117_RECEIPT "+json.dumps({"source":name,"rows":result["observationCount"],"countries":len(result["series"]),"missingCountries":result["missingCountries"],"sourceSha256":result["sourceSha256"],"snapshotSha256":hashlib.sha256(encoded).hexdigest(),"first":min(s["observations"][0][0] for s in result["series"]),"last":max(s["observations"][-1][0] for s in result["series"]),"sourceUpdated":result["sourceUpdated"]}),flush=True)

if __name__ == "__main__":
    main()
