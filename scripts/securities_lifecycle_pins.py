"""Shared frozen research boundary, no operational authorization."""
import hashlib
import json
PACKET_HASHES=["6f41a61a69a5aabc502ba4f2a3be53fbe73cca4b68d0c6b91967bbea9639127e","915ce10765256e60b39e579fcbcd665c0cadba21c2aca5dc9f74003f0a74305b","109c0d62b6853d60a7a19b706a66af88165b11cfded50fd4d02320e12b32bbc5"]
COHORT_HASH="b294430caecc395eca28869ad95eb459730d733757d514b98a392b87e09704c6"

ORIGINAL_HASH="99dfa0922b2a4dfe08b45999ca6cbf674a6fa0c94c3d4f3c6f9a26d40092d1ad"
EXPANSION_HASH="43e7a8ed60713a752660cbc54c6cf04b59ba4d69014b556e90c9e0799d7bbe6b"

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


def validate_cohorts(original,expansion):
    try:
        a=sorted(r["id"] for r in original)
        b=sorted(r["id"] for r in expansion)
        valid=(len(a)==500 and len(b)==21 and len(set(a+b))==521
               and digest(a)==ORIGINAL_HASH and digest(b)==EXPANSION_HASH
               and digest(sorted(a+b))==COHORT_HASH)
    except (TypeError,KeyError,ValueError) as exc:
        raise ValueError("frozen benchmark identity") from exc
    if not valid:
        raise ValueError("frozen benchmark identity")

OVERLAY_FIELDS=("registryMic","mic","isin","identityStatus","currency","source",
                "registryFigi","symbol","registryName","quoteEligibility")
OVERLAY_EXPECTED={
    "registry:XOSL:BBG01BYCXZY9":("XOSL","MERK","NO0013698431","reviewed_exchange_issuer_match","NOK",
        "https://live.euronext.com/en/product/equities/NO0013698431-MERK",
        "BBG01BYCXZY9","ENERG","ENERGEIA AS","segment_source_review_required"),
    "registry:XOSL:BBG00Z5NB325":("XOSL","MERK","NO0010927288","reviewed_exchange_issuer_match","NOK",
        "https://live.euronext.com/it/pd_es/stocks/MERK/dp_stocks/df_stocks3/dt_stocks_oslgrowth?page=0",
        "BBG00Z5NB325","LUMI","LUMI EDUCATION GROUP AS","segment_source_review_required"),
}

def validate_overlay(overlay,key,label):
    if overlay.get("schemaVersion")!=1:
        raise ValueError("overlay schema")
    matches=[r for r in overlay["records"] if r.get("listingId")==key]
    if len(matches)!=1 or tuple(matches[0].get(field) for field in OVERLAY_FIELDS)!=OVERLAY_EXPECTED[key]:
        raise ValueError(label+" overlay identity")
