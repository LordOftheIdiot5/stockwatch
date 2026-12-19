"""Offline end-of-local-day lifecycle evidence pilot. No price or entitlement changes."""
from datetime import date
import re
from urllib.parse import urlsplit
from securities_lifecycle_pins import PACKET_HASHES, validate_cohorts, validate_packet

SCOPE={
    "registry:XOSL:BBG000QBN055":("suspension","XOSL","NO0003097503"),
    "registry:XHEL:BBG00MNZLFQ3":("pending_redemption","XHEL","FI4000306733"),
    "ref:XSWX:ROP":("replacement","XSWX","CH1499059983"),
}
HOSTS={"suspension":"markets.euronext.com","pending_redemption":"view.news.eu.nasdaq.com","replacement":"www.roche.com"}

def day(value):
    if not isinstance(value,str) or not re.fullmatch(r"[0-9]{4}-[0-9]{2}-[0-9]{2}",value):
        raise ValueError("invalid date")
    return date.fromisoformat(value)

def project(original,expansion,packet,*,valuation_day,knowledge_day):
    """Both cutoffs are end-of-local-day dates, not intraday or historical acquisition proof.
    Research reviewedDate gates availability; publication date is not first acquisition.
    """
    v,k=day(valuation_day),day(knowledge_day)
    validate_cohorts(original,expansion)
    validate_packet(packet,PACKET_HASHES[0])
    inventory=original+expansion
    by_id={r["id"]:r for r in inventory}
    if len(by_id)!=521 or not set(SCOPE)<=by_id.keys() or "ref:XSWX:ROG" in by_id:
        raise ValueError("benchmark identity")
    if packet.get("schemaVersion")!=1 or packet.get("scope")!="review_only_lifecycle_pilot":
        raise ValueError("packet scope")
    reviewed=day(packet["reviewedDate"])
    if len(packet["events"])!=3:
        raise ValueError("pilot count")
    seen=set()
    rows=[]
    for e in packet["events"]:
        ident=e["listingId"]
        if ident in seen or ident not in SCOPE or (e["type"],e["mic"],e["isin"])!=SCOPE[ident]:
            raise ValueError("event identity")
        seen.add(ident)
        ref=by_id[ident]
        if ref.get("mic")!=e["mic"] or ref.get("isin") not in (None,e["isin"]):
            raise ValueError("reference conflict")
        url=urlsplit(e["source"])
        if url.scheme!="https" or url.netloc!=HOSTS[e["type"]]:
            raise ValueError("source")
        published,effective=day(e["publishedDate"]),day(e["eventDate"])
        if published>reviewed:
            raise ValueError("review chronology")
        if e["type"]=="suspension" and (e.get("endCondition")!="until-delisting" or e.get("finalDelistingDate") is not None or e.get("effectiveAt")!="2026-12-08T08:18:00+01:00"):
            raise ValueError("suspension evidence")
        if e["type"]=="pending_redemption" and (e.get("effectiveAt") is not None or e.get("finalDelistingDate") is not None):
            raise ValueError("pending event cannot become effective")
        if e["type"]=="replacement" and (e.get("predecessorIsin")!="CH0012032048" or e.get("unitsOld")!=1 or e.get("unitsNew")!=1 or e.get("lastPredecessorSession")!="2026-03-16" or e.get("effectiveAt")!="2026-03-17T09:00:00+01:00"):
            raise ValueError("replacement evidence")
        if effective.isoformat()!=e["eventDate"] or e["eventDate"]!={"suspension":"2026-12-08","pending_redemption":"2026-10-09","replacement":"2026-03-17"}[e["type"]]:
            raise ValueError("event date")
        known=published<=k and reviewed<=k
        applicable=known and effective<=v
        status="unknown"
        action="unknown"
        disposition="review-required"
        if applicable:
            if e["type"]=="suspension":
                status="suspended"
                action="suspension-effective"
                disposition="hold-suspended"
            elif e["type"]=="pending_redemption":
                action="pending-redemption"
            else:
                action="replacement-effective"
                disposition="verify-successor-identity"
        rows.append({"listingId":ident,"lifecycleState":status,"actionState":action,
                     "reviewDisposition":disposition,"eventId":e["id"] if known else None,
                     "source":e["source"] if known else None,
                     "predecessorIsin":e.get("predecessorIsin") if applicable else None,
                     "successorIsin":e["isin"] if applicable and e["type"]=="replacement" else None,
                     "collectionAuthorized":False,"priceAdjustmentAuthorized":False})
    return {"scope":"review_only_lifecycle_pilot","benchmarkListings":521,
            "valuationDay":valuation_day,"knowledgeDay":knowledge_day,
            "reviewedEvents":sorted(rows,key=lambda x:x["listingId"]),
            "notice":"No current active universe count, price changes, intraday replay or source permissions. Unknown is not active."}
