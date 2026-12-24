"""Publish Cboe Europe end-of-day closes on the site.

scripts/cboe_daily_recovery.py (cboe-daily-recovery.yml, Mon-Fri) builds one open/high/low/close per
tracked listing from Cboe Europe's public CEUX daily post-trade file, for the previous completed
session only, and stores it in the private R2 object cboe-eod/v1/latest.json. This step reads that
object (read-only) and writes data/cboe-eod-closes-v1.json.

Rights (owner decision 13 Dec 2026, policy read the same day): Cboe Europe Data Policy, August 2026,
p.5 defines "End Of Day Data" as data extracts or aggregated data distributed no sooner than 15 minutes
after the end of continuous trading; p.11: "End of Day Data (for example, daily open-high-low-close)
Distribution is not subject to Fees or a Data Agreement"; p.17: no reporting for end-of-day external
display. These rows are exactly that (completed session, aggregates only). Cboe must be named as the
source. Never publish trade rows, tick times or intraday data from the same files: those are Delayed
Data and need an agreement. A Cboe close is the CEUX order-book close, not the primary exchange's
official close; the site says so.
"""
from __future__ import annotations

import json
import os
import re
import sys
from datetime import date, datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
OUT = ROOT / "data" / "cboe-eod-closes-v1.json"
KEY = "cboe-eod/v1/latest.json"
POLICY = "https://cdn.cboe.com/resources/participant_resources/Cboe_Europe_Data_Policy_August_2026.pdf"
SOURCE = "https://www.cboe.com/markets/eu/equities/transparency-data/"
CCY = {"XSTO": "SEK", "XCSE": "DKK", "XHEL": "EUR", "XOSL": "NOK", "XETR": "EUR", "XPAR": "EUR", "XAMS": "EUR", "XSWX": "CHF",
       "XMAD": "EUR", "XWBO": "EUR", "XLON": "GBP"}
# London and SIX lines are priced from the CHIX (UK) book; every other MIC from CEUX (EU).
UK_BOOK_MICS = {"XLON", "XSWX"}
NOTICE = ("End-of-day open, high, low and close on Cboe Europe (CEUX order book; London and SIX lines from the Cboe UK CHIX book) for the previous completed session. Retained closes are older or missing from the latest file and use their own dates. "
          "Source: Cboe Europe. This is Cboe's close for the listing, not the primary exchange's official close. Not a live quote.")
PRICE = re.compile(r"\d{1,12}\.\d{1,6}")


def _price(v) -> float | None:
    if not isinstance(v, str) or not PRICE.fullmatch(v):
        return None
    x = float(v)
    return x if 0 < x <= 1e12 else None


def _day(v) -> str | None:
    try:
        return date.fromisoformat(str(v)).isoformat()
    except ValueError:
        return None


def _positive(value):
    return type(value) in (int, float) and 0 < value <= 1e12


def saved_rows(public, inventory):
    """Revalidate only published EOD fields. Never carry a removed or remapped listing."""
    if public is None:
        return {}
    session = public.get("session")
    if (public.get("source") != "Cboe Europe" or public.get("schemaVersion") != 1
            or not session or _day(session) != session):
        raise ValueError("invalid prior Cboe snapshot")
    if not isinstance(public.get("rows"), list):
        raise ValueError("missing saved Cboe rows")
    saved = {}
    for key in ("rows", "retained"):
        for r in public.get(key, []):
            lid, mic, day = r["listingId"], r["mic"], r["date"]
            known = inventory.get(lid)
            if not known or known.get("mic") != mic or mic not in CCY or CCY[mic] != r.get("currency"):
                continue
            if r.get("inventoryIsin") and r["inventoryIsin"] != known.get("isin"):
                continue
            o, h, lo, c = (r.get(k) for k in ("open", "high", "low", "close"))
            if (lid in saved or not day or _day(day) != day or day > session or (key == "rows" and day != session)
                    or not all(map(_positive, (o, h, lo, c))) or not lo <= min(o, c) <= max(o, c) <= h):
                raise ValueError("invalid saved Cboe close")
            row = {k: r[k] for k in ("listingId", "mic", "date", "currency", "open", "high", "low", "close")}
            if known.get("isin"):
                row["inventoryIsin"] = known["isin"]
            prev = r.get("previous") or {}
            if (prev.get("date") and _day(prev["date"]) == prev["date"] and prev["date"] < day
                    and _positive(prev.get("close")) and prev.get("currency", row["currency"]) == row["currency"]):
                row["previous"] = {"date": prev["date"], "close": prev["close"]}
                row["changePct"] = round((c / prev["close"] - 1) * 100, 2)
            saved[lid] = row
    return saved


def retain(doc, before):
    # Existing consumers (including Live) use rows for ONE completed session.
    current = {r["listingId"] for r in doc["rows"]}
    doc["retained"] = [before[k] for k in sorted(before.keys() - current)]
    doc["coverage"]["retained"] = len(doc["retained"])
    return doc


def project(private: dict, previous_public: dict | None, inventory: dict[str, dict]) -> dict:
    """Public closes for tracked listings; a replaced close is kept as the listing's previous close."""
    if not isinstance(private, dict) or not isinstance(private.get("rows"), list):
        raise ValueError("unexpected private snapshot")
    if private.get("scope") != "completed_session_eod_aggregate":
        raise ValueError("not an end-of-day aggregate snapshot")
    session = _day(private.get("date"))
    if not session or session >= datetime.now(timezone.utc).date().isoformat():
        raise ValueError("expected completed session")
    before = saved_rows(previous_public, inventory)
    if previous_public and session < previous_public["session"]:
        raise ValueError("session regression")
    rows, seen = [], set()
    for r in private["rows"]:
        if not isinstance(r, dict):
            continue
        lid, mic, day = r.get("listingId"), r.get("mic"), _day(r.get("date"))
        known = inventory.get(lid)
        if (mic not in CCY or lid in seen or not known or known.get("mic") != mic or CCY.get(mic) != r.get("currency") or not day or day != session
                or not (r.get("executionMic") == "CEUX" or (r.get("executionMic") == "CHIX" and mic in UK_BOOK_MICS)) or r.get("officialClose") is not False or (known.get("isin") and known["isin"] != r.get("isin"))):
            continue
        o, h, lo, c = (_price(r.get(k)) for k in ("open", "high", "low", "close"))
        if None in (o, h, lo, c) or not lo <= min(o, c) <= max(o, c) <= h:
            continue
        seen.add(lid)
        row = {"listingId": lid, "mic": mic, "date": day, "open": o, "high": h, "low": lo, "close": c, "currency": r["currency"]}
        if known.get("isin"):
            row["inventoryIsin"] = known["isin"]
        old = before.get(lid)
        if old and old.get("date") and old["date"] < day:
            row["previous"] = {"date": old["date"], "close": old["close"]}
        elif old and old.get("date") == day and old.get("previous"):
            row["previous"] = old["previous"]
        if "previous" in row and row["previous"]["close"]:
            row["changePct"] = round((c / row["previous"]["close"] - 1) * 100, 2)
        rows.append(row)
    rows.sort(key=lambda x: x["listingId"])
    return retain({"schemaVersion": 1, "source": "Cboe Europe", "sourceUrl": SOURCE, "policy": POLICY,
            "rights": "End of Day Data under the Cboe Europe Data Policy (p.11): no fee or data agreement; Cboe named as source",
            "notice": NOTICE, "session": session, "checkedAt": private.get("checkedAt"),
            "generated": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"), "rows": rows,
            "coverage": {"listings": len(rows), "withChange": sum(1 for x in rows if "changePct" in x)}}, before)


def tracked(root: Path = ROOT) -> dict[str, dict]:
    out: dict[str, dict] = {}
    for name in ("data/listing-coverage-v1.json", "data/grid-listing-expansion-v1.json"):
        try:
            records = json.loads((root / name).read_text(encoding="utf-8"))["records"]
            if not records:
                raise ValueError("empty inventory")
            for r in records:
                if not r.get("id") or r["id"] in out:
                    raise ValueError("invalid listing id")
                out[r["id"]] = r
        except (OSError, ValueError) as error:
            raise ValueError("incomplete listing inventory") from error
    from onboarded_inventory import load as with_onboarded
    for r in with_onboarded(list(out.values()), root)[len(out):]:
        out[r["id"]] = r
    return out


def read_stored(client) -> dict | None:
    from private_r2_archive import BUCKET
    try:
        body = client.get_object(Bucket=BUCKET, Key=KEY)["Body"]
        try:
            raw = body.read(512 * 1024 + 1)
        finally:
            body.close()
        doc = json.loads(raw)
        return doc if isinstance(doc, dict) else None
    except Exception:  # missing object or unreadable
        return None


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
    private = read_stored(storage_client(dict(os.environ)))  # read-only
    if not private:
        print("CBOE_PUBLIC no private snapshot", flush=True)
        return
    try:
        previous = json.loads(OUT.read_text(encoding="utf-8"))
    except FileNotFoundError:
        previous = None
    if previous and previous.get("session") and _day(private.get("date")) and previous["session"] > private["date"]:
        print("CBOE_PUBLIC stored snapshot older than published; kept", flush=True)
        return
    doc = project(private, previous, tracked())
    if not doc["rows"]:
        raise ValueError("no valid session rows, leaving publication unchanged")
    changed = write_if_changed(doc)
    print("CBOE_PUBLIC " + json.dumps({**doc["coverage"], "session": doc["session"], "changed": changed}), flush=True)


if __name__ == "__main__":
    try:
        main()
    except Exception as error:  # noqa: BLE001
        print("CBOE_PUBLIC_FAILED " + type(error).__name__, flush=True)
        raise SystemExit(1) from None
