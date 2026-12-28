"""Free current-only display from Aquis public EU regulatory transparency file.

Owner approved free use on 2026-12-02. MiFIR Art 13(2), ESMA Q&A 1553
(updated 2024-10-16) and Aquis public previous-day file scope. This is not a
subscriber feed agreement or authority to archive, export or charge for data.
"""
import argparse,json,os,re
from datetime import datetime,timezone,timedelta
from decimal import Decimal
from aquis_daily_recovery import ROOT,URL,EU_FILES,EU_SPLIT_MICS,CCY,targets,private_records,acquire,native_daily_candidates
from exchange_identity import valid_isin
from private_r2_archive import BUCKET,configuration
from price_freshness import session_day

# Reviewed venue exceptions only. Unknown calendars still exclude weekends.
VENUES={"XETR":"XETRA","XPAR":"Paris","XAMS":"Amsterdam","XBRU":"Brussels",
        "XLIS":"Lisbon","XDUB":"Irish",
        "XOSL":"Oslo","XCSE":"Copenhagen","XHEL":"Helsinki","XSTO":"Stockholm"}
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
        if not session_day(VENUES.get(mic),trade.date()):
            raise ValueError("trade on closed session")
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
class NoTradeEvidence(ValueError):
    def __init__(self,stats):
        super().__init__("definitions only; no verified trade date")
        self.stats=stats


MAX_BYTES=512*1024

def _unique_object(pairs):
    obj=dict(pairs)
    if len(obj)!=len(pairs):raise ValueError("duplicate snapshot key")
    return obj


def _verify_snapshot(doc):
    """Validate stored evidence at its own check time, never as a new quote."""
    try:
        if (not isinstance(doc,dict) or type(doc.get("schemaVersion")) is not int
                or not isinstance(doc.get("rows"),list) or not doc["rows"]):
            raise ValueError("invalid snapshot")
        checked=datetime.fromisoformat(doc["checkedAt"])
        raw=[];known={};pairs=set()
        for row in doc["rows"]:
            ident=row["listingId"]
            if (not isinstance(ident,str) or not ident.strip() or not valid_isin(row["isin"])
                    or row["mic"] not in CCY or row["officialClose"] is not False):
                raise ValueError("invalid snapshot identity")
            pair=(row["isin"],row["currency"])
            if pair in pairs:raise ValueError("ambiguous listing")
            pairs.add(pair)
            known[ident]={"mic":row["mic"]}
            raw.append(dict(row,kind="alternate_venue_last_continuous_trade"))
        if project(raw,known,checked)!=doc:
            raise ValueError("snapshot contract")
        return checked
    except (KeyError,TypeError,ArithmeticError,OverflowError,ValueError) as exc:
        raise ValueError("invalid current snapshot") from exc


def _advances(old,new):
    """Compare real observations. A later check alone cannot correct a price."""
    before={r["listingId"]:r for r in old["rows"]}
    after={r["listingId"]:r for r in new["rows"]}
    old_day=old["rows"][0]["date"]
    new_day=new["rows"][0]["date"]
    if new_day<old_day or (new_day==old_day and not before.keys()<=after.keys()):
        return False
    for lid in before.keys() & after.keys():
        a,b=before[lid],after[lid]
        if any(a[k]!=b[k] for k in ("mic","isin","currency")):
            return False
        trade=datetime.fromisoformat(b["tradeTime"])
        prior=datetime.fromisoformat(a["tradeTime"])
        if (trade<prior or datetime.fromisoformat(b["publicationTime"])<datetime.fromisoformat(a["publicationTime"])
                or (trade==prior and b!=a)):
            return False
    return True


def _write_guard(client,snapshot,partial):
    """One bounded read ties verification and replacement to the same version."""
    from botocore.exceptions import ClientError
    now=_verify_snapshot(snapshot)
    try:
        obj=client.get_object(Bucket=BUCKET,Key=KEY)
    except ClientError as exc:
        if (exc.response.get("ResponseMetadata",{}).get("HTTPStatusCode")==404
                and exc.response.get("Error",{}).get("Code")=="NoSuchKey"):
            return {"IfNoneMatch":"*"}
        raise
    stream=obj["Body"]
    try:raw=stream.read(MAX_BYTES+1)
    finally:stream.close()
    tag=obj.get("ETag")
    modified=obj.get("LastModified")
    if (not isinstance(raw,bytes) or not 0<len(raw)<=MAX_BYTES
            or type(obj.get("ContentLength")) is not int or len(raw)!=obj["ContentLength"]
            or not isinstance(tag,str) or not re.fullmatch(r'"[a-fA-F0-9]{32}"',tag)
            or not isinstance(modified,datetime) or modified.utcoffset() is None or modified>now):
        raise ValueError("unverified existing snapshot metadata")
    old=json.loads(raw.decode("utf-8"),object_pairs_hook=_unique_object)
    checked=_verify_snapshot(old)
    if checked>now or checked>modified+timedelta(seconds=1):
        raise ValueError("inconsistent snapshot time")
    if partial and now-modified<=timedelta(hours=24,seconds=1):
        return None
    if checked==now or not _advances(old,snapshot):
        return None
    return {"IfMatch":tag}


def publish(snapshot,env,*,partial=False):
    if env.get("GITHUB_REF")!="refs/heads/main" or env.get("GITHUB_EVENT_NAME") not in {"push","schedule","workflow_dispatch"} or env.get("STOCKWATCH_AQUIS_FREE_DISPLAY_DISABLED")=="true":raise ValueError("trusted current display only")
    import boto3
    from botocore.config import Config
    account=configuration(env,smoke_only=True)
    client=boto3.client("s3",endpoint_url=f"https://{account}.r2.cloudflarestorage.com",region_name="auto",aws_access_key_id=env["STOCKWATCH_R2_ACCESS_KEY_ID"],aws_secret_access_key=env["STOCKWATCH_R2_SECRET_ACCESS_KEY"],config=Config(signature_version="s3v4",connect_timeout=15,read_timeout=30,retries={"max_attempts":2}))
    raw=json.dumps(snapshot,separators=(",",":"),sort_keys=True,allow_nan=False).encode()
    if len(raw)>MAX_BYTES:raise ValueError("snapshot size")
    guard=_write_guard(client,snapshot,partial)
    if guard is None:return False
    client.put_object(Bucket=BUCKET,Key=KEY,Body=raw,ContentType="application/json",**guard)
    stream=client.get_object(Bucket=BUCKET,Key=KEY)["Body"]
    try: readback=stream.read(len(raw)+1)
    finally:stream.close()
    if readback!=raw:raise ValueError("readback")
    return True

def collect_splits(mapping,known,now,fetch=acquire):
    """Only a clean no-trade file can yield the Nordic anchor to another split."""
    rows=[];stats={};date=None;seen=set()
    for split,mics in EU_SPLIT_MICS.items():
        subset={key:r for key,r in mapping.items() if r["mic"] in mics}
        if not subset:continue
        try:
            raw=fetch(EU_FILES[split]);size=len(raw)
            try:
                quotes,summary=native_daily_candidates(raw,subset,known,now)
            except ValueError as exc:
                # Both signed parser versions have this exact, validated outcome.
                if str(exc)!="prior batch contains definitions only; no verified trade date":
                    raise
                stats[split]={"status":"definitions_only","definitions":getattr(exc,"count",None),"rows":0,"mapped":len(subset)}
                continue
            finally:
                del raw
            if split=="OTH":
                date=summary["tradeDate"]
                if date in NORDIC_CLOSED and (quotes or summary.get("nordicTradeReferences")):
                    raise ValueError("trade on closed Nordic session")
            elif date is not None and summary["tradeDate"]!=date:
                raise ValueError("split session mismatch")
            if not quotes and split!="OTH":
                raise ValueError("no verified split candidates")
            for r in quotes:
                key=(r["isin"],r["currency"])
                target=subset.get(key)
                if (not target or target["listingId"]!=r["listingId"] or target["mic"]!=r["mic"]
                        or r["date"]!=summary["tradeDate"]):
                    raise ValueError("split mapping or date mismatch")
            if len({r["listingId"] for r in quotes})!=len(quotes):
                raise ValueError("duplicate split listing")
            if any(r["listingId"] in seen or r["mic"] not in mics for r in quotes):raise ValueError("split identity conflict")
            if split=="OTH" and not quotes:
                if nordic_holiday_hold(summary,now):raise NordicHolidayHold(summary["tradeDate"])
                raise ValueError("Nordic source has no candidates")
            if date is None:date=summary["tradeDate"]
            seen.update(r["listingId"] for r in quotes);rows.extend(quotes)
            stats[split]={"status":"ok","bytes":size,"mapped":len(subset),"rows":len(quotes),"tradeDate":summary["tradeDate"],"missingBaseline":sum(not known[r["listingId"]].get("priceDate") for r in quotes)}
        except (ValueError,OSError,ArithmeticError) as exc:
            # Without a Nordic anchor there is no authority to prefer one
            # optional file over another if they disagree or cannot be checked.
            if split=="OTH" or stats.get("OTH",{}).get("status")!="ok":raise
            stats[split]={"status":"unavailable","errorType":type(exc).__name__,"mapped":len(subset)}
    if stats and all(s["status"]=="definitions_only" for s in stats.values()):
        raise NoTradeEvidence(stats)
    if not rows or "OTH" not in stats:raise ValueError("no split observations")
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
    except NoTradeEvidence as exc:
        print("AQUIS_SPLITS "+json.dumps(exc.stats,sort_keys=True),flush=True)
        print("::warning::Aquis supplied definitions only. No dated trades or new snapshot.",flush=True)
        print("AQUIS_CURRENT "+json.dumps({"status":"no_trade_evidence","eligible":0,"snapshotReadback":False,"publicationAccepted":False,"publicWebsiteReadback":False}),flush=True)
        return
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
    partial=(set(summary)!=set(EU_SPLIT_MICS) or any(s["status"]!="ok" for s in summary.values())
             or len(snapshot["rows"])!=len(rows))
    if partial:
        print("::warning::Aquis coverage is partial. Only independently dated observations qualify.",flush=True)
    if args.publish and not publish(snapshot,os.environ,partial=partial):
        print("AQUIS_CURRENT "+json.dumps({"status":"partial_preserved_previous" if partial else "preserved_previous","eligible":len(snapshot["rows"]),"snapshotReadback":False,"publicationAccepted":False,"publicWebsiteReadback":False}),flush=True)
        return
    print("AQUIS_CURRENT "+json.dumps({"rows":len(snapshot["rows"]),"additionalToInventory":sum(not known[r["listingId"]].get("priceDate") for r in snapshot["rows"]),"sourceDate":snapshot["rows"][0]["date"],"snapshotReadback":args.publish,"publicWebsiteReadback":False,"officialClose":False,"fullCorrectionLedgerVerified":False}))
if __name__=="__main__":main()
