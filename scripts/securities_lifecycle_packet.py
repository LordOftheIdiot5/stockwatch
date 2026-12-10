"""Pinned 12-case lifecycle review, not an operational lifecycle or quote service."""
import hashlib
import json
from securities_lifecycle_review import day, project
from securities_split_review import review_splits

PACKET_HASHES=["6f41a61a69a5aabc502ba4f2a3be53fbe73cca4b68d0c6b91967bbea9639127e","915ce10765256e60b39e579fcbcd665c0cadba21c2aca5dc9f74003f0a74305b","109c0d62b6853d60a7a19b706a66af88165b11cfded50fd4d02320e12b32bbc5"]
COHORT_HASH="b294430caecc395eca28869ad95eb459730d733757d514b98a392b87e09704c6"
LUMI="registry:XOSL:BBG00Z5NB325"

def digest(value):
    raw=json.dumps(value,sort_keys=True,separators=(",",":"),ensure_ascii=False,allow_nan=False)
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()

def validate_packet(packet,expected):
    if not isinstance(packet,dict) or not isinstance(packet.get("events"),list):
        raise ValueError("invalid reviewed packet")
    try:
        ordered=sorted(packet["events"],key=lambda e:e["id"])
        actual=digest({**packet,"events":ordered})
    except (TypeError,KeyError,ValueError) as exc:
        raise ValueError("invalid reviewed packet") from exc
    if actual!=expected:
        raise ValueError("unreviewed evidence revision")

def review_other(original,expansion,overlay,packet,*,valuation_day,knowledge_day):
    validate_packet(packet,PACKET_HASHES[2])
    v,k=day(valuation_day),day(knowledge_day)
    reviewed=day(packet["reviewedDate"])
    by_id={r["id"]:r for r in original+expansion}
    if len(original)!=500 or len(expansion)!=21 or digest(sorted(by_id))!=COHORT_HASH:
        raise ValueError("frozen benchmark identity")
    if overlay.get("schemaVersion")!=1:
        raise ValueError("overlay schema")
    matches=[r for r in overlay["records"] if r.get("listingId")==LUMI]
    if len(matches)!=1 or tuple(matches[0].get(f) for f in ("registryMic","mic","isin","identityStatus"))!=("XOSL","MERK","NO0010927288","reviewed_exchange_issuer_match"):
        raise ValueError("Lumi overlay conflict")
    rows=[]
    for e in packet["events"]:
        key=e["listingId"]
        ref=by_id[key]
        mic="XOSL" if key==LUMI else e["mic"]
        if ref.get("mic")!=mic or ref.get("isin") not in (None,e["isin"]):
            raise ValueError("reference conflict")
        known=reviewed<=k
        effective=day(e["announcedDate"] if e["type"]=="proposed_split" else e["legalEffectiveDate"])
        applicable=known and effective<=v
        action="unknown"
        detail=None
        if applicable:
            if e["type"]=="class_combination":
                action="class-combination-effective-review"
                detail={f:e[f] for f in ("conversionOldK","conversionNewSole","compensationNewShares","paidIssueNewShares","preIssueSharesDerived","registeredTotalShares","unlistedKPredecessorIsin","tradingEffectiveSession")}
                if detail["preIssueSharesDerived"]+detail["compensationNewShares"]+detail["paidIssueNewShares"]!=detail["registeredTotalShares"]:
                    raise ValueError("issue count reconciliation")
            elif e["type"]=="rename":
                action="rename-effective-review"
                detail={f:e[f] for f in ("oldName","newName","segmentTransferDate","sourceLimitation")}
            elif e["type"]=="proposed_split":
                action="proposed-as-reviewed"
                detail={f:e[f] for f in ("proposedUnitsOld","proposedUnitsNew","scheduledMeeting","decisionDate","legalEffectiveDate","tradingEffectiveSession","postActionIsin","shareClass","identitySource")}
                if e["oldShares"]*e["proposedUnitsNew"]!=e["proposedShares"]*e["proposedUnitsOld"]:
                    raise ValueError("proposed share counts")
        rows.append({"listingId":key,"eventId":e["id"] if known else None,
                     "lifecycleState":"unknown","actionState":action,
                     "source":e["source"] if known else None,"details":detail,
                     "preEventRawPriceFactor":None,"preEventRawQuantityFactor":None,
                     "collectionAuthorized":False,"priceAdjustmentAuthorized":False})
    return sorted(rows,key=lambda r:r["listingId"])

def review_all(original,expansion,overlay,lifecycle,splits,other,*,valuation_day,knowledge_day):
    if len(original)!=500 or len(expansion)!=21 or digest(sorted(r["id"] for r in original+expansion))!=COHORT_HASH:
        raise ValueError("frozen benchmark identity")
    for packet,expected in zip((lifecycle,splits,other),PACKET_HASHES):
        validate_packet(packet,expected)
    cutoffs={"valuation_day":valuation_day,"knowledge_day":knowledge_day}
    first=project(original,expansion,lifecycle,**cutoffs)["reviewedEvents"]
    second=review_splits(original,expansion,overlay,splits,**cutoffs)["reviewedEvents"]
    third=review_other(original,expansion,overlay,other,**cutoffs)
    rows=[{"lifecycleState":"unknown","preEventRawPriceFactor":None,"preEventRawQuantityFactor":None,**r} for r in first+second+third]
    if len(rows)!=12 or len({r["listingId"] for r in rows})!=12:
        raise ValueError("pilot scope")
    return {"scope":"review_only_twelve_lifecycle_cases","benchmarkListings":521,
            "valuationDay":valuation_day,"knowledgeDay":knowledge_day,
            "reviewedEvents":sorted(rows,key=lambda r:r["listingId"]),
            "notice":"Frozen evidence as reviewed on 2026-12-10, not current trading status or historical acquisition. Proposals never become effective by passage of time. No price adjustment, collection or rights authorization."}
