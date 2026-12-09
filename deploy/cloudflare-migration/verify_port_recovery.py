"""Offline targeted recovery check for the approved first World Bank collection.
Never connects to Cloudflare; inputs are operator-downloaded exact-key bytes and D1 SELECT JSON.
Restores the single index row in a new in-memory SQLite database, not production.
"""
import argparse
import hashlib
import json
import math
import re
import sqlite3
from datetime import datetime, timezone
from pathlib import Path

DIGEST = "7871e73a8743f796247a7d51558cec2f29c2362d428d5b30960db632dbe3d1d3"
RECEIPT = "819ffecaa635046f693221d1b318e64eceb3b7f490479c73f3b5f9e5cf8d0507"
PREFIX = "official-statistics/v2/worldbank-port-traffic/"
DATASET = "worldbank-port-traffic"
SOURCE = "https://data.worldbank.org/indicator/IS.SHP.GOOD.TU"
LICENSE = "CC BY 4.0 — World Bank WDI / UNCTAD-origin indicator; attribution required"
TERMS = "https://www.worldbank.org/ext/en/legal/terms-conditions/datasets"
COLS = "content_sha object_key dataset byte_count observations series through_date first_indexed_check response_sha source_url license".split()
CODES = set("WLD CHN SGP USA NLD DEU NOR SWE DNK GBR JPN KOR IND ARE VNM".split())
SCHEMA = Path(__file__).with_name("port-throughput-d1-fixture.sql")

def require(ok, reason):
    if not ok:
        raise ValueError(reason)

def read(path, maximum):
    with Path(path).open("rb") as f:
        raw = f.read(maximum + 1)
    require(0 < len(raw) <= maximum, "input-size")
    return raw

def stamp(s):
    require(isinstance(s, str) and re.fullmatch(r"20\d\d-\d\d-\d\dT\d\d:\d\d:\d\d\.\d{3}Z", s), "utc-timestamp")
    return datetime.fromisoformat(s[:-1] + "+00:00")

def unique(pairs):
    out = {}
    for key, value in pairs:
        require(key not in out, "duplicate-json-key")
        out[key] = value
    return out

def decode(raw):
    return json.loads(raw.decode("utf-8-sig"), object_pairs_hook=unique, parse_constant=lambda x: (_ for _ in ()).throw(ValueError("nonfinite-json")))

def verify(claim_raw, object_raw, query_raw, snapshot, digest=DIGEST, receipt=RECEIPT):
    require(hashlib.sha256(object_raw).hexdigest() == digest, "content-digest")
    require(len(object_raw) == 9615, "content-size")
    claim, doc, query = map(decode, (claim_raw, object_raw, query_raw))
    require(set(claim) == {"schemaVersion","scope","contentSha256","archiveReceiptSha","claimedAt","expiresAt","publicPublication"}, "claim-fields")
    require(claim["schemaVersion"] == 1 and claim["scope"] == "single-port-version-attempt" and claim["contentSha256"] == digest and claim["archiveReceiptSha"] == receipt and claim["publicPublication"] is False, "claim-identity")
    start, expiry = stamp(claim["claimedAt"]), stamp(claim["expiresAt"])
    require(stamp("2026-12-09T02:17:00.000Z") <= start < stamp("2026-12-09T02:19:00.000Z") and expiry == stamp("2026-12-09T02:21:00.000Z"), "claim-window")
    require(isinstance(query,list) and len(query)==1 and query[0].get("success") is True, "d1-query")
    require(query[0].get("meta",{}).get("rows_written")==0 and query[0].get("meta",{}).get("changed_db") is False, "d1-read-only")
    rows=query[0].get("results")
    require(isinstance(rows,list) and len(rows)==1, "exact-version-row")
    row=rows[0]
    require(set(row)==set(COLS), "index-fields")
    expected={"content_sha":digest,"object_key":PREFIX+"objects/"+digest+".json","dataset":DATASET,"byte_count":9615,"observations":225,"series":15,"through_date":"2024-12-31","source_url":SOURCE,"license":LICENSE}
    require(all(row[k]==v for k,v in expected.items()), "index-identity")
    require(row["first_indexed_check"] == "2026-12-09T02:17:12.163Z" and start <= stamp(row["first_indexed_check"]) < expiry, "index-time")
    require(row["response_sha"] == "c5199484d4e04a00fb155680575eecb15f8568d30caaeab161e1c4bf8472a1cf", "response-digest")
    metadata={"schemaVersion":2,"dataset":DATASET,"provider":"World Bank WDI (source: UNCTAD)","indicator":"IS.SHP.GOOD.TU","sourceUrl":SOURCE,"license":LICENSE,"licenseUrl":TERMS,"unit":"TEU","frequency":"annual","isActualRate":False,"isBalticBenchmark":False}
    require(set(doc)==set(metadata)|{"series"} and all(doc[k]==v for k,v in metadata.items()), "dataset-contract")
    points={}
    seen=set()
    for s in doc["series"]:
        code=s["code"]
        require(set(s)=={"code","history"} and code in CODES and code not in seen, "series-identity")
        seen.add(code)
        prev=""
        for p in s["history"]:
            date,v=p["date"],p["value"]
            require(set(p)=={"date","value"} and re.fullmatch(r"20\d\d-12-31",date) and "2010-12-31"<=date<="2024-12-31" and date>prev, "point-date")
            require(type(v) in (int,float) and math.isfinite(v) and 0<v<=1e12, "point-value")
            points[(code,date)]=v
            prev=date
    prior={(s["countryCode"],p["date"]):p["value"] for s in snapshot["series"] for p in s["history"]}
    require(seen==CODES and len(points)==225 and points==prior, "historical-parity")
    # Independent SQLite reconstruction using the accepted, constrained table definition.
    db=sqlite3.connect(":memory:")
    try:
        db.executescript(SCHEMA.read_text(encoding="utf-8"))
        db.execute("INSERT INTO nordl_port_archive_versions_v2 ("+",".join(COLS)+") VALUES ("+",".join("?" for _ in COLS)+")", [row[k] for k in COLS])
        restored=db.execute("SELECT "+",".join(COLS)+" FROM nordl_port_archive_versions_v2 WHERE content_sha=?",(digest,)).fetchall()
        require(restored==[tuple(row[k] for k in COLS)], "restore-readback")
        require(db.execute("PRAGMA integrity_check").fetchone()==("ok",), "sqlite-integrity")
    finally:
        db.close()
    return {"scope":"independent-local-port-version-recovery","status":"verified","contentSha256":digest,"archiveReceiptSha":receipt,"claimSha256":hashlib.sha256(claim_raw).hexdigest(),"responseSha256":row["response_sha"],"bytes":len(object_raw),"observations":len(points),"series":len(seen),"restoredIndexRows":1,"productionWrites":0,"publicPublication":False,"fullArchiveRecoveryVerified":False}

def main():
    p=argparse.ArgumentParser(description=__doc__)
    for name in ("claim","object","index"):
        p.add_argument("--"+name,type=Path,required=True)
    a=p.parse_args()
    snapshot=decode(read(Path(__file__).resolve().parents[2]/"data/shipping-ports.json",131072))
    print(json.dumps(verify(read(a.claim,4096),read(a.object,1500000),read(a.index,65536),snapshot),sort_keys=True))

if __name__=="__main__":
    main()
