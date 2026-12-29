"""Current-only Euronext display projection. Never read or expose historical archives.

The published delayed trade-file terms (clauses 1, 5–8) permit free use and
set conditions on distribution. This policy is limited to the owner-stated
free non-commercial site; a fee or commercial benefit requires a new review.
"""
import json,os,re
from datetime import datetime,timezone,timedelta,date
from decimal import Decimal
from zoneinfo import ZoneInfo
from euronext_last_trade_r2 import checked,CLASSIFICATION,TERMS
from private_r2_archive import BUCKET
from private_trade_bars import ZONES,ts
KEY="euronext-current/v1/latest.json"
CURRENCY={"XOSL":"NOK","MERK":"NOK","XOAS":"NOK","XPAR":"EUR","XAMS":"EUR","XBRU":"EUR","XLIS":"EUR","XDUB":"EUR","XMIL":"EUR"}
def approved(policy,env):
    required={"schemaVersion":1,"source":"Euronext","termsUrl":TERMS,
        "reviewedDate":"2026-12-02","purpose":"free_noncommercial_current_display",
        "publicDisplay":True,"paidAccess":False,"commercialBenefit":False,
        "historicalPublication":False,"rawRedistribution":False,"apiExport":False,
        "maximumTradeAgeHours":48,"maximumSnapshotAgeHours":24}
    if not isinstance(policy,dict) or any(type(policy.get(k)) is not type(v) or policy[k]!=v for k,v in required.items()):
        raise ValueError("current-display policy scope")
    if env.get("GITHUB_REF")!="refs/heads/main" or env.get("GITHUB_EVENT_NAME") not in {"schedule","push","workflow_dispatch"}:
        raise ValueError("current display requires trusted main")
    if env.get("STOCKWATCH_EURONEXT_FREE_DISPLAY_DISABLED")=="true":
        raise ValueError("current display disabled")
    return True
class ExpiredDisplayCandidates(ValueError):
    """Every candidate passed scope/identity/timing/price; only age excluded it."""
    def __init__(self,dates):
        super().__init__("no eligible current display observations")
        self.dates=sorted(dates)

class _ReviewedOsloDates(tuple):
    """Dates for the entire reviewed Oslo inventory, without prices or IDs."""

def christmas_hold(dates,now):
    """Read-only Oslo identity workflow. Expired observations remain ineligible."""
    from price_freshness import previous_session,session_day
    if not isinstance(dates,_ReviewedOsloDates) or not dates or now.utcoffset() is None:
        return False
    today=now.astimezone(ZoneInfo("Europe/Oslo")).date()
    # Only the reviewed year-end calendar. Reject mixed days, ordinary weekends
    # and a stale batch once another trading session intervenes.
    if not date(2026,12,1)<=today<=date(2027,1,31):
        return False
    prior=previous_session("Oslo",today)
    if set(dates)!={prior.isoformat()}:
        return False
    return any(day.weekday()<5 and not session_day("Oslo",day)
               for day in (prior+timedelta(days=n) for n in range(1,(today-prior).days)))

def daily_christmas_hold(dates,now):
    # Official Euronext 2026 business-day calendar: 24 Dec half day
    # or closed by venue; 25 Dec all closed; 26?27 weekend.
    # Never accept older batches or extend the 48 h display age.
    return (now.date().isoformat() in {"2026-12-25","2026-12-26","2026-12-27"}
            and bool(dates) and set(dates)<={"2026-12-23","2026-12-24"})

def project(quotes,markets,inventory,now):
    checked(quotes,markets)
    records={r["id"]:r for r in inventory}
    if len(records)!=len(inventory):raise ValueError("duplicate inventory")
    out=[]; seen=set(); expired=[]
    for q in quotes:
        ident=q["listingId"]; mic=q["mic"]
        if ident in seen:raise ValueError("duplicate latest quote")
        seen.add(ident)
        r=records.get(ident)
        if not r or r.get("mic")!=mic or CURRENCY.get(mic)!=q["currency"]:continue
        trade=ts(q["lastTradeAt"]);pub=ts(q["lastPublicationAt"])
        local=trade.astimezone(ZoneInfo(ZONES[mic])).date()
        if str(local)!=q["date"] or local>=now.astimezone(ZoneInfo(ZONES[mic])).date():continue
        if not trade<=pub<=now-timedelta(minutes=15):continue
        price=str(Decimal(q["lastTradePrice"]))
        if not re.fullmatch(r"\d{1,12}(?:\.\d{1,12})?",price) or Decimal(price)<=0:raise ValueError("price")
        if now-trade>timedelta(hours=48):
            expired.append(q["date"]);continue
        out.append({"listingId":ident,"mic":mic,"currency":q["currency"],"price":price,
            "date":q["date"],"tradeTime":trade.isoformat(),"publicationTime":pub.isoformat(),
            "kind":CLASSIFICATION,"officialClose":False})
    if not out:
        if expired and len(expired)==len(quotes):
            error=ExpiredDisplayCandidates(expired)
            # Only a complete, one-to-one Oslo overlay can support the separate
            # identity check. An incomplete feed still fails the display check.
            reviewed={r["id"] for r in inventory if r.get("sourceIdentity")}
            if (len(markets)==1 and markets[0]["market"]=="OSL"
                    and markets[0]["eligibleListings"]==len(reviewed)
                    and seen==reviewed and all(q["mic"] in {"XOSL","MERK","XOAS"} for q in quotes)):
                error.dates=_ReviewedOsloDates(error.dates)
            raise error
        raise ValueError("no eligible current display observations")
    return {"schemaVersion":1,"source":"Euronext","sourceTerms":TERMS,
        "scope":"free_noncommercial_current_display","checkedAt":now.isoformat(),
        "maxTradeAgeHours":48,"maxSnapshotAgeHours":24,
        "rows":sorted(out,key=lambda r:r["listingId"])}
def publish_current(client,snapshot):
    """Replace only the designated current object. No raw files or Git history."""
    raw=json.dumps(snapshot,separators=(",",":"),sort_keys=True,allow_nan=False).encode()
    if not 0<len(raw)<=512*1024:raise ValueError("snapshot size")
    client.put_object(Bucket=BUCKET,Key=KEY,Body=raw,ContentType="application/json")
    body=client.get_object(Bucket=BUCKET,Key=KEY)["Body"]
    try: readback=body.read(len(raw)+1)
    finally:body.close()
    if readback!=raw:raise ValueError("current snapshot readback")
    return {"displaySnapshotReadbackVerified":True,"currentDisplayRows":len(snapshot["rows"]),
        "publicWebsiteReadbackVerified":False}


# One overwrite-only private staging slot. Never feed the research archive,
# return intraday rows, or publish data with a fabricated as-of date.
PENDING_KEY="euronext-current/v1/pending-close.json"
def _scope_digest(groups):
    import hashlib
    pairs=[]
    for market,group in groups.items():
        if market not in {"OSL","AMS","PAR"}:continue
        for (isin,mic),ids in group.items():
            if len(ids)!=1:raise ValueError("ambiguous recovery identity")
            pairs.append([market,isin,mic,ids[0]])
    return hashlib.sha256(json.dumps(sorted(pairs)).encode()).hexdigest()


def _pending_write(client,doc):
    raw=json.dumps(doc,allow_nan=False,sort_keys=True,separators=(",",":")).encode()
    if len(raw)>512*1024:raise ValueError("recovery size")
    client.put_object(Bucket=BUCKET,Key=PENDING_KEY,Body=raw,ContentType="application/json")
    if _pending_read(client)!=doc:raise ValueError("recovery readback")


def _pending_read(client):
    try:obj=client.get_object(Bucket=BUCKET,Key=PENDING_KEY)
    except Exception as exc:
        if getattr(exc,"response",{}).get("ResponseMetadata",{}).get("HTTPStatusCode")==404:return None
        raise
    body=obj["Body"]
    try:raw=body.read(512*1024+1)
    finally:body.close()
    if not raw or len(raw)>512*1024:raise ValueError("recovery size")
    doc=json.loads(raw)
    if type(doc) is not dict:raise ValueError("recovery shape")
    return doc


def _verify_pending(doc,groups,inventory):
    from euronext_price_coverage import MARKETS
    from price_freshness import venue_completed_date,session_day
    if (doc.get("window")!="CURRENT_TRADING_DAY" or doc.get("scope")!=_scope_digest(groups)
            or doc.get("version")!=1):raise ValueError("recovery scope")
    checked(doc["quotes"],doc["markets"])
    acquired=ts(doc["acquired"])
    ids={r["id"]:r["mic"] for r in inventory}
    expected={(v[0],mic) for m,g in groups.items() if m in {"AMS","OSL","PAR"} for (_,mic),v in g.items()}
    seen=set()
    for row in doc["quotes"]:
        lid,mic=row["listingId"],row["mic"]
        venue={"OSL":"Oslo","AMS":"Amsterdam","PAR":"Paris"}.get(MARKETS[mic])
        local=acquired.astimezone(ZoneInfo(ZONES[mic])).date()
        if (not venue or lid in seen or (lid,mic) not in expected or ids.get(lid)!=mic
                or len(ids)!=len(inventory) or row["currency"]!=CURRENCY[mic]
                or not session_day(venue,local) or row["date"]!=str(local)
                or row["date"]!=venue_completed_date(venue,acquired-timedelta(minutes=20))
                or not ts(row["lastTradeAt"])<=ts(row["lastPublicationAt"])<=acquired-timedelta(minutes=15)):
            raise ValueError("recovery identity or timing")
        seen.add(lid)


def _waiting(doc):
    return {"displayStatus":"waiting_for_next_session","publicationAccepted":False,
            "currentDisplayRows":0,"displaySnapshotReadbackVerified":False,
            "pendingReadbackVerified":True,"pendingRows":len(doc["quotes"])}


def recover_display(client,groups,inventory,now,*,stage_only=False):
    from euronext_price_stage import completed_window
    from price_freshness import previous_session
    slot=_pending_read(client)
    if slot:
        age=now-ts(slot["acquired"])
        if age<timedelta(0):raise ValueError("future recovery")
        if age>=timedelta(hours=24) or slot.get("scope")!=_scope_digest(groups):
            _pending_write(client,{})
        else:
            _verify_pending(slot,groups,inventory)
            days={q["date"] for q in slot["quotes"]}
            if days=={str(now.astimezone(ZoneInfo("Europe/Oslo")).date())}:
                return _waiting(slot)
            if not stage_only:
                for q in slot["quotes"]:
                    venue={"XPAR":"Paris","XAMS":"Amsterdam"}.get(q["mic"],"Oslo")
                    today=now.astimezone(ZoneInfo(ZONES[q["mic"]])).date()
                    if q["date"]!=str(previous_session(venue,today)):raise ValueError("recovery session")
                snapshot=project(slot["quotes"],slot["markets"],inventory,now)
                result=publish_current(client,snapshot)
                _pending_write(client,{})
                return dict(result,displayStatus="verified_prior_session_recovered")
    rows,markets=completed_window(groups,now)
    if not rows:return None
    doc={"version":1,"scope":_scope_digest(groups),"window":"CURRENT_TRADING_DAY",
         "acquired":now.isoformat(),"quotes":rows,"markets":markets}
    _verify_pending(doc,groups,inventory)
    _pending_write(client,doc)
    return _waiting(doc)
