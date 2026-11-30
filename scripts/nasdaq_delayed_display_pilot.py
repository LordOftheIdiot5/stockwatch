"""Nasdaq free delayed-display pilot. No production publication or trade archive.

Provider CSV schema/flags must be reviewed before mapping. Hosted probe emits
only bounded schema/coverage diagnostics, not trade records or prices.
"""
from __future__ import annotations
import argparse,csv,hashlib,io,json,re
from collections import Counter
from datetime import datetime,timezone,timedelta
from decimal import Decimal,InvalidOperation
from pathlib import Path
from nasdaq_private_csv_probe import FIELDS,inspect_csv,fetch_exact,MAX_BYTES,MAX_ROWS,key
from delayed_exchange import NAS_PORTALS,nasdaq_links

ROOT=Path(__file__).resolve().parents[1]
LABEL="Data Delayed 15 minutes"
MAX_AGE=timedelta(hours=48)
DELAY=timedelta(minutes=15)
MICS={"XSTO","XCSE","XHEL"}
ROLES={"trade_time","publication_time","instrument_id","price","quantity","currency","venue","trade_id","flags"}
def require(ok,msg):
    if not ok:raise ValueError(msg)

def load_targets(inventory,pilot):
    require(pilot.get("schemaVersion")==1 and pilot.get("publicPricesEnabled") is False,"Invalid pilot policy")
    require(isinstance(inventory.get("records"),list),"Missing listing inventory")
    listings={r["id"]:r for r in inventory["records"]}
    require(len(listings)==len(inventory["records"]),"Duplicate listing IDs")
    targets={}
    ids=set()
    for r in pilot["records"]:
        i=r["listingId"];pair=(r["isin"],r["mic"])
        current=listings.get(i)
        require(current and current["name"]==r["name"] and current["venue"]==r["venue"],"Pilot identity differs from inventory")
        require(re.fullmatch(r"[A-Z]{2}[A-Z0-9]{9}[0-9]",pair[0]) and pair[1] in MICS and re.fullmatch(r"[A-Z]{3}",r["currency"]),"Invalid pilot identity")
        require(r["source"].startswith("https://view.news.eu.nasdaq.com/") and r["feedIdentityVerified"] is False,"Source evidence or pilot state missing")
        require(pair not in targets and i not in ids,"Ambiguous target identity")
        require(not current.get("isin") or current["isin"]==pair[0],"ISIN conflict")
        require(not current.get("mic") or current["mic"]==pair[1],"MIC conflict")
        targets[pair]=r;ids.add(i)
    return targets

def stamp(value):
    require(isinstance(value,str) and "T" in value,"Expected explicit ISO timestamp")
    parsed=datetime.fromisoformat(value.replace("Z","+00:00"))
    require(parsed.tzinfo is not None,"Timezone required")
    return parsed.astimezone(timezone.utc)

def positive(value):
    require(isinstance(value,str) and len(value)<=30 and re.fullmatch(r"\d+(?:\.\d+)?",value),"Invalid decimal")
    number=Decimal(value)
    require(number.is_finite() and 0<number<=Decimal("1000000000000"),"Out of range")
    return number

def select_latest(rows,targets,now,eligible_flag_sets):
    """Select only from an explicitly reviewed normalized batch, not raw CSV.
    Unknown flags/corrections or conflicting IDs withhold the entire listing.
    Missing files or incomplete batches must never be treated as a full feed.
    """
    require(now.tzinfo is not None,"Timezone required")
    require(isinstance(eligible_flag_sets,(set,frozenset)) and bool(eligible_flag_sets) and all(isinstance(v,str) for v in eligible_flag_sets),"Reviewed flag policy required")
    chosen={};seen={};blocked=set();counts=Counter()
    for n,r in enumerate(rows,1):
        require(n<=MAX_ROWS,"Row limit")
        pair=(r.get("instrument_id"),r.get("venue"))
        if pair not in targets:counts["unmatched"]+=1;continue
        counts["matched"]+=1
        try:
            require(set(r)==ROLES,"Invalid normalized fields")
            require(r["currency"]==targets[pair]["currency"],"Currency mismatch")
            require(isinstance(r["flags"],str) and r["flags"] in eligible_flag_sets,"Unreviewed trade flags")
            trade=stamp(r["trade_time"]);pub=stamp(r["publication_time"])
            require(trade<=pub and trade<=now and now-pub>=DELAY and now-trade<=MAX_AGE,"Delay or age not eligible")
            positive(r["quantity"]);price=positive(r["price"])
            tid=r["trade_id"]
            require(isinstance(tid,str) and re.fullmatch(r"[A-Za-z0-9_.:-]{1,120}",tid),"Invalid trade identity")
            signature=(trade,pub,price,r["quantity"],r["flags"])
            unique=(pair,tid)
            if unique in seen:
                require(seen[unique]==signature,"Conflicting duplicate")
                counts["identical_duplicate"]+=1;continue
            seen[unique]=signature
            record=(trade,pub,price)
            prior=chosen.get(pair)
            if prior and record[:2]==prior[:2] and price!=prior[2]:
                raise ValueError("Ambiguous equal-time trade")
            if prior is None or record[:2]>prior[:2]:chosen[pair]=record
        except (ValueError,TypeError,KeyError,InvalidOperation,OverflowError):
            blocked.add(pair);counts["withheld_row"]+=1
    candidates=[]
    for pair,(trade,pub,price) in chosen.items():
        if pair in blocked:continue
        target=targets[pair]
        candidates.append({"listingId":target["listingId"],"currency":target["currency"],
            "price":format(price,"f"),"tradeTime":trade.isoformat(),"publicationTime":pub.isoformat(),
            "label":LABEL,"observationKind":"delayed_trade_not_official_close","publicApproved":False})
    return {"candidates":sorted(candidates,key=lambda x:x["listingId"]),"counts":dict(counts),
            "withheldListings":len(blocked),"publicPublication":False}

def inspect_sample(raw,targets):
    """Candidate schema discovery only. No raw fields or values in report."""
    report=inspect_csv(raw)
    sep={"comma":",","semicolon":";","tab":"\t"}[report["delimiter"]]
    reader=csv.reader(io.StringIO(raw.decode("utf-8-sig"),newline=""),delimiter=sep,strict=True)
    for _ in range(4):
        header=next(reader,None)
        if header is None:break
        roles=[FIELDS.get(key(v)) for v in header]
        if {"trade_time","instrument_id","price","quantity","venue"}.issubset(roles):break
    else:raise ValueError("No matching header")
    require(header is not None,"Missing header")
    report["headerSha256"]=hashlib.sha256(json.dumps(header,ensure_ascii=False,separators=(",",":")).encode()).hexdigest()
    report["missingRequiredRoles"]=sorted(ROLES-set(roles))
    found=set();count=Counter()
    for row in reader:
        if len(row)!=len(header):continue
        values={r:v for r,v in zip(roles,row) if r}
        pair=(values.get("instrument_id"),values.get("venue"))
        if pair not in targets:continue
        found.add(pair);count["matched_rows"]+=1
        if values.get("currency")==targets[pair]["currency"]:count["currency_matched"]+=1
        try:
            t=stamp(values["trade_time"]);p=stamp(values["publication_time"])
            if t<=p:count["ordered_timezone_timestamps"]+=1
        except (ValueError,KeyError,TypeError,OverflowError):pass
    return report|{"matchedPilotListings":len(found),"matchCounts":dict(count),"schemaAndFlagsReviewed":False}

def run(root=ROOT,fetch=fetch_exact):
    inventory=json.loads((root/"data/listing-coverage-v1.json").read_text(encoding="utf-8"))
    pilot=json.loads((root/"scripts/nasdaq_delayed_pilot_identities.json").read_text(encoding="utf-8"))
    targets=load_targets(inventory,pilot)
    relevant=[r for r in inventory["records"] if r["venue"] in ("Stockholm","Helsinki","Copenhagen")]
    summary={"status":"not_checked","targetMarketListings":len(relevant),
             "inventoryExactIsinMic":sum(bool(r.get("isin") and r.get("mic")) for r in relevant),
             "pilotIdentityCandidates":len(targets),"discoveredFiles":0,"publicPublication":False,"retentionEnabled":False}
    try:
        links=nasdaq_links(fetch(NAS_PORTALS["nordic"],MAX_BYTES),"nordic")
        summary["discoveredFiles"]=len(links)
        if not links:
            summary["status"]="no_advertised_files";return summary
        summary["sample"]=inspect_sample(fetch(links[-1],MAX_BYTES),targets)
        summary["status"]="candidate_schema_observed"
    except Exception as exc:
        summary["status"]="sample_not_validated";summary["errorType"]=type(exc).__name__
    return summary

if __name__=="__main__":
    p=argparse.ArgumentParser(description=__doc__);p.add_argument("--probe",required=True,action="store_true");p.parse_args()
    print("NASDAQ_DELAYED_PILOT "+json.dumps(run(),sort_keys=True))
