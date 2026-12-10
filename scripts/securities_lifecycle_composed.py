"""Single composed review boundary for the immutable parent and r2 supplement.
No original factors or operational authorization are exposed by this entrypoint.
"""
from securities_lifecycle_packet import review_all
from securities_lifecycle_supplement import review_supplement

def review_composed(original, expansion, overlay, lifecycle, splits, other, supplement, *, valuation_day, knowledge_day):
    # Parent validates all packet pins, separate cohort pins, applicable overlays,
    # reference identities and existing per-event semantics before any output.
    parent = review_all(original, expansion, overlay, lifecycle, splits, other,
                        valuation_day=valuation_day, knowledge_day=knowledge_day)
    events = [event for packet in (lifecycle, splits, other) for event in packet["events"]]
    reviewed = review_supplement(supplement, events, knowledge_day=knowledge_day)
    return {"scope": "composed_frozen_lifecycle_evidence_review_only",
            "benchmarkListings": parent["benchmarkListings"],
            "parentEventCount": len(parent["reviewedEvents"]),
            "valuationDay": parent["valuationDay"], "knowledgeDay": parent["knowledgeDay"],
            "supplement": reviewed,
            "collectionAuthorized": False, "priceAdjustmentAuthorized": False,
            "productionAuthorized": False}
