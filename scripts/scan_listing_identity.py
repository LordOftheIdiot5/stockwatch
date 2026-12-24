"""Exchange code (MIC) and FIGI for the hourly-scan companies, which are tracked by a legacy
Yahoo-style ticker (ANDF.OL) and so had no identity codes.

Offline and deterministic: the MIC comes from the ticker suffix; the FIGI comes from the
OpenFIGI instrument directory the repository already keeps (data/instrument-directory.json),
accepted only when exactly one common-stock record has that MIC and ticker AND its name agrees
with the company name. Everything else stays unmatched, with the reason. Never guesses.

Writes data/scan-listing-identity-v1.json; scripts/audit_listing_coverage.cjs reads it.
"""
from __future__ import annotations

import json
import re
import unicodedata
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "data" / "scan-listing-identity-v1.json"
SUFFIX_MIC = {"OL": "XOSL", "ST": "XSTO", "CO": "XCSE", "HE": "XHEL", "DE": "XETR", "PA": "XPAR", "MI": "XMIL",
              "VI": "XWBO", "BR": "XBRU", "AS": "XAMS", "MC": "XMAD", "IR": "XDUB", "HK": "XHKG", "L": "XLON"}
LEGAL = {"asa", "as", "ab", "publ", "oyj", "abp", "plc", "se", "sa", "nv", "ag", "spa", "ltd", "limited", "inc",
         "corp", "group", "holding", "holdings", "the", "a", "b", "ser", "series", "class", "co", "company", "and"}


def words(name: str) -> list[str]:
    s = unicodedata.normalize("NFKD", str(name or "").casefold())
    s = "".join(c for c in s if not unicodedata.combining(c)).replace("ø", "o").replace("æ", "ae").replace("ß", "ss")
    return [w for w in re.findall(r"[a-z0-9]+", s) if w not in LEGAL]


def names_agree(a: str, b: str) -> bool:
    """First significant word equal, or most significant words shared."""
    x, y = words(a), words(b)
    if not x or not y:
        return False
    # Numbers distinguish group entities even when the first word agrees.
    if [w for w in x if w.isdigit()] != [w for w in y if w.isdigit()]:
        return False
    if x[0] == y[0] or x[0].startswith(y[0]) or y[0].startswith(x[0]):
        return True
    sx, sy = set(x), set(y)
    return len(sx & sy) / max(1, min(len(sx), len(sy))) >= 0.5


def ticker_keys(base: str) -> set[str]:
    """INVE-B and INVE B and INVEB are the same Nordic share-class ticker."""
    b = base.upper()
    return {b, b.replace("-", " "), b.replace("-", ""), b.replace("-", ".")}


def build(root: Path = ROOT) -> dict:
    watch = json.loads((root / "watchlist.json").read_text(encoding="utf-8"))["tickers"]
    directory = json.loads((root / "data/instrument-directory.json").read_text(encoding="utf-8"))["records"]
    index: dict[tuple[str, str], list[dict]] = {}
    for r in directory:
        if r.get("securityType") not in (None, "Common Stock") or not r.get("figi"):
            continue
        index.setdefault((r.get("mic"), str(r.get("ticker") or "").upper()), []).append(r)
    matched, unmatched = [], []
    for t in watch:
        base, _, suffix = t["ticker"].rpartition(".")
        mic = t.get("mic") or SUFFIX_MIC.get(suffix)
        if not mic:
            unmatched.append({"listingId": t["ticker"], "reason": "unknown_ticker_suffix"})
            continue
        found = {r["figi"]: r for k in ticker_keys(base) for r in index.get((mic, k), [])}
        cands = [r for r in found.values() if names_agree(t.get("name") or base, r.get("name"))]
        if len(cands) == 1:
            r = cands[0]
            matched.append({"listingId": t["ticker"], "mic": mic, "figi": r["figi"], "compositeFIGI": r.get("compositeFIGI"),
                            "shareClassFIGI": r.get("shareClassFIGI"), "directoryName": r.get("name"), "directoryTicker": r.get("ticker"),
                            "match": "exact_mic_ticker_and_name"})
        else:
            reason = "venue_not_in_directory" if not any(k[0] == mic for k in index) else (
                "no_directory_record" if not found else "name_mismatch" if not cands else "ambiguous")
            unmatched.append({"listingId": t["ticker"], "mic": mic, "reason": reason})
    return {"schemaVersion": 1, "generated": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
            "source": "data/instrument-directory.json (OpenFIGI reference records)",
            "notice": "Exchange code from the ticker suffix; FIGI only when one OpenFIGI common-stock record has the same "
                      "exchange and ticker and a matching company name. No ISIN is inferred here.",
            "matched": sorted(matched, key=lambda x: x["listingId"]), "unmatched": sorted(unmatched, key=lambda x: x["listingId"]),
            "coverage": {"listings": len(watch), "mic": sum(1 for t in watch if t.get("mic") or SUFFIX_MIC.get(t["ticker"].rpartition(".")[2])),
                         "figi": len(matched)}}


def write_if_changed(doc: dict, path: Path = OUT) -> bool:
    try:
        old = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        old = None
    strip = lambda d: {k: v for k, v in (d or {}).items() if k != "generated"}  # noqa: E731
    if old and strip(old) == strip(doc):
        return False
    path.write_text(json.dumps(doc, ensure_ascii=False, indent=1) + "\n", encoding="utf-8", newline="\n")
    return True


if __name__ == "__main__":
    d = build()
    print("SCAN_IDENTITY " + json.dumps({**d["coverage"], "changed": write_if_changed(d)}))
