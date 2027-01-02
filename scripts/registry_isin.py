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


def review_dated_evidence(lead, inventory, registry, as_of, evidence):
    """Cross-check a private, already observed Nasdaq notice and its OpenFIGI reply.

    A receipt is evidence to inspect, never permission to collect. Even an exact
    historical match cannot move a stale notice into the current symbol path.
    """
    from datetime import date

    prior = review_registry_lead(lead, inventory, registry, as_of)
    if prior not in ("identity_matched", "unverified_mapping"):
        return prior
    lid, mic, isin = lead["listingId"], lead["mic"], lead["isin"]
    venues = {"XSTO": ("SS", "SEK"), "XHEL": ("FH", "EUR"), "XCSE": ("DC", "DKK")}
    if mic not in venues:
        return "unsupported_venue"
    market, currency = venues[mic]
    listing = next(r for r in inventory["records"] if r["id"] == lid)
    ref = next(r for r in registry["records"] if r["listingId"] == lid)
    if prior == "unverified_mapping" and not (
            ref.get("status") == "unresolved" and ref.get("isin") is None
            and listing.get("identityStatus") == "figi_and_mic" and listing.get("isin") is None):
        return "registry_conflict"
    if not isinstance(evidence, dict) or set(evidence) != {"notice", "lookup"}:
        return "missing_evidence"
    notice, lookup = evidence["notice"], evidence["lookup"]
    if not isinstance(notice, dict) or not isinstance(lookup, dict):
        return "missing_evidence"
    url = notice.get("url")
    if (not isinstance(url, str) or not re.fullmatch(
            r"https://(?:view\.news\.eu\.nasdaq\.com/view\?id=[a-z0-9]+(?:&[\w=.-]+)*"
            r"|www\.nasdaq\.com/press-release/[\w-]+)", url)
            or lookup.get("url") != OPENFIGI):
        return "source_mismatch"

    def day(value):
        try:
            parsed = date.fromisoformat(value)
        except (ValueError, TypeError):
            return None
        return parsed if parsed.isoformat() == value else None

    fields = [k.lower() for k, _ in urllib.parse.parse_qsl(urllib.parse.urlsplit(url).query, keep_blank_values=True)]
    if len(fields) != len(set(fields)) or set(fields) - {"id", "lang", "src"}:
        return "source_mismatch"
    # Old inventory records may predate a share-class or ticker change.
    snapshots = [datetime.fromisoformat(doc["generated"]).astimezone(timezone.utc).date()
                 for doc in (inventory, registry)]
    if (as_of - min(*snapshots, day(ref["checkedAt"]))).days > 14:
        return "stale_snapshot"
    published, seen, checked = day(notice.get("published")), day(notice.get("checkedAt")), day(lookup.get("checkedAt"))
    if not (published and seen and checked and published <= seen <= checked <= as_of):
        return "invalid_dates"
    if seen != as_of or checked != as_of:
        return "stale_lookup"
    expected = {"idType": "ID_ISIN", "idValue": isin, "micCode": mic,
                "currency": currency, "marketSecDes": "Equity"}
    if (lookup.get("request") != expected or lead.get("currency") != currency
            or lookup.get("error") is not None or lookup.get("warning") is not None):
        return "lookup_conflict"
    hits = lookup.get("data")
    if not isinstance(hits, list) or len(hits) != 1 or not isinstance(hits[0], dict):
        return "lookup_not_unique"
    hit = hits[0]
    for record in (notice, lookup, hit):
        if (record.get("revoked", False) is not False or record.get("expired", False) is not False
                or record.get("active", True) is not True or record.get("reviewRequired", False) is not False):
            return "evidence_withheld"
    if (hit.get("marketSector") != "Equity" or hit.get("exchCode") != market
            or hit.get("figi") != lead["figi"] or notice.get("mic") != mic or notice.get("isin") != isin
            or not hit.get("name") or hit["name"] != listing.get("name") or hit["name"] != ref.get("registryName")):
        return "identity_conflict"
    share = lead.get("shareClass")
    expected_fields = dict(shareClass=share, currency=currency, mic=mic, isin=isin, figi=lead["figi"], listingId=lid)
    for row in (notice, hit):
        if any(k in row and row[k] != value for k, value in expected_fields.items()):
            return "identity_conflict"
    ticker = notice.get("ticker")
    if (share not in (None, "A", "B") or notice.get("shareClass") != share
            or not isinstance(ticker, str) or not re.fullmatch(r"[A-Z0-9]+(?: [AB])?", ticker)
            or (ticker.split()[1:] != ([share] if share else []))
            or hit.get("ticker") != ticker.replace(" ", "")):
        return "class_or_ticker_conflict"
    # Same publication horizon as current_equities. Refreshing a URL does
    # not change the date an exchange issued the underlying notice.
    return "historical_notice" if (as_of - published).days > 14 else "identity_matched"


def review_firds_evidence(lead, inventory, registry, as_of, evidence):
    """Review a complete dated FIRDS result and its single listing-level FIGI reply.

    Never promotes a ticker to a provider code or asserts trading availability.
    The expected issuer LEI must be supplied independently of the response.
    """
    from datetime import date
    from gleif_isin_lei import valid_lei

    prior = review_registry_lead(lead, inventory, registry, as_of)
    if prior not in ("identity_matched", "unverified_mapping"):
        return prior
    lid, mic, isin, figi = (lead[k] for k in ("listingId", "mic", "isin", "figi"))
    venues = {"XSTO": ("SS", "SEK"), "XHEL": ("FH", "EUR"), "XCSE": ("DC", "DKK")}
    if mic not in venues:
        return "unsupported_venue"
    market, currency = venues[mic]
    lei, share = lead.get("lei"), lead.get("shareClass")
    if not valid_lei(lei) or share not in (None, "A", "B") or lead.get("currency") != currency:
        return "invalid_lead"
    listing = next(r for r in inventory["records"] if r.get("id") == lid)
    ref = next(r for r in registry["records"] if r.get("listingId") == lid)
    if prior == "unverified_mapping" and not (
            ref.get("status") == "unresolved" and ref.get("isin") is None
            and listing.get("identityStatus") == "figi_and_mic" and listing.get("isin") is None):
        return "registry_conflict"
    if (not isinstance(evidence, dict) or set(evidence) != {"firds", "lookup"}
            or not all(isinstance(x, dict) for x in evidence.values())):
        return "missing_evidence"
    source, lookup = evidence["firds"], evidence["lookup"]
    if source.get("url") != FIRDS or lookup.get("url") != OPENFIGI:
        return "source_mismatch"
    if any(x.get("checkedAt") != as_of.isoformat() for x in (source, lookup)):
        return "stale_lookup"
    dates = [datetime.fromisoformat(d["generated"]).astimezone(timezone.utc).date()
             for d in (inventory, registry)]
    if (as_of - min(*dates, date.fromisoformat(ref["checkedAt"]))).days > 14:
        return "stale_snapshot"
    response, header = source.get("response"), source.get("responseHeader", {})
    if (not isinstance(response, dict) or not isinstance(header, dict)
            or type(header.get("status", 0)) is not int or header.get("status", 0) != 0
            or header.get("partialResults", False) is not False
            or type(response.get("start")) is not int or response["start"] != 0
            or type(response.get("numFound")) is not int
            or not isinstance(response.get("docs"), list)
            or not 0 < response["numFound"] == len(response["docs"]) <= 300
            or not all(isinstance(row, dict) for row in response["docs"])):
        return "incomplete_reference"
    # Resolve cardinality before filtering flags. A second withdrawn row is not a tie-break.
    rows = [r for r in response["docs"] if (r.get("mic"), r.get("isin")) == (mic, isin)]
    if len(rows) != 1:
        return "reference_not_unique"
    row = rows[0]
    if any(r.get("isin") == isin and r.get("lei") != lei for r in response["docs"]):
        return "issuer_conflict"
    if (row.get("lei") != lei or row.get("gnr_notional_curr_code") != currency
            or not isinstance(row.get("gnr_cfi_code"), str)
            or not re.fullmatch("ES[A-Z]{4}", row["gnr_cfi_code"])):
        return "instrument_conflict"
    try:
        for key in ("publication_date", "valid_from_date"):
            stamp = datetime.fromisoformat(row[key])
            if stamp.tzinfo is None or stamp.astimezone(timezone.utc).date() != stamp.date():
                return "invalid_dates"
        if not current_equities({"response": {"docs": rows, "numFound": 1, "start": 0}}, mic, as_of):
            return "instrument_hold"
    except (ValueError, TypeError, KeyError, OverflowError):
        return "invalid_dates"
    expected = dict(idType="ID_ISIN", idValue=isin, currency=currency, micCode=mic, marketSecDes="Equity")
    if lookup.get("request") != expected:
        return "lookup_conflict"
    hits = lookup.get("data")
    if not isinstance(hits, list) or len(hits) != 1 or not isinstance(hits[0], dict):
        return "lookup_not_unique"
    hit = hits[0]
    if (hit.get("figi") != figi or hit.get("exchCode") != market or hit.get("marketSector") != "Equity"
            or hit.get("securityType", "Common Stock") != "Common Stock"
            or not hit.get("name") or hit["name"] != listing.get("name") or hit["name"] != ref.get("registryName")):
        return "lookup_conflict"
    held_statuses = {"suspended", "susp", "delisted", "revoked", "inactive", "withdrawn",
                     "expired", "terminated", "reassigned", "blocked", "cancelled", "canceled"}
    for record in (lead, listing, ref, source, response, row, lookup, hit):
        if (any(record.get(k, False) is not False for k in (
                "suspended", "revoked", "expired", "terminated", "withdrawn", "reassigned",
                "isSuspended", "tradingSuspended", "blocked", "partialResults", "reviewRequired"))
                or record.get("active", True) is not True or record.get("error") is not None
                or record.get("warning") is not None or record.get("mrkt_trdng_trmination_date")
                or record.get("tradingStatus", "active") != "active"
                or record.get("valid_to_date")):
            return "evidence_withheld"
        if str(record.get("status", "")).strip().lower() in held_statuses:
            return "evidence_withheld"
        if (record.get("lei", lei) != lei or record.get("issuerLei", lei) != lei
                or record.get("shareClass", share) != share):
            return "identity_conflict"
    fields = dict(mic=mic, isin=isin, currency=currency, listingId=lid, figi=figi)
    if any(rec.get(k, v) != v for rec in (row, hit) for k, v in fields.items()):
        return "identity_conflict"
    name, ticker = row.get("gnr_full_name"), hit.get("ticker")
    if not isinstance(name, str) or not name.strip() or not isinstance(ticker, str) or not re.fullmatch("[A-Z0-9]+", ticker):
        return "class_or_ticker_conflict"
    label = re.search(r"(?:\b(?:SER(?:IES)?\.?|CLASS)\s+|-)([A-Z])$", name.strip().upper())
    if (label[1] if label else None) != share or (share and not ticker.endswith(share)):
        return "class_or_ticker_conflict"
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
