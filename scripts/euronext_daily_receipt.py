"""Daily Euronext last-trade research using the existing verified reference receipt.
No repeated OpenFIGI/ESMA discovery; no public quote export.
Private daily derived retention uses an explicit narrow reviewed policy; broader archive controls are unchanged.
"""
import argparse,json,os
from datetime import date,datetime,timezone
from collections import Counter
from euronext_price_stage import inspect,stage_failure
from price_freshness import previous_session,session_day
from expanded_euronext_coverage import joined
from esef_bulk_fundamentals import read_reference,iso_day
from exchange_identity import valid_isin
from private_r2_archive import BUCKET,configuration,storage_configuration
from euronext_price_coverage import ROOT
RECEIPT_SHA="7bc75bf9146cef3d8b00bb28c354903a79724a027f4df58506df1db7523f3c3a"

def candidates_for_queue(queue,doc,today):
    age=(today-iso_day(doc["sourceDate"])).days
    if doc.get("group")!="euronext" or doc.get("source")!="ESMA FIRDS" or not 0<=age<=14:
        raise ValueError("reference scope or age")
    rows={r["id"]:r for r in queue["queues"]["euronext"]["records"]}
    if len(rows)!=len(queue["queues"]["euronext"]["records"]):
        raise ValueError("duplicate listing ID")
    out=[];seen=set()
    for c in doc["records"]:
        i=c["listingId"]
        if i in seen:raise ValueError("duplicate reference listing")
        seen.add(i)
        r=rows.get(i)
        if not r:continue
        # A reviewed current issuer/segment mapping supersedes an older
        # reference candidate. Never use the superseded candidate to price.
        if r.get("sourceIdentity") and r.get("isin") and r.get("registryMic")=="XOSL":
            if r.get("figi")!=c.get("figi"):raise ValueError("reviewed FIGI key conflict")
            continue
        if (r.get("mic")!=c.get("mic") or r.get("figi")!=c.get("figi")
            or not valid_isin(c.get("isin")) or c.get("status")!="exact_candidate_join"
            or c.get("reviewRequired") is not True or c.get("pricePublicationAllowed") is not False):
            raise ValueError("reference identity changed")
        if r.get("isin"):
            if r["isin"]!=c["isin"]:raise ValueError("reference ISIN conflict")
            continue
        out.append(c)
    joined(queue,out)
    return out

def internal_daily_policy(policy,env):
    required={"schemaVersion":1,"provider":"Euronext",
        "sourceUrl":"https://marketdata.euronext.com/data-reporting-service/trades-file",
        "termsReviewed":"2026-12-02","termsClauses":[1,5,6,7,8],
        "purpose":"internal_business_research","sourceWindow":"PREVIOUS_TRADING_DAY",
        "privateBucket":BUCKET,"maximumObservationsPerListingPerRun":1,
        "privateDerivedRetention":True,"rawFileRetention":False,"publicPriceDisplay":False,
        "paidAnalyticsDistribution":False,"commercialExport":False}
    if not isinstance(policy,dict) or any(type(policy.get(k)) is not type(v) or policy[k]!=v for k,v in required.items()):
        raise ValueError("internal daily policy scope")
    if env.get("GITHUB_REF")!="refs/heads/main" or env.get("GITHUB_EVENT_NAME") not in ("schedule","push","workflow_dispatch"):
        raise ValueError("internal daily retention requires trusted main run")
    if env.get("STOCKWATCH_EURONEXT_INTERNAL_DAILY_DISABLED")=="true":
        raise ValueError("internal daily retention disabled")
    return storage_configuration(env)

def retain_internal(client,quotes,markets):
    from euronext_last_trade_r2 import archive
    if len({q["listingId"] for q in quotes})!=len(quotes):
        raise ValueError("more than one daily observation per listing")
    return archive(client,quotes,markets)

VENUES={"XOSL":"Oslo","XOAS":"Oslo","MERK":"Oslo","XPAR":"Paris","XAMS":"Amsterdam",
        "XBRU":"Brussels","XDUB":"Irish","XLIS":"Lisbon","XMIL":"Milan"}

def check_dates(quotes):
    for q in quotes:
        if not session_day(VENUES[q["mic"]],date.fromisoformat(q["date"])):
            raise ValueError("closed source session")

def display_current_or_holiday_hold(client,quotes,markets,inventory,now,stage=None):
    from euronext_free_display import project,publish_current,ExpiredDisplayCandidates,daily_christmas_hold
    check_dates(quotes)
    try:snapshot=project(quotes,markets,inventory,now)
    except ExpiredDisplayCandidates as exc:
        # Preserve the approved holiday exception only for the latest
        # trading day per venue. An older missing open day is still an error.
        if not daily_christmas_hold(exc.dates,now) or any(
            previous_session(VENUES[q["mic"]],now.date()).isoformat()!=q["date"]
            for q in quotes):raise
        return {"displayStatus":"holiday_expired_no_publication","sourceDates":exc.dates,
                "displaySnapshotReadbackVerified":False,"currentDisplayRows":0,
                "publicWebsiteReadbackVerified":False,"publicationAccepted":False}
    if stage:stage("display_storage")
    return publish_current(client,snapshot)

def daily(stage):
    import boto3
    from botocore.config import Config
    p=argparse.ArgumentParser(description=__doc__)
    mode=p.add_mutually_exclusive_group()
    mode.add_argument("--retain-private",action="store_true")
    mode.add_argument("--retain-internal-daily",action="store_true")
    p.add_argument("--publish-free-current",action="store_true")
    args=p.parse_args()
    if args.publish_free_current:
        from euronext_free_display import approved,project,publish_current
        approved(json.loads((ROOT/"scripts/euronext-free-display-policy.json").read_text()),os.environ)
        if not args.retain_internal_daily:raise ValueError("use trusted daily path")
    if args.retain_private:
        from euronext_archive_preflight import check
        check("true",os.environ.get("STOCKWATCH_R2_RETENTION_APPROVED",""),os.environ.get("STOCKWATCH_EURONEXT_STAGE_RETENTION_APPROVED",""),os.environ.get("GITHUB_REF",""))
    if args.retain_internal_daily:
        policy=json.loads((ROOT/"scripts/euronext-internal-daily-policy.json").read_text())
        account=internal_daily_policy(policy,os.environ)
    else:
        account=configuration(os.environ,smoke_only=not args.retain_private)
    stage("storage_setup")
    client=boto3.client("s3",endpoint_url=f"https://{account}.r2.cloudflarestorage.com",region_name="auto",
        aws_access_key_id=os.environ["STOCKWATCH_R2_ACCESS_KEY_ID"],aws_secret_access_key=os.environ["STOCKWATCH_R2_SECRET_ACCESS_KEY"],
        config=Config(signature_version="s3v4",connect_timeout=15,read_timeout=45,retries={"max_attempts":2}))
    from euronext_reference_refresh import current_reference
    stage("reference_readback")
    doc=current_reference(client,RECEIPT_SHA,datetime.now(timezone.utc))
    stage("listing_inventory")
    queue=json.loads((ROOT/"data/price-source-queue-v1.json").read_text())
    from oslo_source_identities_n59c import load,daily_queue
    inventory=load(json.loads((ROOT/"data/listing-coverage-v1.json").read_text())["records"])
    queue=daily_queue(queue,inventory)
    stage("identity_join")
    ids=candidates_for_queue(queue,doc,datetime.now(timezone.utc).date())
    print("EURONEXT_DAILY_REFERENCE "+json.dumps({"referenceReadbackVerified":True,"newIdentityCandidates":len(ids),"sourceDate":doc["sourceDate"],"publicPublication":False}),flush=True)
    retain=None
    if args.retain_private:
        from euronext_last_trade_r2 import archive_live
        retain=archive_live
    elif args.retain_internal_daily:
        retain=lambda quotes,markets:retain_internal(client,quotes,markets)
    process(queue,ids,retain,client,inventory,args.publish_free_current,stage)

def oslo_status(now, monitor, *, retain, publish):
    """Report source age for PREVIOUS_TRADING_DAY independently of display rights.

    Counts describe dated observations, not coverage of any trading portfolio.
    Display readback is for the combined snapshot and grants no publication right.
    """
    from zoneinfo import ZoneInfo
    today = now.astimezone(ZoneInfo("Europe/Oslo")).date()
    expected = previous_session("Oslo", today)
    dates = monitor.get("dates")
    observed = {}
    source = "acquisition_unverified" if dates is None else "missing"
    if dates:
        try:
            for key, count in dates.items():
                day = date.fromisoformat(key)
                if (day.isoformat() != key or day >= today or not session_day("Oslo", day)
                        or type(count) is not int or count <= 0):
                    raise ValueError("invalid session")
                observed[key] = count
        except (TypeError, ValueError):
            source, observed = "invalid", {}
        else:
            source = ("mixed" if len(observed) > 1 else
                      "fresh" if expected.isoformat() in observed else "delayed")
    # Do not extrapolate the reviewed exchange calendar as weekdays forever.
    if not (date(2026,12,1) <= expected < today <= date(2027,1,31)):
        expected, source = None, "calendar_unverified"

    archive = monitor.get("archive", "not_attempted") if retain else "not_requested"
    display = monitor.get("display", "not_attempted") if publish else "not_requested"
    if source != "fresh":
        recovery = {"calendar_unverified":"review_calendar", "delayed":"await_fresh_session",
                    "mixed":"review_session_mix"}.get(source, "inspect_source")
    elif retain and archive != "verified":
        recovery = "inspect_retention"
    elif publish and display == "holiday_hold":
        recovery = "preserve_holiday_hold"
    elif publish and display != "snapshot_verified":
        recovery = "inspect_display"
    else:
        recovery = "none" if retain else "check_scheduled_receipt"
    return {"schema":1, "market":"OSL", "expectedSession":expected.isoformat() if expected else None,
            "observedDates":observed, "eligibleListings":monitor.get("eligible"),
            "source":source, "archive":archive, "display":display, "displayScope":"combined_snapshot",
            "dryRun":not (retain or publish), "recovery":recovery}


def process(queue,ids,retain,client,inventory,publish,stage):
    def store(quotes,markets):
        stage("source_sessions")
        check_dates(quotes)
        stage("private_storage")
        receipt=retain(quotes,markets)
        stage("private_readback")
        return receipt
    def display(quotes,markets):
        stage("display_validation")
        return display_current_or_holiday_hold(client,quotes,markets,inventory,datetime.now(timezone.utc),stage)
    stage("acquisition")
    monitor = {}
    started = datetime.now(timezone.utc)
    try:
        result=inspect(queue,ids,retain=store if retain else None,latest_only=True,
                       display=display if publish else None,monitor=monitor)
        stage("observations")
        if not result["ephemeralDatedObservations"]:raise ValueError("no daily observations")
    finally:
        # Also emit when storage or display fails. Preserve the original failure.
        report = oslo_status(started, monitor, retain=retain is not None, publish=publish)
        print("EURONEXT_OSLO_MONITOR "+json.dumps(report,sort_keys=True),flush=True)

def main():
    current="policy"
    def stage(value):
        nonlocal current
        current=value
    try:daily(stage)
    except Exception as exc:
        known={"closed source session","reference scope or age","duplicate listing ID","duplicate reference listing",
               "reviewed FIGI key conflict","reference identity changed","reference ISIN conflict",
               "no daily observations","market receipt count mismatch"}
        reason=str(exc) if type(exc) is ValueError and str(exc) in known else stage_failure(exc,"display")["reason"]
        print("EURONEXT_DAILY_FAILED "+json.dumps({"stage":current,"reason":reason}),flush=True)
        raise SystemExit(1) from None

if __name__=="__main__":main()
