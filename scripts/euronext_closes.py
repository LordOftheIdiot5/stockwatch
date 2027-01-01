"""Official Euronext closing prices for unpriced listings and overdue exact matches.

Source: Euronext's public historical-price download for one ISIN on one Euronext venue (Oslo Bors,
Euronext Expand and Growth Oslo, Paris, Amsterdam, Brussels, Lisbon, Milan). One request per
listing, latest two closing prices kept, never intraday ticks. Used under the owner's 19 Dec 2026
rule (collected data shown with attribution); Euronext is named as the source on every price.

Targets are chosen at run time: every tracked listing (reviewed inventory, grid expansion and
onboarded companies) on a Euronext venue with an exact ISIN (inventory, onboarding, or the
FIGI-verified data/registry-isin-v1.json) without a usable scanner quote.
Exact overdue retained Cboe listings use spare requests only.
A listing whose request fails keeps its previous row (with its own date) for up to 30 days.

    python scripts/euronext_closes.py --write
"""
from __future__ import annotations

import argparse
import json
import re
import time
import urllib.parse
import urllib.request
from datetime import date, datetime, timedelta, timezone
from decimal import Decimal, InvalidOperation
from pathlib import Path

from exchange_identity import valid_isin

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "data/euronext-closes-v1.json"
URL = ("https://live.euronext.com/en/ajax/AwlHistoricalPrice/getFullDownloadAjax/{isin}-{mic}?format=csv"
       "&decimal_separator=.&date_form=d/m/Y&op=&adjusted=&base100=&startDate={start}&endDate={end}")
PAGE = "https://live.euronext.com/en/product/equities/{isin}-{mic}"
AGENT = "Nordl Stockwatch (+https://stocks.nordl.dev/)"
# Home currency of each venue's order book; FIRDS notional currency wins when known.
VENUES = {"XOSL": "NOK", "XOAS": "NOK", "MERK": "NOK", "XPAR": "EUR", "XAMS": "EUR", "XBRU": "EUR",
          "XLIS": "EUR", "XMIL": "EUR"}
# Registry listings carry Oslo Bors as MIC even when the share trades on Expand or Growth.
OSLO_SEGMENTS = ("XOSL", "XOAS", "MERK")
RETAIN_DAYS = 30
NOTICE = ("Official closing price from Euronext for the date shown (source: Euronext). Collected once a day for "
          "missing or overdue listings. Not a live quote.")


def parse(text: str, isin: str) -> list[dict]:
    """Daily rows, newest first, from one Euronext historical CSV."""
    lines = [x.strip().lstrip("\ufeff") for x in text.splitlines() if x.strip()]
    if len(lines) < 4 or lines[2].strip('"') != isin or not lines[3].startswith("Date;"):
        raise ValueError("unexpected Euronext file")
    head = [h.strip('"') for h in lines[3].split(";")]
    if head[:6] != ["Date", "Open", "High", "Low", "Last", "Close"]:
        raise ValueError("unexpected Euronext columns")
    rows = {}
    for line in lines[4:]:
        f = line.split(";")
        if len(f) < 6:
            continue
        try:
            day = datetime.strptime(f[0], "%d/%m/%Y").date()
            o, h, lo, c = (Decimal(f[i]) for i in (1, 2, 3, 5))
        except (ValueError, InvalidOperation):
            continue
        if not all(p.is_finite() and 0 < p <= 10**12 for p in (o, h, lo, c)) or not lo <= c <= h or not lo <= o <= h:
            continue
        row = {"date": day.isoformat(), "open": float(o), "high": float(h), "low": float(lo), "close": float(c)}
        if day in rows and rows[day] != row:
            return []
        rows[day] = row
    return [rows[day] for day in sorted(rows, reverse=True)]


def fetch(isin: str, mic: str, today: date) -> list[dict]:
    url = URL.format(isin=isin, mic=mic, start=(today - timedelta(days=14)).isoformat(), end=today.isoformat())
    req = urllib.request.Request(url, headers={"User-Agent": AGENT, "Accept": "text/csv"})
    with urllib.request.urlopen(req, timeout=30) as r:
        if r.status != 200:
            return []
        raw = r.read(512 * 1024 + 1)
    if len(raw) > 512 * 1024:
        raise ValueError("Euronext file size")
    try:
        return parse(raw.decode("utf-8-sig", "replace"), isin)
    except ValueError:
        return []


def targets(inventory: dict[str, dict], registry: dict[str, dict], priced: set[str]) -> list[dict]:
    out = []
    for lid, r in sorted(inventory.items()):
        if lid in priced:
            continue
        mic = r.get("mic")
        reg = registry.get(lid) or {}
        isin = r.get("isin") or reg.get("isin")
        if (mic not in VENUES or not valid_isin(isin or "")
                or reg.get("isin", isin) != isin or reg.get("registryMic", mic) != mic
                or reg.get("currency", VENUES[mic]) != VENUES[mic]
                or r.get("currency", VENUES[mic]) != VENUES[mic]
                or (r.get("figi") and reg.get("figi", r["figi"]) != r["figi"])):
            continue
        tries = OSLO_SEGMENTS if lid.startswith("registry:XOSL:") else (mic,)
        out.append({"listingId": lid, "isin": isin, "mics": list(tries), "currency": VENUES[mic]})
    return out


# Recovery is opt-in for these two EOD jobs. Other callers still use the
# original priced_elsewhere() gate. A secondary-market close is not an
# official primary close, and a holiday does not make it overdue.
RECOVERY_VENUES = {"XOSL": "Oslo", "XCSE": "Copenhagen", "XHEL": "Helsinki", "XSTO": "Stockholm"}
RECOVERY_BUDGET = 8


def _day(value):
    try:
        parsed = date.fromisoformat(value)
        return parsed if parsed.isoformat() == value else None
    except (ValueError, TypeError):
        return None


def _bar(row):
    values = [row.get(k) for k in ("open", "high", "low", "close")]
    return (all(type(v) in (int, float) and 0 < v <= 1e12 for v in values)
            and values[2] <= min(values[0], values[3]) <= max(values[0], values[3]) <= values[1])


def plan(candidates, inventory, priced, now, *, signals, cboe, directory):
    """Keep missing listings first. Use only exact retained Cboe observations for fallback."""
    from collections import Counter
    from price_freshness import session_day, venue_completed_date

    scanned = {r["ticker"] for r in signals["companies"] if r.get("priceStatus") != "unavailable"
               and type(r.get("close")) in (int, float) and r["close"] > 0}
    excluded = {event["listingId"] for c in directory["companies"] for event in c.get("listingEvents", [])
                if event.get("status") != "active"}
    member = Counter(i for c in directory["companies"] if c.get("kind") == "listed" for i in c["listingIds"])
    listed = {c["id"]: c for c in directory["companies"] if c.get("kind") == "listed"}
    retained = {r["listingId"]: r for r in cboe.get("retained", [])}
    frequency = Counter(r["listingId"] for group in ("rows", "retained") for r in cboe.get(group, []))
    exact = Counter((t["isin"], inventory[t["listingId"]]["mic"]) for t in candidates)
    session = _day(cboe.get("session"))
    out = []
    for t in candidates:
        lid = t["listingId"]
        item = inventory[lid]
        mic = item["mic"]
        if (lid in scanned or lid in excluded or member[lid] != 1 or exact[t["isin"], mic] != 1
                or item.get("id", lid) != lid):
            continue
        venue = RECOVERY_VENUES.get(mic)
        if lid not in priced and not frequency[lid]:
            target = dict(t, mic=mic)
            if "mics" in t:
                target["mics"] = [mic]
            if venue:
                target["through"] = venue_completed_date(venue, now)
            out.append(target)
            continue
        row = retained.get(lid)
        if not venue or not row or frequency[lid] != 1 or not session or session > now.date():
            continue
        seen = _day(row.get("date"))
        currency = t["currency"]
        issuer = listed.get(lid, {})
        if (cboe.get("schemaVersion") != 1 or cboe.get("source") != "Cboe Europe"
                or not seen or seen > session or not session_day(venue, seen) or not _bar(row)
                or row.get("inventoryIsin") != t["isin"] or item.get("isin") != t["isin"]
                or (issuer and (issuer.get("isin") != t["isin"] or issuer.get("mic") != mic))
                or row.get("mic") != mic or row.get("currency") != currency):
            continue
        latest = venue_completed_date(venue, now)
        if row["date"] >= latest:
            continue
        target = dict(t, recoveryAfter=row["date"], through=latest, mic=mic)
        if "mics" in t:
            target["mics"] = [mic]
        out.append(target)
    return out


# Two reviewed primary Paris lines only. This is not a live target allowlist.
_PARIS_REVIEW = {
    "ref:XPAR:BNP": ("FR0000131104", "BBG000BBXJ95"),
    "ref:XPAR:TTE": ("FR0000120271", "BBG000C1M4K8"),
}


def review_paris_recovery(inventory, registry, priced, now, *, signals, cboe, directory, previous):
    """Simulate the existing supplemental queue in memory. No URLs or orderable targets."""
    from price_freshness import session_day, venue_completed_date

    if now.tzinfo is None:
        raise ValueError("Expected timestamp with offset")
    now = now.astimezone(timezone.utc)
    if not date(2026, 12, 2) <= now.date() <= date(2027, 1, 31):
        raise ValueError("Outside reviewed cash calendar")
    day = _day(cboe.get("session"))
    through = venue_completed_date("Paris", now)
    if not isinstance(cboe.get("generated"), str):
        raise ValueError("No dated Cboe snapshot")
    generated = datetime.fromisoformat(cboe["generated"])
    if not isinstance(previous, dict) or previous.get("source") != "Euronext" or previous.get("schemaVersion") != 1:
        raise ValueError("Expected Euronext snapshot")
    if (cboe.get("source") != "Cboe Europe" or type(cboe.get("schemaVersion")) is not int
            or cboe["schemaVersion"] != 1 or generated.tzinfo is None or generated > now
            or not day or day > generated.date() or not session_day("Paris", day)
            or cboe["session"] != through or venue_completed_date("Paris", generated) != through):
        raise ValueError("Expected the latest completed Cboe session")
    candidates = targets(inventory, registry, set())
    base = plan(candidates, inventory, priced, now, signals=signals, cboe=cboe, directory=directory)
    saved = previous_rows(base, previous, now.date())
    due = [t for t in base if "through" not in t or saved.get(t["listingId"], {}).get("date", "") < t["through"]]
    ordinary = {t["listingId"] for t in base}
    available = {t["listingId"] for t in candidates}
    def disputed(row):
        return (row.get("verified", True) is not True or row.get("revoked", False) is not False
                or row.get("active", True) is not True or row.get("held", False) is not False
                or row.get("status", "active") not in ("active", "verified", "listed"))

    held = {}
    for lid, (isin, figi) in _PARIS_REVIEW.items():
        if lid in ordinary:
            held[lid] = "already_planned"
            continue
        item = inventory.get(lid, {})
        issuers = [r for r in directory["companies"] if r.get("id") == lid or
                   lid in r.get("listingIds", []) or (r.get("isin"), r.get("mic")) == (isin, "XPAR")]
        entry = issuers[0] if len(issuers) == 1 else {}
        alias = entry.get("aliases")
        if (lid not in available or lid not in priced or item.get("id") != lid or
                any(disputed(r) for r in (item, entry, registry.get(lid) or {})) or
                item.get("identityStatus") != "isin_and_mic" or
                item.get("figi") != figi or item.get("isin") != isin or item.get("mic") != "XPAR" or
                sum(r.get("mic") == "XPAR" and r.get("isin") == isin for r in inventory.values()) != 1 or
                sum(r.get("figi") == figi for r in inventory.values()) != 1 or
                entry.get("figi", figi) != figi or entry.get("kind") != "listed" or
                entry.get("id") != lid or entry.get("listingIds") != [lid] or
                entry.get("mic") != "XPAR" or entry.get("isin") != isin or entry.get("currency", "EUR") != "EUR" or
                not isinstance(alias, list) or figi not in alias or isin not in alias or
                any(e.get("listingId") == lid and e.get("status") != "active"
                    for issuer in directory["companies"] for e in issuer.get("listingEvents", []))):
            held[lid] = "identity_or_status"
            continue
        if (any(r["ticker"] == lid for r in signals["companies"])
                or any(r["listingId"] == lid for r in previous["rows"])):
            held[lid] = "check_existing_source"
            continue
        observations = [r for r in cboe["rows"] + cboe["retained"]
                        if r["listingId"] == lid or (r.get("mic"), r.get("inventoryIsin")) == ("XPAR", isin)]
        row = observations[0] if len(observations) == 1 else {}
        seen = _day(row.get("date"))
        if (row not in cboe["retained"] or row.get("listingId") != lid or row.get("inventoryIsin") != isin
                or row.get("isin", isin) != isin or row.get("figi", figi) != figi
                or row.get("mic") != "XPAR" or row.get("currency") != "EUR" or not _bar(row)
                or not seen or not date(2026, 12, 1) <= seen < day or not session_day("Paris", seen)
                or disputed(row) or row.get("sessionComplete", True) is not True or row.get("priceStatus", "retained") != "retained"):
            held[lid] = "no_exact_overdue_row"
            continue
        due.append(dict(listingId=lid, recoveryAfter=row["date"], through=through))
    ordered = ordered_recovery(due, now.date())
    queue = [r["listingId"] for r in ordered]
    review = [lid for lid in _PARIS_REVIEW if lid in queue and lid not in held]
    return {"through": through, "queue": queue, "review": review, "held": held,
            "deferred": [lid for lid in _PARIS_REVIEW if lid not in held and lid not in queue],
            "requests": 0, "activation": False}


def planned_targets(inventory, registry, priced, now, select, root=ROOT):
    def read(name):
        return json.loads((root / "data" / name).read_text(encoding="utf-8"))

    return plan(select(inventory, registry, set()), inventory, priced, now,
                signals=read("signals.json"), cboe=read("cboe-eod-closes-v1.json"),
                directory=read("company-directory-v1.json"))


def eligible_bars(t, bars):
    """Never promote an incomplete session or compare against a known closed day."""
    if not bars or "through" not in t:
        return bars
    from price_freshness import session_day
    valid = [r for r in bars if _day(r.get("date")) and r["date"] <= t["through"]
             and session_day(RECOVERY_VENUES[t["mic"]], _day(r["date"])) and _bar(r)]
    return valid if valid and valid[0]["date"] > t.get("recoveryAfter", "") else []


def ordered_recovery(want, today):
    """Eight supplemental requests at most, with a rotating slot even when older symbols fail."""
    regular = [t for t in want if "recoveryAfter" not in t]
    stale = sorted((t for t in want if "recoveryAfter" in t),
                   key=lambda t: (t["recoveryAfter"], t["listingId"]))
    if len(stale) <= RECOVERY_BUDGET:
        return regular + stale
    slot = (today.toordinal() // 7 * 5 + today.weekday()) % len(stale)
    rotating = stale.pop(slot)
    return regular + stale[:RECOVERY_BUDGET - 1] + [rotating]


def previous_rows(want, previous, today):
    rows = {}
    known = {t["listingId"]: t for t in want}
    if not previous:
        return rows
    if previous.get("source") != "Euronext" or previous.get("schemaVersion") != 1:
        raise ValueError("unexpected Euronext snapshot")
    for r in previous["rows"]:
        lid = r["listingId"]
        target = known.get(lid)
        if not target:
            continue
        stored = _day(r.get("date"))
        if (lid in rows or not stored or not 0 <= (today - stored).days <= RETAIN_DAYS
                or r.get("isin") != target["isin"] or r.get("mic") not in target["mics"]
                or r.get("currency") != target["currency"] or not _bar(r) or not eligible_bars(target, [r])):
            if lid in rows:
                raise ValueError("duplicate saved Euronext listing")
            continue
        rows[lid] = r
    return rows


def collect(want: list[dict], today: date, fetcher=fetch, pause: float = 0.5) -> tuple[list[dict], list[str]]:
    rows, failed = [], []
    for t in want:
        got, mic = [], None
        for m in t["mics"]:
            try:
                got = fetcher(t["isin"], m, today)
            except Exception:  # network errors: keep the old row, try again tomorrow
                got = []
            time.sleep(pause)
            if got:
                mic = m
                break
        got = eligible_bars(t, got) if mic == t.get("mic", mic) else []
        if not got or got[0]["date"] > today.isoformat() or not _bar(got[0]):
            failed.append(t["listingId"])
            continue
        last = got[0]
        row = {"listingId": t["listingId"], "isin": t["isin"], "mic": mic,
               "currency": t.get("currency") or VENUES[mic], **last,
               "sourceUrl": PAGE.format(isin=t["isin"], mic=mic)}
        if len(got) > 1:
            row["previous"] = {"date": got[1]["date"], "close": got[1]["close"]}
            row["changePct"] = round((last["close"] / got[1]["close"] - 1) * 100, 2)
        rows.append(row)
    return rows, failed


def merge(new: list[dict], previous: dict | None, failed: list[str], today: date) -> list[dict]:
    by = {r["listingId"]: r for r in new}
    cutoff = (today - timedelta(days=RETAIN_DAYS)).isoformat()
    for r in (previous or {}).get("rows", []):
        if r["listingId"] in failed and r["listingId"] not in by and r.get("date", "") >= cutoff:
            by[r["listingId"]] = r | {"priceStatus": "retained"}
    return sorted(by.values(), key=lambda r: r["listingId"])


def document(rows: list[dict], now: datetime) -> dict:
    return {"schemaVersion": 1, "source": "Euronext", "sourceUrl": "https://live.euronext.com/",
            "notice": NOTICE, "generated": now.strftime("%Y-%m-%dT%H:%M:%SZ"),
            "session": max((r["date"] for r in rows), default=None), "rows": rows,
            "coverage": {"listings": len(rows), "retained": sum(1 for r in rows if r.get("priceStatus") == "retained")}}


def priced_elsewhere(root: Path = ROOT) -> set[str]:
    out = set()
    signals = json.loads((root / "data/signals.json").read_text(encoding="utf-8"))
    out |= {c["ticker"] for c in signals.get("companies", []) if c.get("spark")}
    cboe = json.loads((root / "data/cboe-eod-closes-v1.json").read_text(encoding="utf-8"))
    out |= {r["listingId"] for r in cboe.get("rows", []) + cboe.get("retained", [])}
    return out


def refresh(want, previous, today, fetcher=fetch, pause=0.5):
    old = previous_rows(want, previous, today)
    due = [t for t in want if "through" not in t or old.get(t["listingId"], {}).get("date", "") < t["through"]]
    ordered = ordered_recovery(due, today)
    fresh, failed = collect(ordered, today, fetcher, pause)
    by = {lid: row | {"priceStatus": "retained"} for lid, row in old.items()}
    for row in fresh:
        lid = row["listingId"]
        prior = old.get(lid)
        if prior and (prior["date"] > row["date"] or (prior["date"] == row["date"] and
                any(prior[k] != row[k] for k in ("open", "high", "low", "close")))):
            failed.append(lid)
            continue
        by[lid] = row
    return sorted(by.values(), key=lambda r: r["listingId"]), failed


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--write", action="store_true")
    args = ap.parse_args()
    from cboe_public import tracked
    from registry_isin import isin_map
    now = datetime.now(timezone.utc)
    want = planned_targets(tracked(), isin_map(), priced_elsewhere(), now, targets)
    previous = json.loads(OUT.read_text(encoding="utf-8")) if OUT.exists() else None
    rows, failed = refresh(want, previous, now.date())
    doc = document(rows, now)
    print("EURONEXT_CLOSES " + json.dumps({"targets": len(want), "priced": len(rows) - doc["coverage"]["retained"], "failed": failed}), flush=True)
    if args.write and doc["rows"]:
        OUT.write_text(json.dumps(doc, indent=1, ensure_ascii=False) + "\n", encoding="utf-8")



# Separate private research input. No calls from the public close collector.
OSLO_PILOTS = {
    "ref:XOSL:EQNR": "NO0010096985", "ref:XOSL:DNB": "NO0010161896",
    "ref:XOSL:MOWI": "NO0003054108", "ref:XOSL:TEL": "NO0010063308",
    "ref:XOSL:ORK": "NO0003733800",
}


def _history_rows(payload, isin, sessions):
    """Select by date before parsing prices. The download can exceed the URL window."""
    if type(payload) is not bytes or not 0 < len(payload) <= 512 * 1024:
        raise ValueError("history size")
    lines = [s.strip() for s in payload.decode("utf-8-sig").splitlines() if s.strip()]
    if len(lines) < 4 or lines[2].strip('"') != isin:
        raise ValueError("history identity")
    selected = {}
    placeholders = set()
    header = [col.strip('"') for col in lines[3].split(";")]
    for line in lines[4:]:
        stamp = line.split(";", 1)[0]
        if not re.fullmatch(r"[0-9]{2}/[0-9]{2}/[0-9]{4}", stamp):
            raise ValueError("unclassified history day")
        day = datetime.strptime(stamp, "%d/%m/%Y").date().isoformat()
        if not sessions[0] <= day <= sessions[-1]:
            continue
        if line.count(";") != lines[3].count(";"):
            raise ValueError("shifted history columns")
        if day not in sessions:
            # Euronext can include a dated no-trade line on an Oslo holiday.
            # Never treat a zero count as a price or discard a trading day.
            fields = line.split(";")
            # Some closed-session lines carry a reference Close with zero
            # open, high, low, last, volume, trade count, turnover and VWAP.
            # Never consume the reference value as an observed session.
            empty = fields[1:] == ["-"] * 5 + ["0"] * 3 + ["-"]
            reference = (len(fields) == 10
                         and all(re.fullmatch(r"0+(?:[.,]0+)?", v) for v in fields[1:5] + fields[6:])
                         and re.fullmatch(r"[0-9]+(?:[.,][0-9]+)?", fields[5]))
            if (day in placeholders or day not in {"2026-12-24", "2026-12-25", "2026-12-31", "2027-01-01"}
                    or header[6:] != ["Number of Shares", "Number of Trades", "Turnover", "vwap"]
                    or not (empty or reference)):
                raise ValueError("unexpected closed session row")
            placeholders.add(day)
            continue
        if day in selected:
            raise ValueError("duplicate history day")
        selected[day] = line
    if len(selected) != len(sessions):
        raise ValueError("incomplete history window")
    # parse() checks header, ISIN and positive, bounded OHLC. No silent skips
    # are allowed here, including invalid rows followed by valid duplicates.
    bars = parse("\n".join(lines[:4] + list(selected.values())), isin)
    bars.reverse()
    if [b["date"] for b in bars] != sessions or not all(_bar(b) and b["close"] < 1e12 for b in bars):
        raise ValueError("invalid history window")
    return [{"date": b["date"], "close": b["close"]} for b in bars]


def private_lumi_review(recovery, admissions, grid, oslo, records, instrument, download, *, now):
    """Check supplied evidence only. No planner, downloader or publication hook.

    Rebuild PRICE17 from the reviewed inputs, then require a separate verified
    instrument record from the exact product page. A product URL or the CSV
    alone cannot prove class, trading currency or permission. Return no bars.
    """
    from urllib.parse import urlsplit
    from daily_price_coverage_v105 import review_venue_routes
    from price_freshness import session_day, venue_completed_date

    lid = "registry:XOSL:BBG00Z5NB325"
    isin, mic = "NO0010927288", "MERK"
    if not isinstance(now, datetime) or now.utcoffset() != timedelta(0):
        raise ValueError("UTC review clock required")
    today = now.date()
    if not date(2026, 12, 15) <= today <= date(2027, 1, 31):
        raise ValueError("review Oslo calendar before extending this check")
    report = review_venue_routes(recovery, admissions, grid, oslo, records)
    scanned = datetime.fromisoformat(report["scannedAt"].replace("Z", "+00:00"))
    matches = [r for r in report["rows"] if r["id"] == lid]
    if (scanned > now or scanned.astimezone(timezone.utc).date() != today
            or len(matches) != 1 or matches[0]["nextCheck"] != "providerReview"):
        raise ValueError("current PRICE17 segment review required")
    route = matches[0]["route"]
    identity = dict(listingId=lid, issuer="LUMI EDUCATION GROUP AS", isin=isin, mic="XOSL",
                    segmentMic=mic, exchangeSymbol="LUMI", currency="NOK",
                    shareClass="ordinary", checkedAt=today.isoformat())
    page = PAGE.format(isin=isin, mic=mic)
    if (route != dict(identity, source=route["source"])
            or urlsplit(route["source"]).path.rstrip("/") == urlsplit(page).path
            or instrument != dict(identity, instrumentId=isin+"-"+mic,
                                  source=page, status="verified_current")):
        raise ValueError("independent Lumi instrument evidence required")

    start = today - timedelta(days=14)
    url = URL.format(isin=isin, mic=mic, start=start.isoformat(), end=today.isoformat())
    required = {"requestedUrl", "responseUrl", "redirected", "status", "retrievedAt", "body"}
    if (not isinstance(download, dict) or set(download) != required
            or download["requestedUrl"] != url or download["responseUrl"] != url
            or download["status"] != 200 or download["redirected"] is not False):
        raise ValueError("unexpected MERK response")
    stamp = download["retrievedAt"]
    through = venue_completed_date("Oslo", now)
    if (not isinstance(stamp, datetime) or stamp.utcoffset() != timedelta(0)
            or stamp.date() != today or stamp > now or venue_completed_date("Oslo", stamp) != through):
        raise ValueError("stale or premature download")

    # The provider can return years of rows for a two-week URL. Inspect only
    # the dated window. Never substitute the preceding session for a missing close.
    body = download["body"]
    if type(body) is not bytes or not 0 < len(body) <= 512 * 1024:
        raise ValueError("unexpected response size")
    lines = [s.strip() for s in body.decode("utf-8-sig").splitlines() if s.strip()]
    columns = ["Date", "Open", "High", "Low", "Last", "Close",
               "Number of Shares", "Number of Trades", "Turnover", "vwap"]
    if (len(lines) < 5 or lines[2].strip('"') != isin
            or [x.strip('"') for x in lines[3].split(";")] != columns):
        raise ValueError("unexpected MERK file")
    seen = set()
    selected = None
    for line in lines[4:]:
        cells = line.split(";")
        day = datetime.strptime(cells[0], "%d/%m/%Y").date()
        if day.strftime("%d/%m/%Y") != cells[0] or day > today:
            raise ValueError("invalid or future day")
        if day < start:
            continue
        if day in seen or len(cells) != len(columns):
            raise ValueError("duplicate or misaligned session")
        seen.add(day)
        if not session_day("Oslo", day) or day.isoformat() > through:
            if cells[6:8] != ["0", "0"]:
                raise ValueError("trade outside completed sessions")
            continue
        if day.isoformat() == through:
            if not all(re.fullmatch(r"[1-9][0-9]*", v) for v in cells[6:8]):
                raise ValueError("missing volume or trade count")
            selected = line
    if selected is None:
        raise ValueError("no close for the last completed Oslo session")
    _history_rows(("\n".join(lines[:4] + [selected])).encode(), isin, [through])
    return {"listingId": lid, "segmentMic": mic, "session": through,
            "nextCheck": "permission", "rights": report["rights"]}


def private_oslo_history(downloads, *, now):
    """Trusted in-memory responses keyed by listing. Return private input and
    a digest to convey separately. Never send these to the website or a log.
    """
    import hashlib
    from zoneinfo import ZoneInfo
    from price_freshness import previous_session

    oslo = ZoneInfo("Europe/Oslo")
    if not isinstance(now, datetime) or now.utcoffset() != timedelta(0):
        raise ValueError("history clock")
    day = now.astimezone(oslo).date()
    if not date(2026, 12, 29) <= day <= date(2027, 1, 31):
        raise ValueError("review Oslo calendar")
    sessions = []
    for _ in range(30):
        day = previous_session("Oslo", day)
        sessions.append(day.isoformat())
    sessions.reverse()
    if type(downloads) is not dict or set(downloads) != set(OSLO_PILOTS):
        raise ValueError("history universe")
    listings = []
    for key, isin in OSLO_PILOTS.items():
        url = URL.format(isin=isin, mic="XOSL", start=sessions[0], end=sessions[-1])
        item = downloads[key]
        if (type(item) is not dict or set(item) != {"sourceUrl", "retrievedAt", "currency", "body"}
                or item["sourceUrl"] != url or item["currency"] != VENUES["XOSL"]):
            raise ValueError("history source")
        stamp = item["retrievedAt"]
        if not isinstance(stamp, datetime) or stamp.utcoffset() != timedelta(0) or stamp > now:
            raise ValueError("history acquisition time")
        local = stamp.astimezone(oslo)
        if (local.date().isoformat(), local.hour) < (sessions[-1], 17):
            raise ValueError("premature history")
        listings.append(dict(listingId=key, isin=isin, mic="XOSL", currency="NOK",
                             sourceUrl=url, retrievedAt=stamp.isoformat(),
                             observations=_history_rows(item["body"], isin, sessions)))
    raw = json.dumps(dict(schemaVersion=1, source="Euronext", basis="official_close",
                          listings=listings), allow_nan=False, sort_keys=True, separators=(",", ":"))
    return raw, hashlib.sha256(raw.encode()).hexdigest()


if __name__ == "__main__":
    main()
