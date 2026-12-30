"""Exact ISINs (and LEIs) for registry listings that only carry a FIGI.

Candidate ISINs come from the ESMA FIRDS register (free, official), searched by issuer name.
A candidate is accepted only when OpenFIGI maps that ISIN back to the listing's own FIGI, so a
name match alone never sets an identity, and a wrong share class cannot pass. Unresolved listings
are kept with the reason. Writes data/registry-isin-v1.json; earlier verified rows are kept.

    python scripts/registry_isin.py --write          # all registry listings without an ISIN
    python scripts/registry_isin.py --ids a,b --write
"""
from __future__ import annotations

import argparse
import json
import re
import time
import urllib.parse
import urllib.request
from datetime import datetime, timezone
from pathlib import Path

from exchange_identity import valid_isin

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "data/registry-isin-v1.json"
FIRDS = "https://registers.esma.europa.eu/solr/esma_registers_firds/select"
OPENFIGI = "https://api.openfigi.com/v3/mapping"
AGENT = "Nordl Stockwatch (+https://stocks.nordl.dev/)"
COUNTRY = {"XCSE": "DK", "XHEL": "FI", "XOSL": "NO", "XSTO": "SE"}
# Share-class and legal-form tails that FIRDS names do not repeat exactly.
SUFFIX = re.compile(r"(\s*-\s*[AB]\b.*|\s+[AB]\s+SHS.*|\s+SHS.*|\s*-?\s*SER\.?\s*[AB].*|-[AB]$)", re.I)
STOP = {"AB", "ASA", "AS", "OYJ", "A", "S", "GROUP", "PLC", "SA"}


def _get(url: str, data: bytes | None = None) -> object:
    headers = {"User-Agent": AGENT}
    if data is not None:
        headers["Content-Type"] = "application/json"
    with urllib.request.urlopen(urllib.request.Request(url, data=data, headers=headers), timeout=30) as r:
        if r.status != 200:
            raise ValueError("HTTP status")
        return json.loads(r.read(4 * 1024 * 1024 + 1))


def reference_query(mic, names, leis=()):
    """Bounded, equity-only FIRDS discovery. Returned names are never evidence."""
    from gleif_isin_lei import valid_lei
    if not re.fullmatch(r"[A-Z0-9]{4}", mic) or not 1 <= len(names) <= 6 or len(leis) > 6:
        raise ValueError("invalid review batch")
    clauses = []
    for name in names:
        words = re.findall(r"[^\W_]+", SUFFIX.sub("", name), flags=re.UNICODE)
        phrase = " ".join(words[:3])[:72]
        if len(phrase) >= 3:
            clauses.append('gnr_full_name:"' + phrase + '"')
    clauses.extend('lei:"' + code + '"' for code in leis if valid_lei(code))
    if not clauses:
        return None
    query = 'mic:"' + mic + '" AND (' + " OR ".join(dict.fromkeys(clauses)) + ')'
    return FIRDS + "?" + urllib.parse.urlencode({
        "q": query, "wt": "json", "rows": 100,
        # Keep conflicting current rows visible to the client-side validator.
        "fq": "gnr_cfi_code:E* AND latest_received_flag:1" if mic == "XCSE" else "gnr_cfi_code:E*",
        "fl": "mic,isin,lei,gnr_cfi_code,status,latest_received_flag,never_published_flag,"
              "publication_date,valid_from_date,mrkt_trdng_trmination_date",
    })


def current_equities(doc, mic, today):
    """Return unique dated technical leads only. Never infer trading status."""
    from gleif_isin_lei import valid_lei
    response = doc["response"]
    rows = response["docs"]
    if (not isinstance(rows, list) or type(response.get("numFound")) is not int
            or response["numFound"] != len(rows) or response.get("start", 0) != 0):
        raise ValueError("incomplete reference response")
    seen, conflict = {}, set()
    for row in rows:
        isin = row.get("isin")
        if row.get("mic") != mic or not valid_isin(isin or "") or row.get("latest_received_flag") != "1":
            continue
        if isin in seen:
            conflict.add(isin)
        if (row.get("never_published_flag") != "0" or row.get("status") not in ("UNCH", "MODF", "NEWT")
                or not (row.get("gnr_cfi_code") or "").startswith("E")
                or not valid_lei(row.get("lei") or "") or row.get("mrkt_trdng_trmination_date")):
            conflict.add(isin)
            continue
        stamp = datetime.fromisoformat(row["publication_date"])
        valid = datetime.fromisoformat(row["valid_from_date"])
        if (not stamp.tzinfo or not valid.tzinfo or valid.date() > today
                or not 0 <= (today - stamp.date()).days <= 14):
            conflict.add(isin)
            continue
        seen[isin] = dict(mic=mic, isin=isin, lei=row["lei"], published=stamp.date().isoformat())
    return [seen[k] for k in sorted(seen.keys() - conflict)]


def map_equities(options, mapping):
    """Require a complete reply for each micro-batch. Leave collisions unresolved."""
    from research_coverage import valid_figi
    if not 1 <= len(options) <= 10:
        raise ValueError("mapping budget")
    reply = mapping([dict(idType="ID_ISIN", idValue=row["isin"], micCode=row["mic"],
                          marketSecDes="Equity") for row in options])
    if not isinstance(reply, list) or len(reply) != len(options):
        raise ValueError("incomplete mapping")
    results = []
    for option, result in zip(options, reply):
        if result.get("error") or ("data" not in result and result.get("warning") != "No identifier found."):
            raise ValueError("mapping unavailable")
        data = result.get("data", [])
        if not isinstance(data, list):
            raise ValueError("invalid mapping")
        if (len(data) == 1 and data[0].get("marketSector") == "Equity"
                and valid_figi(data[0].get("figi") or "")):
            results.append(dict(option, figi=data[0]["figi"], ticker=data[0].get("ticker")))
    return results


def firds(query: str) -> dict[str, dict]:
    url = FIRDS + "?" + urllib.parse.urlencode({"q": query, "wt": "json", "rows": 50, "fq": "gnr_cfi_code:E*"})
    out: dict[str, dict] = {}
    for d in _get(url)["response"]["docs"]:
        isin = d.get("isin")
        if valid_isin(isin or ""):
            row = out.setdefault(isin, {"lei": d.get("lei"), "name": d.get("gnr_full_name"),
                                        "currency": d.get("gnr_notional_curr_code"), "mics": set()})
            row["mics"].add(d.get("mic"))
    return out


def candidates(name: str, mic: str) -> tuple[dict[str, dict], str]:
    base = SUFFIX.sub("", name).strip()
    for q in (f'gnr_full_name:"{base}"', f'gnr_full_name:"{name}"'):
        found = firds(q.replace('""', '"'))
        if found:
            return found, "firds_exact_name"
    words = [w for w in re.findall(r"[A-Z0-9]+", base.upper()) if w not in STOP][:2]
    if words and mic in COUNTRY:
        q = "(" + " AND ".join(f"gnr_full_name:{w}*" for w in words) + f") AND isin:{COUNTRY[mic]}*"
        found = firds(q)
        if found:
            return found, "firds_name_prefix"
    return {}, "no_firds_candidate"


def figis(isins: list[str]) -> dict[str, set[str]]:
    body = json.dumps([{"idType": "ID_ISIN", "idValue": i} for i in isins]).encode()
    rows = _get(OPENFIGI, body)
    if not isinstance(rows, list) or len(rows) != len(isins):
        raise ValueError("OpenFIGI response")
    return {i: {x.get("figi") for x in (r.get("data") or [])} for i, r in zip(isins, rows)}


def resolve(listing_id: str, name: str, mic: str, figi: str, pause: float = 2.6) -> dict:
    found, method = candidates(name, mic)
    row = {"listingId": listing_id, "figi": figi, "registryName": name, "registryMic": mic, "isin": None}
    if not found:
        return row | {"status": "unresolved", "reason": method}
    isins = sorted(found)[:10]
    time.sleep(pause)  # OpenFIGI without a key: 25 requests a minute
    mapped = figis(isins)
    hits = [i for i in isins if figi in mapped.get(i, set())]
    if len(hits) != 1:
        return row | {"status": "unresolved", "reason": "no_unique_figi_match", "candidates": len(isins)}
    c = found[hits[0]]
    return row | {"isin": hits[0], "lei": c["lei"], "firdsName": c["name"], "currency": c["currency"],
                  "status": "verified", "method": method + "+openfigi_isin_to_figi"}


def registry_rows(root: Path = ROOT) -> list[dict]:
    doc = json.loads((root / "data/research-expansion.json").read_text(encoding="utf-8"))
    return [{"id": f"registry:{r['mic']}:{r['figi']}", "name": r["name"], "mic": r["mic"], "figi": r["figi"]}
            for r in doc["records"] if r.get("figi") and r.get("mic") and not r.get("isin")]


def build(rows: list[dict], previous: dict | None, now: datetime, resolver=resolve) -> dict:
    kept = {r["listingId"]: r for r in (previous or {}).get("records", []) if r.get("status") == "verified"}
    records = []
    for r in rows:
        if r["id"] in kept and kept[r["id"]]["figi"] == r["figi"]:
            records.append(kept[r["id"]])
            continue
        records.append(resolver(r["id"], r["name"], r["mic"], r["figi"]) | {"checkedAt": now.strftime("%Y-%m-%d")})
    seen = {}
    for r in records:
        if r.get("isin"):
            if not valid_isin(r["isin"]) or (r["isin"], r["registryMic"]) in seen:
                raise ValueError("duplicate or invalid ISIN: " + r["listingId"])
            seen[(r["isin"], r["registryMic"])] = r["listingId"]
    records.sort(key=lambda x: x["listingId"])
    return {"schemaVersion": 1, "generated": now.strftime("%Y-%m-%dT%H:%M:%SZ"),
            "sources": {"candidates": "https://registers.esma.europa.eu/publication/searchRegister?core=esma_registers_firds",
                        "verification": "https://www.openfigi.com/api"},
            "notice": "ISIN accepted only when OpenFIGI maps it back to the listing's own FIGI. Candidate from ESMA FIRDS by issuer name. LEI and notional currency as published in FIRDS.",
            "verified": sum(1 for r in records if r.get("isin")), "unresolved": sum(1 for r in records if not r.get("isin")),
            "records": records}


def review_registry_lead(lead, inventory, registry, as_of):
    """Compare one private ISIN hypothesis to stored listing and reverse-mapping evidence.

    This offline path deliberately avoids isin_map(), which indexes by listing ID
    and would collapse duplicates. Never add a hypothesis to the inventory.
    """
    from datetime import date
    from research_coverage import valid_figi

    if type(as_of) is not date or not isinstance(lead, dict):
        raise ValueError("Expected a listing lead and a review day")
    lid, mic, figi, isin = (lead.get(k) for k in ("listingId", "mic", "figi", "isin"))
    if (not valid_figi(figi) or not valid_isin(isin) or not isinstance(mic, str)
            or not re.fullmatch("[A-Z0-9]{4}", mic) or lid != f"registry:{mic}:{figi}"):
        return "invalid_lead"

    def snapshot(doc):
        if not isinstance(doc, dict) or doc.get("schemaVersion") != 1:
            return None
        try:
            stamp = datetime.fromisoformat(doc.get("generated"))
        except (TypeError, ValueError):
            return None
        if stamp.tzinfo is None or stamp.astimezone(timezone.utc).date() > as_of:
            return None
        rows = doc.get("records")
        if not isinstance(rows, list) or not all(isinstance(r, dict) for r in rows):
            return None
        return stamp.astimezone(timezone.utc).date()

    listed, mapped = snapshot(inventory), snapshot(registry)
    if not listed or not mapped:
        return "missing_snapshot"
    if "verified" in registry or "unresolved" in registry:
        total = [registry.get(k) for k in ("verified", "unresolved")]
        if any(type(n) is not int or n < 0 for n in total) or sum(total) != len(registry["records"]):
            return "incomplete_registry"
    pair = []
    for doc, key, venue in ((inventory, "id", "mic"), (registry, "listingId", "registryMic")):
        # Check both directions, including another listing claiming this ISIN on this MIC.
        found = [r for r in doc["records"] if r.get(key) == lid or r.get("figi") == figi
                 or (r.get(venue) == mic and r.get("isin") == isin)]
        if not found:
            return "missing_listing"
        if len(found) != 1:
            return "ambiguous_listing"
        row = found[0]
        if (row.get(key) != lid or row.get(venue) != mic or row.get("figi") != figi
                or row.get("mic", mic) != mic or row.get("registryMic", mic) != mic
                or row.get("isin") not in (None, isin)
                or row.get("currency") not in (None, lead.get("currency"))):
            return "identity_conflict"
        pair.append(row)
    listing, ref = pair
    try:
        checked = date.fromisoformat(ref.get("checkedAt"))
    except (ValueError, TypeError):
        return "undated_mapping"
    if checked.isoformat() != ref["checkedAt"] or checked > min(listed, mapped):
        return "undated_mapping"

    # A class label can contradict a match, but cannot establish one.
    labels = [r.get("shareClass") for r in pair if r.get("shareClass") is not None]
    for name in (listing.get("name"), ref.get("registryName")):
        tail = re.search(r"-([AB])$", name) if isinstance(name, str) else None
        if tail:
            labels.append(tail[1])
    if any(label != lead.get("shareClass") for label in labels):
        return "class_conflict"
    if lead.get("shareClass") is not None and not labels:
        return "class_unverified"
    if (ref.get("status") != "verified" or ref.get("isin") != isin or listing.get("isin") != isin
            or listing.get("identityStatus") != "isin_and_mic" or not ref.get("currency")):
        return "unverified_mapping"
    return "identity_matched"


def isin_map(root: Path = ROOT) -> dict[str, dict]:
    """listingId -> verified record, for inventory and price-source joins."""
    try:
        doc = json.loads((root / "data/registry-isin-v1.json").read_text(encoding="utf-8"))
    except OSError:
        return {}
    return {r["listingId"]: r for r in doc.get("records", []) if r.get("status") == "verified" and valid_isin(r.get("isin") or "")}


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--ids", help="comma-separated listing ids (default: all registry listings without an ISIN)")
    ap.add_argument("--write", action="store_true")
    args = ap.parse_args()
    rows = registry_rows()
    if args.ids:
        want = set(args.ids.split(","))
        rows = [r for r in rows if r["id"] in want]
    previous = json.loads(OUT.read_text(encoding="utf-8")) if OUT.exists() else None
    if args.ids and previous:
        others = [r for r in previous["records"] if r["listingId"] not in {x["id"] for x in rows}]
    else:
        others = []
    doc = build(rows, previous, datetime.now(timezone.utc))
    if others:
        doc["records"] = sorted(others + doc["records"], key=lambda x: x["listingId"])
        doc["verified"] = sum(1 for r in doc["records"] if r.get("isin"))
        doc["unresolved"] = len(doc["records"]) - doc["verified"]
    print(json.dumps({"verified": doc["verified"], "unresolved": doc["unresolved"]}))
    if args.write:
        OUT.write_text(json.dumps(doc, indent=1, ensure_ascii=False) + "\n", encoding="utf-8")


if __name__ == "__main__":
    main()
