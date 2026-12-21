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
