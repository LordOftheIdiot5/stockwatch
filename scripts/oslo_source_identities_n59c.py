"""Reviewed Oslo exchange reference overlay; stable legacy listing IDs retained."""
import json
from pathlib import Path
from exchange_identity import valid_isin
ROOT=Path(__file__).resolve().parents[1]
def project(rows,doc):
    if doc.get("schemaVersion")!=1 or not isinstance(doc.get("records"),list):raise ValueError("Oslo identity schema")
    by={r["id"]:r for r in rows}
    if len(by)!=len(rows):raise ValueError("duplicate inventory")
    overrides={};pairs={(r["isin"],r["mic"]):r["id"] for r in rows if r.get("isin") and r.get("mic")}
    for v in doc["records"]:
        i=v["listingId"];r=by.get(i)
        if not r or i in overrides or i!="registry:XOSL:"+v["registryFigi"] or r.get("figi")!=v["registryFigi"] or r.get("name")!=v["registryName"] or r.get("mic")!=v["registryMic"] or v["registryMic"]!="XOSL" or v["mic"] not in ("XOSL","MERK","XOAS") or not valid_isin(v["isin"]) or v["currency"]!="NOK" or not v["source"].startswith("https://live.euronext.com/") or v["identityStatus"]!="reviewed_exchange_issuer_match":raise ValueError("Oslo identity evidence mismatch")
        if r.get("isin") and r["isin"]!=v["isin"]:raise ValueError("existing ISIN conflict")
        pair=(v["isin"],v["mic"])
        if pair in pairs and pairs[pair]!=i:raise ValueError("duplicate exchange pair")
        pairs[pair]=i
        overrides[i]={**r,"mic":v["mic"],"isin":v["isin"],"sourceIdentity":v["source"],"registryMic":r["mic"]}
    return [overrides.get(r["id"],r) for r in rows]
def load(rows):
    return project(rows,json.loads((ROOT/"data/oslo-source-identities-n59c.json").read_text()))
def daily_queue(queue,rows):
    # Existing direct-file path supports XOSL only; do not pretend MERK/XOAS
    # are main-market securities. This is a collection projection, not the
    # public research denominator.
    reviewed={r["id"]:r for r in rows if r.get("sourceIdentity")}
    import copy
    out=copy.deepcopy(queue);g=out["queues"]["euronext"];records=[]
    for r in g["records"]:
        v=reviewed.get(r["id"])
        if v:
            if v["mic"]!="XOSL":continue
            r={**r,"isin":v["isin"],"identityStatus":"isin_and_mic","identityReadiness":"isinMic"}
        records.append(r)
    g["records"]=records;g["missing"]=len(records)
    return out
