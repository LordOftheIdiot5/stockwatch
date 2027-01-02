"""Pinned 12-case lifecycle review, not an operational lifecycle or quote service."""
from securities_lifecycle_review import day, project
from securities_split_review import review_splits
from securities_lifecycle_pins import PACKET_HASHES, validate_cohorts, validate_packet, validate_overlay

LUMI="registry:XOSL:BBG00Z5NB325"

def review_other(original,expansion,overlay,packet,*,valuation_day,knowledge_day):
    validate_packet(packet,PACKET_HASHES[2])
    v,k=day(valuation_day),day(knowledge_day)
    reviewed=day(packet["reviewedDate"])
    by_id={r["id"]:r for r in original+expansion}
    validate_cohorts(original,expansion)
    validate_overlay(overlay,LUMI,"Lumi")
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
    validate_cohorts(original,expansion)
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
