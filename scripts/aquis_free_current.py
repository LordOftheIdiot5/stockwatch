"""Free current-only display from Aquis public EU regulatory transparency file.

Owner approved free use on 2026-12-02. MiFIR Art 13(2), ESMA Q&A 1553
(updated 2024-10-16) and Aquis public previous-day file scope. This is not a
subscriber feed agreement or authority to archive, export or charge for data.
"""
import argparse,json,os,re
from datetime import datetime,timezone,timedelta
from decimal import Decimal
from aquis_daily_recovery import ROOT,URL,EU_FILES,EU_SPLIT_MICS,CCY,targets,private_records,acquire,native_daily_candidates
from private_r2_archive import BUCKET,configuration
KEY="aquis-current/v1/latest.json"
TERMS="https://www.aquis.eu/markets/statistics"
QA="https://www.esma.europa.eu/publications-data/questions-answers/1553"
SCOPE="free_public_delayed_current_only"
class ExpiredCandidates(ValueError):
    """A valid candidate batch exists, but none satisfies current display age."""
    def __init__(self,count,dates):
        super().__init__("no unexpired candidates")
        self.count=count
        self.dates=sorted(dates)

class NordicHolidayHold(ValueError):
    """Validated source batch dated on an officially closed Nordic session."""
    def __init__(self,source_date):
        super().__init__("Nordic market closed; no current publication")
        self.source_date=source_date

# Aquis mirrors listing-market holidays: https://www.aquis.eu/markets/market-information
# Nordic cash equities, December 2026 only:
# https://www.nasdaq.com/european-market-activity/trading-hours
# https://live.euronext.com/en/resources/trading-hours-holidays
NORDIC_CLOSED={"2026-12-24","2026-12-25","2026-12-31"}

def nordic_holiday_hold(summary,now):
    # Keep the existing Dec 24 batch window. A definition-only file, a
    # calendar date alone or a contradictory Nordic trade is not evidence.
    refs=summary.get("verifiedTradeReferences")
    return (now.utcoffset()==timedelta(0) and now.date().isoformat() in {"2026-12-25","2026-12-26","2026-12-27"}
            and summary.get("tradeDate")=="2026-12-24"
            and type(refs) is int and refs>0 and summary.get("candidateListings")==0
            and summary.get("madridHolidayWitnesses")==refs and not summary.get("unresolvedTradeReferences")
            and not summary.get("excludedTradeTypesOrVenues")
            and not any(summary.get(k,0) for k in ("invalidTimestamps","invalidPriceOrQuantity","invalidReferences",
                "conflictingTradeReferences","ambiguousLatestListings","blockedSecurityIds","nordicTradeReferences")))

def project(rows,known,now):
    if now.tzinfo is None or now.utcoffset()!=timedelta(0):raise ValueError("UTC required")
    out=[];seen=set();expired=0;dates=set()
    for r in rows:
        ident=r["listingId"];mic=r["mic"]
        if ident in seen or ident not in known or known[ident].get("mic")!=mic or CCY.get(mic)!=r["currency"] or r["executionMic"]!="AQEU" or r["kind"]!="alternate_venue_last_continuous_trade":raise ValueError("candidate identity")
        seen.add(ident)
        trade=datetime.fromisoformat(r["tradeTime"]);pub=datetime.fromisoformat(r["publicationTime"])
        if trade.tzinfo is None or pub.tzinfo is None or str(trade.date())!=r["date"] or trade.date()>=now.date():raise ValueError("source date")
        if trade.utcoffset()!=timedelta(0) or pub.utcoffset()!=timedelta(0):
            raise ValueError("UTC timestamps required")
        if r["date"]!=rows[0]["date"]:
            raise ValueError("mixed trade dates")
        if mic in EU_SPLIT_MICS["OTH"] and r["date"] in NORDIC_CLOSED:
            raise ValueError("trade on closed Nordic session")
        if not trade<=pub<=now-timedelta(minutes=15):raise ValueError("publication timing")
        p=str(Decimal(r["price"]))
        if not re.fullmatch(r"\d{1,12}(?:\.\d{1,5})?",p) or Decimal(p)<=0:raise ValueError("price")
        if now-trade>timedelta(hours=48):
            expired+=1;dates.add(r["date"]);continue
        out.append({"listingId":ident,"isin":r["isin"],"mic":mic,"executionMic":"AQEU","currency":r["currency"],"price":p,"date":r["date"],"tradeTime":trade.isoformat(),"publicationTime":pub.isoformat(),"kind":"observed_last_continuous_trade","officialClose":False})
    if not out:
        if expired and expired==len(seen):raise ExpiredCandidates(expired,dates)
        raise ValueError("no candidates")
    return {"schemaVersion":1,"source":"Aquis EU public post-trade transparency","sourceTerms":TERMS,"scope":SCOPE,"checkedAt":now.isoformat(),"rows":sorted(out,key=lambda r:r["listingId"])}
def weekend_gap(dates,now):
    """True when only the weekend made the batch older than the 48 h display rule.
    That is expected, not a source failure (same reasoning as #564 for Euronext):
    keep the receipt, publish nothing. Observed in the runs of 10-23 December: the
    file holds the previous trading day from late morning UTC, and still the one
    before it at 06:25. So Monday morning reads Thursday, Monday afternoon and
    Tuesday morning read Friday. Exchange holidays are not known here: they fail."""
    if now.weekday()>1 or not dates:return False
    monday=now.date()-timedelta(days=now.weekday())
    thursday,friday=[(monday-timedelta(days=n)).isoformat() for n in (4,3)]
    morning=now.hour<12
    if now.weekday()==0:allowed={thursday,friday} if morning else {friday}
    else:allowed={friday} if morning else set()
    return set(dates)<=allowed
def publish(snapshot,env):
    if env.get("GITHUB_REF")!="refs/heads/main" or env.get("GITHUB_EVENT_NAME") not in {"push","schedule","workflow_dispatch"} or env.get("STOCKWATCH_AQUIS_FREE_DISPLAY_DISABLED")=="true":raise ValueError("trusted current display only")
    import boto3
    from botocore.config import Config
    account=configuration(env,smoke_only=True)
    client=boto3.client("s3",endpoint_url=f"https://{account}.r2.cloudflarestorage.com",region_name="auto",aws_access_key_id=env["STOCKWATCH_R2_ACCESS_KEY_ID"],aws_secret_access_key=env["STOCKWATCH_R2_SECRET_ACCESS_KEY"],config=Config(signature_version="s3v4",connect_timeout=15,read_timeout=30,retries={"max_attempts":2}))
    raw=json.dumps(snapshot,separators=(",",":"),sort_keys=True,allow_nan=False).encode()
    if len(raw)>512*1024:raise ValueError("snapshot size")
    client.put_object(Bucket=BUCKET,Key=KEY,Body=raw,ContentType="application/json")
    stream=client.get_object(Bucket=BUCKET,Key=KEY)["Body"]
    try: readback=stream.read(len(raw)+1)
    finally:stream.close()
    if readback!=raw:raise ValueError("readback")

def collect_splits(mapping,known,now,fetch=acquire):
    """Keep the original Nordic path mandatory; other EU splits are additive."""
    rows=[];stats={};date=None;seen=set()
    for split,mics in EU_SPLIT_MICS.items():
        subset={key:r for key,r in mapping.items() if r["mic"] in mics}
        if not subset:continue
        try:
            raw=fetch(EU_FILES[split]);size=len(raw)
            quotes,summary=native_daily_candidates(raw,subset,known,now)
            if split=="OTH":
                date=summary["tradeDate"]
                if date in NORDIC_CLOSED and (quotes or summary.get("nordicTradeReferences")):
                    raise ValueError("trade on closed Nordic session")
            elif summary["tradeDate"]!=date:raise ValueError("split session mismatch")
            if any(r["listingId"] in seen or r["mic"] not in mics for r in quotes):raise ValueError("split identity conflict")
            if split=="OTH" and not quotes:
                if nordic_holiday_hold(summary,now):raise NordicHolidayHold(summary["tradeDate"])
                raise ValueError("Nordic source has no candidates")
            seen.update(r["listingId"] for r in quotes);rows.extend(quotes)
            stats[split]={"status":"ok","bytes":size,"mapped":len(subset),"rows":len(quotes),"tradeDate":summary["tradeDate"],"missingBaseline":sum(not known[r["listingId"]].get("priceDate") for r in quotes)}
        except (ValueError,OSError,ArithmeticError) as exc:
            if split=="OTH":raise
            stats[split]={"status":"unavailable","errorType":type(exc).__name__,"mapped":len(subset)}
    if not rows:raise ValueError("no split observations")
    return rows,stats

def main():
    p=argparse.ArgumentParser();mode=p.add_mutually_exclusive_group();mode.add_argument("--publish",action="store_true");mode.add_argument("--review-only",action="store_true",help="Validate actual source without treating an expired batch as live publication acceptance");args=p.parse_args()
    now=datetime.now(timezone.utc)
    inv=json.loads((ROOT/"data/listing-coverage-v1.json").read_text())["records"]
    from oslo_source_identities_n59c import load
    inv=load(inv)
    fixed=json.loads((ROOT/"scripts/nasdaq_official_csv_targets.json").read_text())["records"]
    mapping,known=targets(inv,fixed,private_records(now))
    try:rows,summary=collect_splits(mapping,known,now)
    except NordicHolidayHold as exc:
        print("AQUIS_CURRENT "+json.dumps({"status":"market_closed_no_publication","sourceDate":exc.source_date,"eligible":0,"snapshotReadback":False,"publicationAccepted":False,"publicWebsiteReadback":False}),flush=True)
        return
    print("AQUIS_SPLITS "+json.dumps(summary,sort_keys=True),flush=True)
    try:snapshot=project(rows,known,now)
    except ExpiredCandidates as exc:
        gap=weekend_gap(exc.dates,now)
        print("AQUIS_CURRENT "+json.dumps({"status":"expired_source_batch","candidateListings":exc.count,"sourceDates":exc.dates,"eligible":0,"snapshotReadback":False,"publicWebsiteReadback":False,"publicationAccepted":False,"maximumTradeAgeHours":48,"reviewOnly":args.review_only,"weekendGap":gap}),flush=True)
        if args.review_only or gap:return
        raise
    if args.publish:publish(snapshot,os.environ)
    print("AQUIS_CURRENT "+json.dumps({"rows":len(snapshot["rows"]),"additionalToInventory":sum(not known[r["listingId"]].get("priceDate") for r in snapshot["rows"]),"sourceDate":snapshot["rows"][0]["date"],"snapshotReadback":args.publish,"publicWebsiteReadback":False,"officialClose":False,"fullCorrectionLedgerVerified":False}))
if __name__=="__main__":main()
