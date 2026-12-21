"""Renew the existing Euronext exact-identity reference; no public mapping export."""
import hashlib,json,os,re
from datetime import date,datetime,timezone
from listing_identity_batch import run,ROOT,eligible
from esef_bulk_fundamentals import read_reference,iso_day
from nasdaq_reference_rollout import get
from private_r2_archive import BUCKET,configuration
POINTER="listing-identity/v1/current/euronext.json"
KEY=re.compile(r"listing-identity/v1/receipts/([a-f0-9]{64})\.json")
def read_pointer(client):
    try:obj=client.get_object(Bucket=BUCKET,Key=POINTER)
    except Exception as exc:
        if getattr(exc,"response",{}).get("ResponseMetadata",{}).get("HTTPStatusCode")==404:return None
        raise
    body=obj["Body"]
    try:
        if not 0<obj["ContentLength"]<=4096:raise ValueError("pointer bound")
        raw=body.read(4097)
    finally:body.close()
    if len(raw)!=obj["ContentLength"]:raise ValueError("pointer size")
    p=json.loads(raw)
    if set(p)!={"schemaVersion","group","receiptKey","sourceDate","mappingObservedAt"} or p["schemaVersion"]!=1 or p["group"]!="euronext" or not KEY.fullmatch(p["receiptKey"]):raise ValueError("pointer scope")
    iso_day(p["sourceDate"]);stamp=datetime.fromisoformat(p["mappingObservedAt"])
    if stamp.tzinfo is None:raise ValueError("pointer time")
    return p
def current_reference(client,pinned,now):
    p=read_pointer(client)
    if p is None:return read_reference(client,"euronext",pinned)
    meta=json.loads(get(client,p["receiptKey"],KEY.fullmatch(p["receiptKey"]).group(1)))
    if meta.get("sourceDate")!=p["sourceDate"] or meta.get("mappingObservedAt")!=p["mappingObservedAt"]:raise ValueError("pointer/receipt mismatch")
    if not 0<=(now.date()-iso_day(p["sourceDate"])).days<=14 or datetime.fromisoformat(p["mappingObservedAt"])>now:raise ValueError("stale reference")
    return read_reference(client,"euronext",KEY.fullmatch(p["receiptKey"]).group(1))
# Public registry identifier only. Never copy a missing venue from another market.
AKVA = "registry:XOSL:BBG000QBN055"
# Oslo Børs 688789: https://newsweb.oslobors.no/message/688789
AKVA_END = date(2026, 12, 15)
AKVA_ISIN = "NO0003097503"


def retired(row, day):
    if day < AKVA_END or row["listingId"] != AKVA:
        return False
    if (row.get("isin"), row.get("mic"), row.get("figi"), row.get("currency")) != (
            AKVA_ISIN, "XOSL", AKVA.split(":")[-1], "NOK"):
        raise ValueError("review retired Oslo identity")
    return True


def comparison_baseline(client, prior, pinned):
    """Retain the reviewed identity across gaps, never as a fresh observation."""
    if any(row["listingId"] == AKVA for row in prior["records"]):
        return prior
    anchor = read_reference(client, "euronext", pinned)
    held = [row for row in anchor["records"] if row["listingId"] == AKVA]
    if len(held) != 1 or held[0]["mic"] != "XOSL":
        raise ValueError("reviewed comparison unavailable")
    return {**prior, "records": [*prior["records"], held[0]]}


def renewal_targets(queue, prior, day=None):
    day = day or datetime.now(timezone.utc).date()
    targets = eligible(queue, "euronext")
    rows = {r["id"]: r for r in queue["queues"]["euronext"]["records"]}
    for previous in prior["records"]:
        key = previous["listingId"]
        row = rows.get(key)
        ended = retired(previous, day)
        if ended and row is None:
            continue  # current queues exclude the retired listing
        if (not row or row.get("figi") != previous["figi"] or row.get("mic") != previous["mic"]
                or (row.get("isin") and row["isin"] != previous["isin"])):
            raise ValueError("review previous listing against current queue")
        if ended:
            targets.pop(key, None)  # old queue pending regeneration
            continue
        # A known ISIN leaves the discovery queue, but Cboe still needs a dated join.
        targets[key] = (previous["figi"], previous["mic"])
    return targets


def review(queue,prior,candidates,today,*,source_pairs=None):
    from euronext_daily_receipt import candidates_for_queue
    admitted=candidates_for_queue(queue,{"group":"euronext","source":"ESMA FIRDS","sourceDate":today.isoformat(),"records":candidates},today)
    targets = renewal_targets(queue, prior, today)
    fresh = {row["listingId"]: row for row in candidates}
    if set(fresh) - targets.keys():
        raise ValueError("unexpected identity outside renewal")
    held = ended = 0
    for old in prior["records"]:
        key = old["listingId"]
        if retired(old, today):
            if not source_pairs or (AKVA_ISIN, "XOSL") in source_pairs:
                raise ValueError("review retired Oslo share against source")
            ended += 1
            continue
        replacement = fresh.get(key)
        if (key == AKVA and old["mic"] == "XOSL" and replacement is None
                and source_pairs and (old["isin"], old["mic"]) not in source_pairs):
            # Only the reviewed source gap is allowed. Mapping failures,
            # ambiguous keys and changed identities must still block promotion.
            held += 1
            continue
        if not replacement or any(old.get(f) != replacement.get(f)
                                  for f in ("isin", "mic", "figi", "lei", "currency")):
            raise ValueError("reference regression or corporate action; review required")
    oslo = sum(row["mic"] == "XOSL" for row in candidates)
    if not oslo:
        raise ValueError("no Oslo candidates")
    return {"candidateRows": len(candidates), "missingQueueMatches": len(admitted),
            "osloCandidates": oslo, "priorCandidatesPreserved": len(prior["records"]) - held - ended,
            "retiredListings": ended,
            "sourceGapsHeldForReview": held, "publicPublication": False}


def promote(client,payload):
    old=read_pointer(client)
    if old and (iso_day(payload["sourceDate"]),datetime.fromisoformat(payload["mappingObservedAt"]))<(iso_day(old["sourceDate"]),datetime.fromisoformat(old["mappingObservedAt"])):raise ValueError("pointer regression")
    raw=json.dumps(payload,sort_keys=True,separators=(",",":")).encode()
    client.put_object(Bucket=BUCKET,Key=POINTER,Body=raw,ContentType="application/json")
    if get(client,POINTER,hashlib.sha256(raw).hexdigest())!=raw:raise ValueError("pointer readback")
def main():
    import boto3
    from botocore.config import Config
    from euronext_daily_receipt import RECEIPT_SHA
    trusted=os.environ.get("GITHUB_REF")=="refs/heads/main" and os.environ.get("GITHUB_EVENT_NAME") in {"push","schedule","workflow_dispatch"}
    account=configuration(os.environ,smoke_only=True)
    client=boto3.client("s3",endpoint_url=f"https://{account}.r2.cloudflarestorage.com",region_name="auto",aws_access_key_id=os.environ["STOCKWATCH_R2_ACCESS_KEY_ID"],aws_secret_access_key=os.environ["STOCKWATCH_R2_SECRET_ACCESS_KEY"],config=Config(signature_version="s3v4",connect_timeout=15,read_timeout=45,retries={"max_attempts":2}))
    now=datetime.now(timezone.utc)
    pointer=read_pointer(client)
    # Read prior evidence even if it is too old for daily quote collection;
    # freshness is checked on the new receipt before promotion.
    prior=read_reference(client,"euronext",KEY.fullmatch(pointer["receiptKey"]).group(1) if pointer else RECEIPT_SHA)
    prior = comparison_baseline(client, prior, RECEIPT_SHA)
    queue=json.loads((ROOT/"data/price-source-queue-v1.json").read_text())
    pairs = set()
    def validate(rows):
        return review(queue, prior, rows, now.date(), source_pairs=pairs)
    summary = run("euronext", retain_private=trusted, targets_override=renewal_targets(queue, prior, now.date()),
                  inspect_source_pairs=pairs.update, inspect_candidates=validate)
    if summary["downstreamProbe"]["sourceGapsHeldForReview"]:
        print("::warning::Reviewed venue gap withheld. Prior receipt retained for review.")
    if trusted:
        key=summary["receiptKey"];match=KEY.fullmatch(key)
        if not match or summary.get("readbackVerified") is not True:raise ValueError("receipt missing")
        meta=json.loads(get(client,key,match.group(1)))
        doc=read_reference(client,"euronext",match.group(1))
        if not 0<=(now.date()-iso_day(doc["sourceDate"])).days<=14 or doc["sourceDate"]!=summary["sourceDate"] or meta["candidateMatches"]!=summary["candidateMatches"]:raise ValueError("reference freshness")
        if validate(doc["records"]) != summary["downstreamProbe"]:
            raise ValueError("renewal readback differs")
        stamp=datetime.fromisoformat(meta["mappingObservedAt"])
        if stamp.tzinfo is None or stamp>datetime.now(timezone.utc):raise ValueError("receipt time")
        promote(client,{"schemaVersion":1,"group":"euronext","receiptKey":key,"sourceDate":doc["sourceDate"],"mappingObservedAt":meta["mappingObservedAt"]})
    print("EURONEXT_REFERENCE_REFRESH "+json.dumps({**summary["downstreamProbe"],"sourceDate":summary["sourceDate"],"pointerUpdated":trusted}),flush=True)
if __name__=="__main__":
    try:main()
    except Exception as exc:
        print("EURONEXT_REFERENCE_REFRESH_FAILED "+type(exc).__name__,flush=True)
        raise SystemExit(1) from None
