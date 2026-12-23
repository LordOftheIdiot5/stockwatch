"""Listings added through the onboarding admin, as price-inventory records.

The admin only adds a company after its exchange (MIC) and ISIN are checked, so every onboarded
listing can join the end-of-day price sources from the next run without a manual step.
Records already in the reviewed inventory (same id, or same ISIN on the same MIC) are skipped so
an exact listing never maps twice.
"""
from __future__ import annotations

import json
import re
from pathlib import Path

from exchange_identity import valid_isin

ROOT = Path(__file__).resolve().parents[1]


def onboarded_records(watchlist: dict, existing: list[dict]) -> list[dict]:
    ids = {r["id"] for r in existing}
    pairs = {(r.get("isin"), r.get("mic")) for r in existing if r.get("isin") and r.get("mic")}
    out = []
    for t in watchlist.get("tickers") or []:
        if not isinstance(t, dict) or not t.get("onboarding"):
            continue
        lid, mic, isin = t.get("ticker"), t.get("mic"), t.get("isin") or ""
        if not isinstance(lid, str) or not lid or lid in ids:
            continue
        if not isinstance(mic, str) or not re.fullmatch(r"[A-Z0-9]{4}", mic) or not valid_isin(isin):
            continue
        if (isin, mic) in pairs:
            continue
        ids.add(lid)
        pairs.add((isin, mic))
        out.append({"id": lid, "name": t.get("name") or lid, "mic": mic, "isin": isin,
                    "priceDate": None, "onboarding": t["onboarding"]})
    return out


def load(existing: list[dict], root: Path = ROOT) -> list[dict]:
    """The existing records plus every onboarded listing not already present."""
    watchlist = json.loads((root / "watchlist.json").read_text(encoding="utf-8"))
    return existing + onboarded_records(watchlist, existing)
