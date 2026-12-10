"""Temporary global ESEF publication hold. Original checkout and private archive are not modified by the artifact builder."""
import json
from datetime import date

PATH = "data/fundamentals-esef-v1.json"
STATUS = "held_pending_primary_verification"
NOTICE = "ESEF annual figures temporarily withheld pending primary-statement, accounting-unit and issuer verification. Unavailable does not mean zero."

def hold(doc):
    if not isinstance(doc, dict) or type(doc.get("schemaVersion")) is not int or doc["schemaVersion"] != 1 or doc.get("dataset") != "esef-annual-fundamentals" or not isinstance(doc.get("companies"), list):
        raise ValueError("unknown ESEF envelope")
    asof = doc.get("asOf")
    if not isinstance(asof, str) or date.fromisoformat(asof).isoformat() != asof:
        raise ValueError("invalid ESEF date")
    return {"schemaVersion": 1, "dataset": "esef-annual-fundamentals", "asOf": asof,
            "source": "https://filings.xbrl.org/", "notice": NOTICE, "companies": [],
            "coverage": {"companies": 0, "listings": 0, "storedIssuers": 0, "periodEndYears": {}},
            "publicationStatus": STATUS}

def _unique(pairs):
    out = {}
    for k, v in pairs:
        if k in out:
            raise ValueError("duplicate JSON key")
        out[k] = v
    return out

def _constant(value):
    raise ValueError("nonfinite JSON constant")

def held_bytes(raw):
    if len(raw) > 16 * 1024 * 1024:
        raise ValueError("ESEF input bound")
    doc = json.loads(raw, object_pairs_hook=_unique, parse_constant=_constant)
    return (json.dumps(hold(doc), ensure_ascii=False, indent=1) + "\n").encode("utf-8")

def expected_public_bytes(path, raw):
    return held_bytes(raw) if path == PATH else raw
