"""Show the Marketstack end-of-day closes on the site.

scripts/marketstack_current.py keeps the latest close for each of the 72 listings no other
source prices (free plan, about one refresh per listing every 3-4 weeks) in a private R2
object. This step reads that object (read-only) and writes data/marketstack-closes-v1.json.
When a listing gets a newer close, the close it replaces is kept as "previous", so the site
can show the change between the two refreshes.

Rights: Marketstack's free plan is for non-commercial use. Nordl shows these closes as
context and does not sell price data or offer a price service (owner decision, 7 Dec 2026),
so they must never be copied into sold datasets.
"""
from __future__ import annotations

import json
import math
import os
import sys
from datetime import date, datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
OUT = ROOT / "data" / "marketstack-closes-v1.json"
NOTICE = ("End-of-day closes from Marketstack for tracked listings that no other source prices. "
          "Each listing is refreshed about every 3-4 weeks (free plan), so a close can be several weeks old; "
          "the date is always shown. Not a live quote. Not for resale: shown as context only.")


def _close(v) -> float | None:
    try:
        x = float(v)
    except (TypeError, ValueError):
        return None
    return x if math.isfinite(x) and 0 < x <= 1e12 else None


def _day(v) -> str | None:
    try:
        return date.fromisoformat(str(v)).isoformat()
    except ValueError:
        return None


def project(private: dict, previous_public: dict | None, tracked: set[str]) -> dict:
    """Public closes; the close a newer one replaces is kept as the listing's previous close."""
    if not isinstance(private, dict) or not isinstance(private.get("rows"), list):
        raise ValueError("unexpected private snapshot")
    before = {r["listingId"]: r for r in (previous_public or {}).get("rows", []) if isinstance(r, dict) and r.get("listingId")}
    rows = []
    for r in private["rows"]:
        lid, day, close = r.get("listingId"), _day(r.get("date")), _close(r.get("close"))
        if lid not in tracked or not day or close is None:
            continue
        row = {"listingId": lid, "symbol": r.get("symbol"), "mic": r.get("mic"), "date": day, "close": close,
               "currency": r.get("currency") if isinstance(r.get("currency"), str) and len(r["currency"]) == 3 else None}
        old = before.get(lid)
        if old and old.get("date") and old["date"] < day:
            row["previous"] = {"date": old["date"], "close": old["close"]}
        elif old and old.get("date") == day and old.get("previous"):
            row["previous"] = old["previous"]
        rows.append(row)
    rows.sort(key=lambda x: x["listingId"])
    return {"schemaVersion": 1, "source": "Marketstack", "sourceUrl": "https://marketstack.com/", "use": "display_context_only_not_for_resale",
            "notice": NOTICE, "checkedAt": private.get("checkedAt"),
            "generated": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"), "rows": rows,
            "coverage": {"listings": len(rows), "withPrevious": sum(1 for x in rows if "previous" in x)}}


def tracked_ids(root: Path = ROOT) -> set[str]:
    ids = set()
    for name in ("data/listing-coverage-v1.json", "data/grid-listing-expansion-v1.json"):
        try:
            ids |= {r["id"] for r in json.loads((root / name).read_text(encoding="utf-8")).get("records", [])}
        except (OSError, ValueError):
            pass
    return ids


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


def main() -> None:
    from lseg_current_n75 import storage_client
    from marketstack_current import read_stored
    private = read_stored(storage_client(dict(os.environ)))  # read-only
    if not private:
        print("MARKETSTACK_PUBLIC no private snapshot yet", flush=True)
        return
    try:
        previous = json.loads(OUT.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        previous = None
    doc = project(private, previous, tracked_ids())
    changed = write_if_changed(doc)
    print("MARKETSTACK_PUBLIC " + json.dumps({**doc["coverage"], "changed": changed}), flush=True)


if __name__ == "__main__":
    try:
        main()
    except Exception as error:  # noqa: BLE001
        print("MARKETSTACK_PUBLIC_FAILED " + type(error).__name__, flush=True)
        raise SystemExit(1) from None
