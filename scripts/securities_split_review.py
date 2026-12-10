"""Bounded review-only pure split factors. No quote transformations or acquisition."""
from fractions import Fraction
from securities_lifecycle_review import day

# Frozen four-case reviewed contract; changing evidence requires a new review.
EXPECTED={"registry:XOSL:BBG01BYCXZY9":["energeia-split-20251202","MERK","NO0012697715","NO0013698431",250,1,"2025-12-02","2025-12-01",None,"2025-12-03",None,"round-down-no-compensation","https://www.mfn.se/ob/a/energeia/korreksjon-energeia-as-nokkelinformasjon-ved-spleis-av-aksjer-og-isin-endring-a47cadc2.iframe","issuer-notice-syndication"],"registry:XSTO:BBG00MJLWLZ4":["qlinea-split-20250714","XSTO","SE0011527845","SE0025420714",1000,1,"2025-07-14","2025-07-11",None,"2025-07-15",None,"extra-shares-for-divisibility","https://view.news.eu.nasdaq.com/view?id=b2e6580dcc88d7a5b20d4feed068422c5&lang=en&src=notices","exchange-notice"],"grid:XNAS:POWL":["powell-split-20260406","XNAS","US7391281067","US7391281067",1,3,"2026-04-06","2026-04-02","2026-04-02","2026-03-20",None,None,"https://www.sec.gov/Archives/edgar/data/80420/000008042026000107/powl-20260630.htm","issuer-filing"],"grid:XKRX:010120":["ls-electric-split-20260413","XKRX","KR7010120004","KR7010120004",1,5,"2026-04-13",None,None,None,"2026-04-10",None,"https://kind.krx.co.kr/external/2026/04/10/000814/20260410001941/68155.htm","exchange-notice"]}
FIELDS=("id","mic","predecessorIsin","successorIsin","unitsOld","unitsNew",
        "firstAdjustedSession","lastOldSession","legalDate","recordDate","issueDate",
        "fractionalTreatment","source","sourceKind")
ENERG="registry:XOSL:BBG01BYCXZY9"

def review_splits(original,expansion,overlay,packet,*,valuation_day,knowledge_day):
    v,k=day(valuation_day),day(knowledge_day)
    if len(original)!=500 or len(expansion)!=21:
        raise ValueError("benchmark size")
    inventory={r["id"]:r for r in original+expansion}
    if len(inventory)!=521 or not set(EXPECTED)<=inventory.keys():
        raise ValueError("benchmark identity")
    if packet.get("schemaVersion")!=1 or packet.get("scope")!="review_only_confirmed_split_evidence" or packet.get("reviewedDate")!="2026-12-10":
        raise ValueError("packet")
    reviewed=day(packet["reviewedDate"])
    if len(packet["events"])!=len(EXPECTED):
        raise ValueError("event count")
    if overlay.get("schemaVersion")!=1:
        raise ValueError("overlay schema")
    matches=[r for r in overlay["records"] if r.get("listingId")==ENERG]
    if len(matches)!=1:
        raise ValueError("Energeia overlay count")
    o=matches[0]
    if (o.get("registryMic"),o.get("mic"),o.get("isin"),o.get("identityStatus"))!=("XOSL","MERK","NO0013698431","reviewed_exchange_issuer_match"):
        raise ValueError("Energeia overlay identity")
    seen=set()
    rows=[]
    for e in packet["events"]:
        key=e["listingId"]
        if key in seen or key not in EXPECTED or [e.get(f) for f in FIELDS]!=EXPECTED[key]:
            raise ValueError("unreviewed split or duplicate")
        if type(e["unitsOld"]) is not int or type(e["unitsNew"]) is not int:
            raise ValueError("invalid ratio")
        seen.add(key)
        ref=inventory[key]
        if key==ENERG and (ref.get("mic")!="XOSL" or ref.get("isin") not in (None,e["successorIsin"])):
            raise ValueError("legacy reference conflict")
        if key!=ENERG and (ref.get("mic")!=e["mic"] or ref.get("isin") not in (None,e["successorIsin"])):
            raise ValueError("reference conflict")
        applicable=reviewed<=k and day(e["firstAdjustedSession"])<=v
        def rational(a,b):
            x=Fraction(a,b)
            return {"numerator":x.numerator,"denominator":x.denominator}
        rows.append({"listingId":key,"eventId":e["id"] if reviewed<=k else None,
                     "actionState":"split-effective-review" if applicable else "unknown",
                     "firstAdjustedSession":e["firstAdjustedSession"] if applicable else None,
                     "predecessorIsin":e["predecessorIsin"] if applicable else None,
                     "successorIsin":e["successorIsin"] if applicable else None,
                     "preEventRawPriceFactor":rational(e["unitsOld"],e["unitsNew"]) if applicable else None,
                     "preEventRawQuantityFactor":rational(e["unitsNew"],e["unitsOld"]) if applicable else None,
                     "fractionalTreatment":e["fractionalTreatment"] if applicable else None,
                     "source":e["source"] if reviewed<=k else None,
                     "collectionAuthorized":False,"priceAdjustmentAuthorized":False})
    return {"scope":"review_only_confirmed_split_evidence","benchmarkListings":521,
            "reviewedEvents":sorted(rows,key=lambda x:x["listingId"]),
            "notice":"Conditional mathematical factors only. No observed price, basis, source entitlement or tradability certified. Never apply to adjusted or unknown-basis series."}
