"""Marketstack end-of-day closes for listings no other source covers, in a free-plan rotation.

Marketstack bills every symbol in a request as one API request (free plan: 100 a month), so
pricing all targets every day is impossible for free. Each weekday this asks only for the
PER_RUN listings least recently visited (including unsuccessful attempts), merges them into one private
R2 object and reserves the month's local symbol budget before each provider request. Each listing is
refreshed roughly every 3-4 weeks; the Worker shows every close with its session date.
"""
import json
import math
import os
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path
from urllib.error import HTTPError
from urllib.parse import urlencode
from urllib.request import Request, build_opener, HTTPRedirectHandler

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
TARGETS = ROOT / "data" / "marketstack-targets-v1.json"
BASE = "https://api.marketstack.com/v2/eod/latest"
KEY = "marketstack-current/v1/latest.json"
USAGE_KEY = "marketstack-current/v1/request-budget.json"
SOURCE = "https://marketstack.com/"
PER_RUN = 4            # ~22 weekdays x 4 = 88 symbols a month
MONTHLY_CAP = 88       # leaves 12 of the free 100 for manual checks
FRESH_BAR_DAYS = 6     # a newly fetched bar must be recent
KEEP_DAYS = 40         # stored closes older than this are dropped
# Production run 47937487131 observed HTTP 429 on 2026-12-07.
# This rejection predates persistent guard metadata. Do not retry until reviewed.
INITIAL_REJECTION = {"checkedAt":"2026-12-07T22:46:25Z","reason":"http_429"}
REVIEW_ENV = "STOCKWATCH_MARKETSTACK_REVIEWED_AFTER"


class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, *args, **kwargs):
        return None


def load_targets(path=TARGETS):
    doc = json.loads(path.read_text(encoding="utf-8"))
    recs = doc.get("records")
    if doc.get("schemaVersion") != 1 or not isinstance(recs, list) or not 0 < len(recs) <= 100:
        raise ValueError("target file scope")
    ids, syms = set(), set()
    for r in recs:
        if not r.get("listingId") or not r.get("symbol") or r["listingId"] in ids or r["symbol"] in syms:
            raise ValueError("duplicate or empty target")
        ids.add(r["listingId"]); syms.add(r["symbol"])
    return recs


def choose(targets, stored_rows, n=PER_RUN, attempts=None):
    """Oldest effective visit first; unsuccessful requests also advance rotation."""
    last = {r["listingId"]: r["date"] for r in stored_rows}
    attempts=attempts or {}
    return sorted(targets,key=lambda t:(max(last.get(t["listingId"],""),attempts.get(t["listingId"],"")),t["listingId"]))[:n]


def checked_attempts(value,targets,now):
    """Accept the old ledger without attempts; bound and validate new metadata."""
    if not isinstance(value,dict) or len(value)>100:
        raise ValueError("attempt ledger schema")
    known={t["listingId"] for t in targets}
    result={}
    for ident,day in value.items():
        if not isinstance(ident,str) or not 0<len(ident)<=200 or not isinstance(day,str):
            raise ValueError("attempt ledger identity")
        parsed=datetime.strptime(day,"%Y-%m-%d").date()
        if parsed.isoformat()!=day or parsed>now.date():
            raise ValueError("attempt ledger date")
        if ident in known:
            result[ident]=day
    return result


def fetch(symbols, key):
    query = urlencode({"access_key": key, "symbols": ",".join(symbols), "limit": 100})
    req = Request(BASE + "?" + query, headers={"Accept": "application/json", "User-Agent": "StockwatchResearch/1.0"})
    with build_opener(NoRedirect()).open(req, timeout=40) as response:
        raw = response.read(2_000_001)
    if len(raw) > 2_000_000:
        raise ValueError("response_limit")
    return json.loads(raw)


def validate(payload, targets, now):
    """Return eligible rows; any provider error or unknown schema yields nothing."""
    if not isinstance(payload, dict) or "error" in payload or not isinstance(payload.get("data"), list):
        return []
    by_symbol = {t["symbol"]: t for t in targets}
    seen, rows = set(), []
    for r in payload["data"]:
        if not isinstance(r, dict):
            continue
        t = by_symbol.get(r.get("symbol"))
        if not t or t["symbol"] in seen:
            continue
        close = r.get("close")
        if type(close) not in (int, float) or not math.isfinite(close) or close <= 0 or close > 1e12:
            continue
        try:
            day = datetime.fromisoformat(str(r.get("date", "")).replace("Z", "+00:00")).date()
        except ValueError:
            continue
        if day > now.date() or (now.date() - day) > timedelta(days=FRESH_BAR_DAYS):
            continue
        cur = r.get("price_currency")
        seen.add(t["symbol"])
        rows.append({"listingId": t["listingId"], "symbol": t["symbol"], "mic": t["mic"], "date": day.isoformat(),
                     "close": format(close, ".10g"), "currency": cur if isinstance(cur, str) and len(cur) == 3 else None})
    return rows


def merge(stored_rows, new_rows, targets, now):
    """Latest close per target listing; drop unknown listings and closes older than KEEP_DAYS."""
    known = {t["listingId"]: t for t in targets}
    best = {}
    for r in list(stored_rows) + list(new_rows):
        t = known.get(r.get("listingId"))
        if not t or r.get("symbol") != t["symbol"]:
            continue
        try:
            day = datetime.fromisoformat(r["date"]).date()
        except (KeyError, TypeError, ValueError):
            continue
        if (now.date() - day) > timedelta(days=KEEP_DAYS) or day > now.date():
            continue
        if r["listingId"] not in best or r["date"] >= best[r["listingId"]]["date"]:
            best[r["listingId"]] = r
    return sorted(best.values(), key=lambda x: x["listingId"])


def usage_after(stored_usage, now, symbols):
    month = now.strftime("%Y-%m")
    used = stored_usage.get("symbols", 0) if isinstance(stored_usage, dict) and stored_usage.get("month") == month else 0
    return {"month": month, "symbols": int(used) + symbols}


def snapshot(rows, now, usage):
    if now.tzinfo is None or now.utcoffset() != timedelta(0):
        raise ValueError("UTC time required")
    return {"schemaVersion": 1, "source": "Marketstack", "sourceUrl": SOURCE, "scope": "eod_latest",
            "refresh": "rotation", "checkedAt": now.isoformat(), "usage": usage, "rows": rows}


def trusted(env):
    return env.get("GITHUB_REF") == "refs/heads/main" and env.get("GITHUB_EVENT_NAME") in {"push", "schedule", "workflow_dispatch"}


def read_stored(client):
    from private_r2_archive import BUCKET
    try:
        body = client.get_object(Bucket=BUCKET, Key=KEY)["Body"]
        try:
            raw = body.read(16385)
        finally:
            body.close()
        doc = json.loads(raw)
        return doc if isinstance(doc, dict) and isinstance(doc.get("rows"), list) else None
    except Exception:  # missing object or unreadable: start empty
        return None


def read_budget_object(client, key):
    """Missing is distinct from denied, malformed or oversized storage."""
    from private_r2_archive import BUCKET
    try:
        body=client.get_object(Bucket=BUCKET,Key=key)["Body"]
    except Exception as exc:
        if getattr(exc,"response",{}).get("ResponseMetadata",{}).get("HTTPStatusCode")==404:
            return None
        raise
    try: raw=body.read(16385)
    finally: body.close()
    if not 0<len(raw)<=16384:raise ValueError("budget object size")
    doc=json.loads(raw)
    if not isinstance(doc,dict):raise ValueError("budget object schema")
    return doc


def checked_usage(value,now):
    if not isinstance(value,dict) or not isinstance(value.get("month"),str) or type(value.get("symbols")) is not int:
        raise ValueError("usage schema")
    month=datetime.strptime(value["month"],"%Y-%m")
    if month.strftime("%Y-%m")!=value["month"] or value["month"]>now.strftime("%Y-%m") or not 0<=value["symbols"]<=MONTHLY_CAP:
        raise ValueError("usage scope")
    return usage_after(value,now,0)


def utc_stamp(value):
    if not isinstance(value,str) or len(value)!=20 or not value.endswith("Z"):
        raise ValueError("provider guard timestamp")
    parsed=datetime.strptime(value,"%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=timezone.utc)
    if parsed.strftime("%Y-%m-%dT%H:%M:%SZ")!=value:raise ValueError("provider guard timestamp")
    return parsed


def provider_guard(ledger,env,now):
    """No automatic retry after an explicit rejection, including month rollover."""
    rejection=dict(INITIAL_REJECTION)
    if ledger is not None and "providerPause" in ledger:
        candidate=ledger["providerPause"]
        if not isinstance(candidate,dict) or set(candidate)!={"checkedAt","reason"} or candidate["reason"] not in {"http_429","http_401","http_403","provider_error"}:
            raise ValueError("provider pause schema")
        stamp=utc_stamp(candidate["checkedAt"])
        if stamp>now:raise ValueError("future provider pause")
        if stamp>=utc_stamp(rejection["checkedAt"]):rejection=candidate
    reviewed=env.get(REVIEW_ENV,"").strip()
    if not reviewed:
        return rejection,False
    try:
        approved=utc_stamp(reviewed)
    except ValueError:
        return rejection,False
    return rejection,utc_stamp(rejection["checkedAt"])<approved<=now


def reserve_usage(client,usage,env,attempts=None,pause=None):
    """Reserve before contact, including failed/ambiguous provider calls.
    Existing workflow concurrency serializes scheduled/manual acquisition.
    This is not a distributed lock or a provider billing meter.
    """
    if not trusted(env):raise ValueError("trusted reservation only")
    from private_r2_archive import BUCKET
    doc={"schemaVersion":1,"source":"Marketstack","scope":"local_request_reservations","usage":usage}
    if attempts is not None:doc["lastAttemptDates"]=attempts
    if pause is not None:doc["providerPause"]=pause
    raw=json.dumps(doc,separators=(",",":"),sort_keys=True).encode()
    if not 0<len(raw)<=16384:raise ValueError("reservation size")
    client.put_object(Bucket=BUCKET,Key=USAGE_KEY,Body=raw,ContentType="application/json")
    body=client.get_object(Bucket=BUCKET,Key=USAGE_KEY)["Body"]
    try: check=body.read(len(raw)+1)
    finally: body.close()
    if check!=raw:raise ValueError("usage readback mismatch")


def publish(doc, env, client):
    if not trusted(env):
        raise ValueError("trusted publication only")
    if not doc["rows"]:
        raise ValueError("empty eligible snapshot; existing current object unchanged")
    from private_r2_archive import BUCKET
    raw = json.dumps(doc, separators=(",", ":"), sort_keys=True, allow_nan=False).encode()
    if not 0 < len(raw) <= 16384:
        raise ValueError("snapshot size")
    client.put_object(Bucket=BUCKET, Key=KEY, Body=raw, ContentType="application/json")
    body = client.get_object(Bucket=BUCKET, Key=KEY)["Body"]
    try:
        check = body.read(len(raw) + 1)
    finally:
        body.close()
    if check != raw:
        raise ValueError("readback mismatch")
    return {"rows": len(doc["rows"]), "snapshotReadback": True}


def run(env, client, get=fetch, now=None):
    key = env.get("STOCKWATCH_MARKETSTACK_API_KEY", "").strip()
    if not key:
        return {"status": "skipped_no_key"}
    if not trusted(env):
        return {"status": "skipped_untrusted_ref"}
    now = now or datetime.now(timezone.utc).replace(microsecond=0)
    targets = load_targets()
    stored = read_budget_object(client,KEY)
    ledger = read_budget_object(client,USAGE_KEY)
    zero={"month":now.strftime("%Y-%m"),"symbols":0}
    prior=zero
    attempts={}
    if stored is not None:
        if stored.get("schemaVersion")!=1 or stored.get("source")!="Marketstack" or not isinstance(stored.get("rows"),list) or len(stored["rows"])>100:
            raise ValueError("stored snapshot schema")
        prior=checked_usage(stored.get("usage"),now)
    if ledger is not None:
        if ledger.get("schemaVersion")!=1 or ledger.get("source")!="Marketstack" or ledger.get("scope")!="local_request_reservations":
            raise ValueError("reservation schema")
        reserved=checked_usage(ledger.get("usage"),now)
        prior={"month":zero["month"],"symbols":max(prior["symbols"],reserved["symbols"])}
        attempts=checked_attempts(ledger.get("lastAttemptDates",{}),targets,now)
    pause,approved=provider_guard(ledger,env,now)
    if not approved:
        return {"status":"skipped_provider_review","usage":prior,"providerPause":pause,"providerContacted":False}
    stored_rows=(stored or {}).get("rows",[])
    pick=choose(targets,stored_rows,attempts=attempts)
    usage=usage_after(prior,now,len(pick))
    if usage["symbols"]>MONTHLY_CAP:
        return {"status":"skipped_monthly_cap","usage":prior}
    # Count attempted symbols conservatively, even if a network failure or
    # empty response prevents publication. Never spend on failed R2 readback.
    for target in pick:attempts[target["listingId"]]=now.date().isoformat()
    reserve_usage(client,usage,env,attempts,pause)
    try:
        payload=get([t["symbol"] for t in pick],key)
    except HTTPError as e:
        if e.code in {401,403,429}:
            rejected={"checkedAt":now.strftime("%Y-%m-%dT%H:%M:%SZ"),"reason":f"http_{e.code}"}
            # A request failure must not leak its URL or body. Preserve reservation.
            reserve_usage(client,usage,env,attempts,rejected)
            return {"status":"skipped_provider_quota" if e.code==429 else "skipped_provider_denied","usage":usage,"providerPause":rejected}
        raise
    if isinstance(payload,dict) and "error" in payload:
        rejected={"checkedAt":now.strftime("%Y-%m-%dT%H:%M:%SZ"),"reason":"provider_error"}
        reserve_usage(client,usage,env,attempts,rejected)
        return {"status":"skipped_provider_error","usage":usage,"providerPause":rejected}
    fresh = validate(payload, pick, now)
    rows = merge(stored_rows, fresh, targets, now)
    if not rows:
        return {"status": "nothing_to_publish", "requested": len(pick), "usage": usage}
    result = publish(snapshot(rows, now, usage), env, client)
    return {"status": "published", "requested": len(pick), "fresh": len(fresh), **result, "usage": usage}


def readiness(env, client=None):
    """Metadata-only diagnostic: no provider request, quote output or write."""
    key_present=bool(env.get("STOCKWATCH_MARKETSTACK_API_KEY","").strip())
    result={"keyConfigured":key_present,"providerContacted":False,"storageWritten":False}
    if not trusted(env):
        return {**result,"status":"untrusted_ref"}
    if client is None:
        return {**result,"status":"storage_unavailable"}
    from private_r2_archive import BUCKET
    try:
        ledger=read_budget_object(client,USAGE_KEY)
        now=datetime.now(timezone.utc)
        if ledger is not None:
            if ledger.get("schemaVersion")!=1 or ledger.get("source")!="Marketstack" or ledger.get("scope")!="local_request_reservations":raise ValueError("reservation schema")
            local=checked_usage(ledger.get("usage"),now)
            result.update(localReservationMonth=local["month"],localReservedSymbols=local["symbols"])
        pause,approved=provider_guard(ledger,env,now)
        result.update(acquisitionAllowedAfterReview=approved,providerPause=pause)
    except Exception:
        return {**result,"status":"budget_invalid_or_unavailable"}
    try:
        body=client.get_object(Bucket=BUCKET,Key=KEY)["Body"]
        try: raw=body.read(16385)
        finally: body.close()
    except Exception as exc:
        response=getattr(exc,"response",{})
        code=response.get("ResponseMetadata",{}).get("HTTPStatusCode")
        return {**result,"status":"snapshot_missing" if code==404 else "storage_unavailable"}
    try:
        if not 0<len(raw)<=16384:raise ValueError("snapshot size")
        doc=json.loads(raw)
        if not isinstance(doc,dict) or doc.get("schemaVersion")!=1 or doc.get("source")!="Marketstack" or not isinstance(doc.get("rows"),list) or len(doc["rows"])>100:
            raise ValueError("snapshot schema")
        usage=doc.get("usage")
        if not isinstance(usage,dict) or type(usage.get("symbols")) is not int or not 0<=usage["symbols"]<=MONTHLY_CAP or not isinstance(usage.get("month"),str):
            raise ValueError("usage schema")
        month=datetime.strptime(usage["month"],"%Y-%m")
        if month.strftime("%Y-%m")!=usage["month"]:raise ValueError("usage month")
        checked=datetime.fromisoformat(doc["checkedAt"].replace("Z","+00:00"))
        if checked.tzinfo is None or checked>datetime.now(timezone.utc):raise ValueError("timestamp")
        return {**result,"status":"snapshot_available","rows":len(doc["rows"]),"checkedAt":checked.astimezone(timezone.utc).isoformat(),"usageMonth":usage["month"],"recordedSymbols":usage["symbols"]}
    except (ValueError,TypeError,KeyError,AttributeError,OverflowError):
        return {**result,"status":"snapshot_invalid"}


def main():
    env = dict(os.environ)
    client = None
    if sys.argv[1:]==["--readiness"]:
        if trusted(env):
            try:
                from lseg_current_n75 import storage_client
                client=storage_client(env)
            except Exception:
                pass
        result=readiness(env,client)
        print("MARKETSTACK_READINESS "+json.dumps(result),flush=True)
        return 1 if result["status"] in {"storage_unavailable","snapshot_invalid","untrusted_ref","budget_invalid_or_unavailable"} else 0
    if sys.argv[1:]:
        raise ValueError("unsupported invocation")
    if env.get("STOCKWATCH_MARKETSTACK_API_KEY") and trusted(env):
        from lseg_current_n75 import storage_client
        client = storage_client(env)
    print("MARKETSTACK_CURRENT " + json.dumps(run(env, client)))
    return 0


if __name__ == "__main__":
    try:
        sys.exit(main())
    except Exception as exc:
        # urllib exceptions may contain a request URL with the API key.
        kind=type(exc).__name__
        if kind not in {"HTTPError","URLError","TimeoutError","ValueError","ClientError","OSError","TypeError","KeyError","JSONDecodeError"}:kind="other"
        print("MARKETSTACK_FAILED "+json.dumps({"type":kind,"httpStatus":exc.code if isinstance(exc,HTTPError) else None}),flush=True)
        sys.exit(1)
