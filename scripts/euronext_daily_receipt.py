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

def evening_session(env,now):
    if (env.get("GITHUB_REF")!="refs/heads/main" or env.get("GITHUB_EVENT_NAME")!="schedule"
            or env.get("EURONEXT_CRON")!="37 18 * * 1-5"):
        raise ValueError("untrusted evening run")
    # Keep delayed invocations on the same local trading day in both CET and CEST.
    utc=now.astimezone(timezone.utc)
    return ((18,37)<=(utc.hour,utc.minute)<(22,0) and
            any(session_day(venue,utc.date()) for venue in ("Oslo","Amsterdam","Paris")))


def evening_check(queue,ids,client,inventory,now):
    from euronext_free_display import ExpiredDisplayCandidates,project,recover_display

    def stage_if_expired(quotes,markets):
        check_dates(quotes)
        try:
            project(quotes,markets,inventory,now)
        except ExpiredDisplayCandidates:
            groups,_,_=joined(queue,ids)
            result=recover_display(client,groups,inventory,now,stage_only=True)
            if result is None:raise
            return result
        return {"displayStatus":"previous_window_available","publicationAccepted":False,
                "currentDisplayRows":0}

    return inspect(queue,ids,latest_only=True,display=stage_if_expired)


def daily(stage):
    import boto3
    from botocore.config import Config
    p=argparse.ArgumentParser(description=__doc__)
    mode=p.add_mutually_exclusive_group()
    mode.add_argument("--evening-check",action="store_true")
    mode.add_argument("--retain-private",action="store_true")
    mode.add_argument("--retain-internal-daily",action="store_true")
    p.add_argument("--publish-free-current",action="store_true")
    args=p.parse_args()
    if args.evening_check:
        if not evening_session(os.environ,datetime.now(timezone.utc)):
            print("EURONEXT_EVENING outside_session")
            return
    if args.publish_free_current or args.evening_check:
        from euronext_free_display import approved
        approved(json.loads((ROOT/"scripts/euronext-free-display-policy.json").read_text()),os.environ)
        if args.publish_free_current and not args.retain_internal_daily:
            raise ValueError("use trusted daily path")
    if args.retain_private:
        from euronext_archive_preflight import check
        check("true",os.environ.get("STOCKWATCH_R2_RETENTION_APPROVED",""),os.environ.get("STOCKWATCH_EURONEXT_STAGE_RETENTION_APPROVED",""),os.environ.get("GITHUB_REF",""))
    if args.retain_internal_daily or args.evening_check:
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
    if args.evening_check:
        stage("evening_validation")
        now=datetime.now(timezone.utc)
        if not evening_session(os.environ,now):raise ValueError("evening window ended")
        evening_check(queue,ids,client,inventory,now)
        return
    retain=None
    if args.retain_private:
        from euronext_last_trade_r2 import archive_live
        retain=archive_live
    elif args.retain_internal_daily:
        retain=lambda quotes,markets:retain_internal(client,quotes,markets)
    process(queue,ids,retain,client,inventory,args.publish_free_current,stage)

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
        from euronext_free_display import ExpiredDisplayCandidates,recover_display
        now=datetime.now(timezone.utc)
        try:
            result=display_current_or_holiday_hold(client,quotes,markets,inventory,now,stage)
        except ExpiredDisplayCandidates:
            # The ordinary trusted publish path already verified the policy.
            # No recovery from malformed, disputed or unapproved inputs.
            if retain is None:raise
            groups,_,_=joined(queue,ids)
            restored=recover_display(client,groups,inventory,now)
            if restored is None:raise
            return restored
        from euronext_free_display import _pending_read,_pending_write
        if _pending_read(client):_pending_write(client,{})
        return result
    stage("acquisition")
    result=inspect(queue,ids,retain=store if retain else None,latest_only=True,display=display if publish else None)
    stage("observations")
    if not result["ephemeralDatedObservations"]:raise ValueError("no daily observations")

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
        if current == "display_validation":
            from euronext_free_display import ExpiredDisplayCandidates
            if type(exc) is ExpiredDisplayCandidates:
                reason = "all eligible trades expired; no current display publication"
        print("EURONEXT_DAILY_FAILED "+json.dumps({"stage":current,"reason":reason}),flush=True)
        raise SystemExit(1) from None

if __name__=="__main__":main()
