"""H120: validate and privately preserve the exact H112 OECD acquisition.
Public redistribution is not approved by this archive.
"""
import argparse, csv, hashlib, io, json, math, re
from collections import defaultdict, Counter
from pathlib import Path
from housing_affordability_h112 import COUNTRIES, MEASURES, review
RAW_SHA="14f1431a13ed8e0e2d8edb85f18d9d6f606a864c036f657bd6fcac3e04695c9c"
COMPACT_SHA="114b558ca393f5173e67dfb17be2df0b0f99371cca69e4f01905f6fb4e22bb01"
def sha(raw):return hashlib.sha256(raw).hexdigest()
def validate(root):
    source=(root/"h112-affordability-source.csv").read_bytes()
    compact=(root/"h112-affordability-compact.json").read_bytes()
    if not 0<len(source)<=8*1024*1024 or not 0<len(compact)<=8*1024*1024:raise ValueError("size")
    if sha(source)!=RAW_SHA:raise ValueError("source hash")
    # H112 wrote a literal backslash-n suffix; the receipt covers the JSON text only.
    payload=compact[:-2] if compact.endswith(b"\\n") else compact.rstrip(b"\n")
    if sha(payload)!=COMPACT_SHA:raise ValueError("compact hash")
    obj=json.loads(payload)
    rows,receipt=review(source)
    if len(rows)!=3400 or receipt["missingCells"]!=0 or receipt["first"]!="2010-Q1" or receipt["last"]!="2026-Q3":raise ValueError("coverage")
    groups=defaultdict(list);metadata=Counter()
    for r in rows:
        key=(r["REF_AREA"],r["MEASURE"])
        if r["STRUCTURE_ID"]!="OECD.ECO.MPD:DSD_AN_HOUSE_PRICES@DF_HOUSE_PRICES(1.0)" or r["BASE_PER"]!="2015" or r["UNIT_MULT"]!="0" or r["ADJUSTMENT"]!="S":raise ValueError("base, adjustment or structure mismatch")
        if r["Measure"]!={"HPI_YDH":"Price to income ratio","HPI_RPI":"Price to rent ratio"}[key[1]]:raise ValueError("measure label")
        groups[key].append([r["TIME_PERIOD"],float(r["OBS_VALUE"]),r["OBS_STATUS"],r["Observation status"]])
        metadata[(r["BASE_PER"],r["ADJUSTMENT"],r["UNIT_MULT"],r["OBS_STATUS"])]+=1
    if set(groups)!={(c,m) for c in COUNTRIES for m in MEASURES}:raise ValueError("series coverage")
    # Older compact collector used OBS_STATUS_LABEL although CSV calls it Observation status.
    expected=[[list(k),[[p,v,f,""] for p,v,f,l in sorted(vs)]] for k,vs in sorted(groups.items())]
    if obj["groups"]!=expected or obj["observationCount"]!=3400 or obj["sha256"]!=RAW_SHA or obj["publication"]!="private_review_only":raise ValueError("compact comparison")
    result={"schemaVersion":1,"source":"OECD Analytical house prices indicators","sourceUrl":obj["sourceUrl"],"terms":obj["terms"],"retrievedAt":obj["retrievedAt"],"sourceSha256":RAW_SHA,"base":"2015=100","adjustment":"seasonally adjusted, not calendar adjusted","unitMultiplier":0,"publication":"private_review_only","scope":"National ratios indexed to 2015; not absolute income multiples or yields","observationCount":3400,"groups":[[list(k),sorted(v)] for k,v in sorted(groups.items())]}
    normalized=(json.dumps(result,ensure_ascii=True,separators=(",",":"),allow_nan=False)+"\n").encode()
    print("H120_METADATA "+json.dumps({"rows":3400,"countries":26,"groups":52,"metadata":[[list(k),v] for k,v in sorted(metadata.items())],"normalizedSha256":sha(normalized)}),flush=True)
    return [("source",source,"text/csv"),("normalized",normalized,"application/json")]
def main():
    p=argparse.ArgumentParser();p.add_argument("root",type=Path);p.add_argument("--archive",action="store_true");a=p.parse_args()
    objects=validate(a.root)
    if not a.archive:return
    import os,boto3
    from botocore.config import Config
    from private_r2_archive import configuration
    from private_observation_archive import verified_put
    account=configuration(os.environ,smoke_only=True)
    client=boto3.client("s3",endpoint_url=f"https://{account}.r2.cloudflarestorage.com",region_name="auto",aws_access_key_id=os.environ["STOCKWATCH_R2_ACCESS_KEY_ID"],aws_secret_access_key=os.environ["STOCKWATCH_R2_SECRET_ACCESS_KEY"],config=Config(signature_version="s3v4",connect_timeout=15,read_timeout=60,retries={"max_attempts":3,"mode":"standard"}))
    for kind,raw,mime in objects:
        digest=sha(raw);key=f"official-statistics/v1/housing-affordability-h112/{kind}/{digest}."+("csv" if kind=="source" else "json")
        status=verified_put(client,raw,key,{"dataset":"housing-affordability-h112","artifactkind":kind,"publicpublication":"false"},mime)
        print("H120_ARCHIVE "+json.dumps({"kind":kind,"records":3400,"sha256":digest,"bytes":len(raw),"storageStatus":status,"readbackVerified":True,"publicPublication":False}),flush=True)
if __name__=="__main__":main()
