"""End-of-day closes from EODHD for tracked Nasdaq Nordic listings missing a current price.

EODHD's free plan (owner decision 20 Dec 2026): 20 API calls a day, one year of daily history. One
call returns a whole exchange's symbol list (with ISINs) and one call returns a listing's daily bars.
Symbols are matched by exchange, share-class ISIN and currency and the matches are kept in data/eodhd-symbols-v1.json, so a
symbol list is fetched at most once a week per exchange, and only while a target is unmatched.
Missing listings have priority. Rotate overdue Cboe matches in the remaining budget,
including failed attempts in the rotation. A listing not refreshed keeps its last row
(up to 30 days).

The key is read from STOCKWATCH_EODHD_API_KEY. EODHD takes it only as a query parameter, so request
URLs are never printed or logged, and errors are reported without them. Without a key the script
does nothing.

    STOCKWATCH_EODHD_API_KEY=... python scripts/nordic_closes.py --write
"""
from __future__ import annotations

import argparse
import json
import math
import re
from collections import defaultdict
import os
import time
import urllib.error
import urllib.parse
import urllib.request
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

from exchange_identity import valid_isin
from euronext_closes import eligible_bars, planned_targets

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "data/nordic-closes-v1.json"
SYMBOLS = ROOT / "data/eodhd-symbols-v1.json"
API = "https://eodhd.com/api/"
AGENT = "Nordl Stockwatch (+https://stocks.nordl.dev/)"
# MIC -> (EODHD exchange code, trading currency). First North trades on the same EODHD exchanges.
EXCHANGES = {"XSTO": ("ST", "SEK"), "FNSE": ("ST", "SEK"), "XHEL": ("HE", "EUR"), "FNFI": ("HE", "EUR"),
             "XCSE": ("CO", "DKK"), "FNDK": ("CO", "DKK")}
CALL_BUDGET = 18          # of 20 a day, leaving room for a manual re-run
LIST_EVERY_DAYS = 7
RETAIN_DAYS = 30
NOTICE = ("End-of-day close for the date shown, from EODHD (source: EODHD). Collected once a day for Nasdaq "
          "Nordic listings with missing or overdue coverage. Not a live quote.")


class OverLimit(Exception):
    """EODHD answered 402 or 429. Stop requests for this run."""


def _get(path: str, key: str, params: dict):
    url = API + path + "?" + urllib.parse.urlencode({**params, "api_token": key, "fmt": "json"})
    req = urllib.request.Request(url, headers={"User-Agent": AGENT})
    try:
        with urllib.request.urlopen(req, timeout=60) as r:
            raw = r.read(64 * 1024 * 1024 + 1)
    except urllib.error.HTTPError as e:
        if e.code in (402, 429):
            raise OverLimit() from None
        raise ValueError("HTTP %d" % e.code) from None
    except (urllib.error.URLError, OSError):
        raise ValueError("connection") from None
    if len(raw) > 64 * 1024 * 1024:
        raise ValueError("response size")
    return json.loads(raw)


def fetch_list(exchange: str, key: str) -> list:
    return _get("exchange-symbol-list/" + exchange, key, {})


def fetch_bars(code: str, key: str, today: date) -> list:
    return _get("eod/" + urllib.parse.quote(code), key,
                {"from": (today - timedelta(days=14)).isoformat(), "to": today.isoformat()})


def targets(inventory: dict[str, dict], registry: dict[str, dict], priced: set[str]) -> list[dict]:
    out = []
    for lid, r in sorted(inventory.items()):
        mic = r.get("mic")
        if lid in priced or mic not in EXCHANGES:
            continue
        ex, ccy = EXCHANGES[mic]
        reg = registry.get(lid) or {}
        isin = r.get("isin") or reg.get("isin")
        if (not valid_isin(isin) or reg.get("isin", isin) != isin or reg.get("registryMic", mic) != mic
                or reg.get("currency", ccy) != ccy or r.get("currency", ccy) != ccy
                or (r.get("figi") and reg.get("figi", r["figi"]) != r["figi"])):
            continue
        out.append({"listingId": lid, "mic": mic, "isin": isin, "exchange": ex, "currency": ccy})
    return out


def _code_ok(code, exchange):
    return isinstance(code, str) and bool(re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_-]{0,40}\." + exchange, code))


def _matches(listing, want, exchange):
    """Match both directions: reject ambiguous classes and reused provider codes."""
    by_isin, by_code = defaultdict(set), defaultdict(set)
    for row in listing if isinstance(listing, list) else []:
        if not isinstance(row, dict) or not isinstance(row.get("Code"), str):
            continue
        code = row["Code"] + "." + exchange
        if not _code_ok(code, exchange):
            continue
        pair = (row.get("Isin"), row.get("Currency"))
        if all(isinstance(value, str) for value in pair):
            by_isin[pair].add(code)
            by_code[code].add(pair)
        else:
            by_code[code].add(None)
    matched, ambiguous = {}, set()
    for t in want:
        if t["exchange"] != exchange:
            continue
        codes = by_isin[t["isin"], t["currency"]]
        if len(codes) == 1 and len(by_code[next(iter(codes))]) == 1:
            matched[t["listingId"]] = next(iter(codes))
        elif codes:
            ambiguous.add(t["listingId"])
    return matched, ambiguous


def match(listing: list, want: list[dict], exchange: str) -> dict[str, str]:
    return _matches(listing, want, exchange)[0]


def _day(value):
    try:
        day = date.fromisoformat(value)
        return day if day.isoformat() == value else None
    except (TypeError, ValueError):
        return None


def parse(bars: list, today: date) -> list[dict]:
    rows = {}
    for bar in bars if isinstance(bars, list) else []:
        if not isinstance(bar, dict) or any(isinstance(bar.get(k), bool) for k in ("open", "high", "low", "close")):
            continue
        day = _day(bar.get("date"))
        if day is None or not 0 <= (today - day).days <= RETAIN_DAYS:
            continue
        try:
            o, h, lo, c = (float(bar[k]) for k in ("open", "high", "low", "close"))
        except (KeyError, TypeError, ValueError, OverflowError):
            continue
        if not (0 < lo <= c <= h and lo <= o <= h and math.isfinite(h)):
            continue
        volume = bar.get("volume")
        row = {"date": day.isoformat(), "open": o, "high": h, "low": lo, "close": c,
               "volume": volume if type(volume) in (int, float) and 0 <= volume < math.inf else None}
        if day in rows and row != rows[day]:
            return []  # never compare two bars for the same day
        rows[day] = row
    return [rows[day] for day in sorted(rows, reverse=True)]


def _same_listing(row, target):
    return all(row.get(k) == target[k] for k in ("listingId", "mic", "isin", "currency"))


def _saved(previous, targets_by_id, today):
    saved = {}
    for row in (previous or {}).get("rows", []):
        target = targets_by_id.get(row.get("listingId"))
        if (target and _same_listing(row, target) and _code_ok(row.get("symbol"), target["exchange"])
                and eligible_bars(target, parse([row], today))):
            if target["listingId"] in saved:
                raise ValueError("duplicate saved Nordic listing")
            saved[target["listingId"]] = row
    return saved


def _cache_ok(entry, target, saved, today):
    """Old caches lack a MIC and currency. Require corroboration by the prior exact quote."""
    if not isinstance(entry, dict):
        return False
    matched = _day(entry.get("matched"))
    code = entry.get("code")
    if (not matched or matched > today or not _code_ok(code, target["exchange"])
            or entry.get("exchange", target["exchange"]) != target["exchange"]
            or entry.get("isin") != target["isin"] or (saved and saved["symbol"] != code)):
        return False
    if "mic" not in entry and "currency" not in entry:
        return bool(saved)
    return entry.get("mic") == target["mic"] and entry.get("currency") == target["currency"]


def review_symbol_leads(leads, as_of: date, root=ROOT, *, evidence=None, full_lists=None):
    """Offline diagnostics only. Accept private hypotheses in memory, return no quotes or usable targets."""
    from registry_isin import review_registry_lead, review_dated_evidence, review_firds_evidence

    def unique(pairs):
        obj = dict(pairs)
        if len(obj) != len(pairs):
            raise ValueError("Duplicate key in review evidence")
        return obj

    def read(name):
        try:
            return json.loads((root / "data" / name).read_text(encoding="utf-8"), object_pairs_hook=unique)
        except (OSError, ValueError):
            return None

    inventory = read("listing-coverage-v1.json")
    registry = read("registry-isin-v1.json")
    cache = read("eodhd-symbols-v1.json")
    if not isinstance(leads, list) or not all(isinstance(row, dict) for row in leads):
        raise ValueError("Expected an array of private listing leads")
    if evidence is not None:
        if not isinstance(evidence, list) or len(evidence) != len(leads):
            raise ValueError("Evidence must have one input per lead")
        # A reused exchange ticker for different ISINs cannot be resolved by order.
        claims, figis = defaultdict(set), defaultdict(set)
        for i, proof in enumerate(evidence):
            notice = proof.get("notice") if isinstance(proof, dict) else None
            if isinstance(notice, dict) and isinstance(notice.get("ticker"), str):
                claims[str(notice.get("mic")), notice["ticker"].replace(" ", "")].add(i)
            # Cross-check the mapping response too. A FIRDS receipt may have
            # no notice and a mapped ticker must never mask a reused FIGI.
            lookup = proof.get("lookup") if isinstance(proof, dict) else None
            hits = lookup.get("data") if isinstance(lookup, dict) else None
            if isinstance(hits, list):
                for hit in hits:
                    if isinstance(hit, dict) and isinstance(hit.get("ticker"), str):
                        claims[str(leads[i].get("mic")), hit["ticker"].replace(" ", "")].add(i)
                    if isinstance(hit, dict) and isinstance(hit.get("figi"), str):
                        figis[hit["figi"]].add(i)
        reused = {i for group in figis.values() if len(group) > 1 for i in group}
        ambiguous = {i for group in claims.values() if len(group) > 1 for i in group}

    results = []
    for i, row in enumerate(leads):
        lid = row.get("listingId")
        if evidence is None:
            identity = review_registry_lead(row, inventory, registry, as_of)
        elif i in ambiguous:
            identity = "ambiguous_ticker"
        elif i in reused:
            identity = "ambiguous_leads"
        elif isinstance(evidence[i], dict) and "firds" in evidence[i]:
            identity = review_firds_evidence(row, inventory, registry, as_of, evidence[i])
        else:
            identity = review_dated_evidence(row, inventory, registry, as_of, evidence[i])
        venue = EXCHANGES.get(row.get("mic")) if isinstance(row.get("mic"), str) else None
        if not venue:
            identity = "unsupported_venue"
        elif row.get("currency") != venue[1]:
            identity = "currency_conflict"
        elif identity not in ("invalid_lead", "ambiguous_ticker", "ambiguous_leads") and sum(
                r.get("listingId") == lid or r.get("figi") == row["figi"] or
                (r.get("mic"), r.get("isin")) == (row["mic"], row["isin"]) for r in leads) > 1:
            identity = "ambiguous_leads"
        symbol = "identity_required"
        result = {"listingId": lid, "identity": identity,
                  "collectionAllowed": False, "pricePublicationAllowed": False}
        if identity == "identity_matched":
            if full_lists is None:
                symbol = _review_cached_symbol(row, cache, as_of)
            elif not evidence or not isinstance(evidence[i], dict) or "firds" not in evidence[i]:
                symbol = "identity_required"
            else:
                receipt = full_lists.get(venue[0]) if isinstance(full_lists, dict) else None
                symbol = _review_full_symbol(row, receipt, cache, as_of)
        elif identity == "historical_notice":
            # Check if the cache contains corroboration, never promote it.
            result["historicalCacheCheck"] = _review_cached_symbol(row, cache, as_of)
        results.append(dict(result, symbol=symbol))
    return results


def _review_full_symbol(lead, receipt, cache, as_of):
    """Compare a supplied whole exchange list in memory. No fetch or usable code output.

    The caller must supply a count and scope from the original unfiltered response.
    Optional MIC, ShareClass and Active require independent confirmation. Never
    synthesize them from the lead, the provider suffix or the reference ticker.
    """
    ex = EXCHANGES[lead["mic"]][0]
    if (not isinstance(receipt, dict)
            or set(receipt) != {"url", "checkedAt", "complete", "filtered", "total", "rows"}
            or receipt["url"] != API + "exchange-symbol-list/" + ex
            or receipt["complete"] is not True or receipt["filtered"] is not False
            or not isinstance(receipt["rows"], list) or type(receipt["total"]) is not int
            or not 0 < receipt["total"] == len(receipt["rows"]) <= 100000):
        return "incomplete_list"
    checked = _day(receipt["checkedAt"])
    if not checked or not 0 <= (as_of - checked).days < LIST_EVERY_DAYS:
        return "list_review_due"
    # Count both directions before filtering currency, type or trading status.
    # Even a delisted or incomplete sibling can reveal a reassigned code.
    hits = []
    for row in receipt["rows"]:
        if (not isinstance(row, dict) or not isinstance(row.get("Code"), str)
                or not row["Code"].strip() or row["Code"] != row["Code"].strip()
                or "Isin" not in row or (row["Isin"] is not None and not isinstance(row["Isin"], str))):
            return "incomplete_list"
        if (row["Isin"] or "").strip().upper() == lead["isin"]:
            hits.append(row)
    if not hits:
        return "no_confirmed_symbol"
    row = hits[0]
    if len(hits) > 1 or sum(
            r["Code"].casefold() == row["Code"].casefold() for r in receipt["rows"]) != 1:
        return "ambiguous_symbol"
    # Reject unknown or differently cased fields rather than silently ignoring
    # a second claim (for instance Active=True alongside suspended=True).
    supported = {"Code", "Name", "Country", "Exchange", "Currency", "Type", "Isin",
                 "MIC", "ShareClass", "Active", "FIGI", "LEI", "Status"}
    holds = {"Suspended", "Blocked", "Reassigned", "Expired", "Withdrawn", "Terminated", "Delisted"}
    code = row["Code"] + "." + ex
    if (row.keys() - supported - holds or not _code_ok(code, ex) or lead.get("symbol", code) != code
            or row["Isin"] != lead["isin"] or row.get("Currency") != lead["currency"]
            or row.get("Type") != "Common Stock" or row.get("Exchange", ex) != ex
            or row.get("MIC", lead["mic"]) != lead["mic"]
            or row.get("ShareClass", lead.get("shareClass")) != lead.get("shareClass")
            or row.get("FIGI", lead["figi"]) != lead["figi"] or row.get("LEI", lead["lei"]) != lead["lei"]
            or row.get("Active", True) is not True or row.get("Status", "active") != "active"
            or any(row.get(k, False) is not False for k in holds)):
        return "symbol_conflict"

    # Existing positive or contradictory evidence cannot be overwritten by
    # an apparently unique result. An empty target cache alone proves nothing.
    cached = _review_cached_symbol(dict(lead, symbol=code), cache, as_of)
    if cached not in ("symbol_matched", "no_confirmed_symbol"):
        return cached
    if _day(cache["exchanges"][ex]) > checked:
        return "list_review_due"
    for lid, prior in cache["symbols"].items():
        if lid != lead["listingId"] and (not isinstance(prior, dict)
                or str(prior.get("code")).casefold() == code.casefold()
                or prior.get("figi") == lead["figi"]
                or (prior.get("mic"), prior.get("isin")) == (lead["mic"], lead["isin"])):
            return "ambiguous_symbol"
    # ST, HE and CO also cover First North. The ordinary symbol list alone
    # does not attest the segment, share class or active status.
    if not {"MIC", "ShareClass", "Active"} <= row.keys() or row["ShareClass"] is None:
        return "symbol_candidate_only"
    return "symbol_matched"


def _review_cached_symbol(lead, cache, as_of):
    """Check the current exchange-list snapshot only. A reference ticker cannot fill a gap."""
    if (not isinstance(cache, dict) or cache.get("schemaVersion") != 1
            or cache.get("source") != "EODHD exchange symbol lists, matched by ISIN"
            or not isinstance(cache.get("symbols"), dict) or not isinstance(cache.get("exchanges"), dict)):
        return "missing_snapshot"
    lid = lead["listingId"]
    ex = EXCHANGES[lead["mic"]][0]
    checked = _day(cache["exchanges"].get(ex))
    if not checked or not 0 <= (as_of - checked).days < LIST_EVERY_DAYS:
        return "list_review_due"
    symbols = cache["symbols"]
    if lid not in symbols:
        return "no_confirmed_symbol"
    entry = symbols[lid]
    if (not _cache_ok(entry, dict(lead, exchange=ex), None, as_of)
            or entry.get("matched") != checked.isoformat() or entry.get("unconfirmed", False) is not False
            or any(key in entry and entry[key] != lead.get(key) for key in ("figi", "shareClass", "listingId"))
            or ("symbol" in lead and lead["symbol"] != entry["code"])):
        return "symbol_conflict"
    for other, candidate in symbols.items():
        if other == lid:
            continue
        if (not isinstance(candidate, dict) or candidate.get("code") == entry["code"]
                or candidate.get("figi") == lead["figi"]
                or (candidate.get("isin"), candidate.get("mic")) == (lead["isin"], lead["mic"])):
            return "ambiguous_symbol"
    return "symbol_matched"


def run(want: list[dict], symbols: dict, previous: dict | None, key: str, today: date,
        get_list=fetch_list, get_bars=fetch_bars, pause: float = 1.0) -> tuple[list[dict], dict, dict]:
    """Rotate oldest first. Count attempts, including failed and rate-limited requests."""
    wanted = {t["listingId"]: t for t in want}
    old = _saved(previous, wanted, today)
    cache, exchanges = dict(symbols.get("symbols", {})), dict(symbols.get("exchanges", {}))
    for lid, target in wanted.items():
        if not _cache_ok(cache.get(lid), target, old.get(lid), today):
            cache.pop(lid, None)
    calls, failed, stopped, reasons = 0, [], False, {}
    spent = symbols.get("calls", 0) if symbols.get("callDate") == today.isoformat() else 0
    if type(spent) is not int or not 0 <= spent <= CALL_BUDGET:
        raise ValueError("invalid daily request count")
    quota = symbols.get("callDate") == today.isoformat() and symbols.get("quotaBlocked") is True
    stopped = quota
    by, requested, revoked = {}, set(), set()
    for recovery in (False, True):
        # A symbol-list failure in the spare round cannot block a missing listing.
        batch = {lid: t for lid, t in wanted.items() if ("recoveryAfter" in t) == recovery}
        if not batch:
            continue
        for ex in sorted({t["exchange"] for lid, t in batch.items()
                          if lid not in cache or cache[lid].get("unconfirmed") is True}):
            checked = _day(exchanges.get(ex))
            if stopped or calls + spent >= CALL_BUDGET or (checked and 0 <= (today - checked).days < LIST_EVERY_DAYS):
                continue
            calls += 1
            try:
                listing = get_list(ex, key)
                if not isinstance(listing, list) or not any(
                        isinstance(r, dict) and isinstance(r.get("Code"), str)
                        and _code_ok(r["Code"] + "." + ex, ex) and valid_isin(r.get("Isin"))
                        and isinstance(r.get("Currency"), str) and re.fullmatch(r"[A-Z]{3}", r["Currency"])
                        for r in listing):
                    raise ValueError("unusable symbol list")
            except (OverLimit, ValueError) as error:
                stopped = True
                quota = isinstance(error, OverLimit)
                for lid, t in wanted.items():
                    if t["exchange"] == ex and (lid not in cache or cache[lid].get("unconfirmed") is True):
                        reasons[lid] = "quota" if quota else "list_failed"
                break
            exchanges[ex] = today.isoformat()
            matched, ambiguous = _matches(listing, want, ex)
            # A spare-round list can contradict a quote already fetched in round one.
            # Only positive evidence about a stored code can withdraw the last row.
            identities = defaultdict(set)
            for entry in listing:
                if (isinstance(entry, dict) and isinstance(entry.get("Code"), str)
                        and valid_isin(entry.get("Isin")) and isinstance(entry.get("Currency"), str)
                        and re.fullmatch(r"[A-Z]{3}", entry["Currency"])):
                    identities[entry["Code"] + "." + ex].add((entry["Isin"], entry["Currency"]))
            for lid, t in wanted.items():
                if t["exchange"] != ex:
                    continue
                prior = cache.pop(lid, {})
                code = matched.get(lid)
                if lid in old and identities.get(old[lid]["symbol"], set()) - {(t["isin"], t["currency"])}:
                    revoked.add(lid)
                if lid in by and by[lid]["symbol"] != code:
                    by.pop(lid)
                    reasons[lid] = "symbol_changed"
                if lid not in matched:
                    # Absence from a partial list cannot revoke a dated observation.
                    # A changed ISIN, currency, ambiguous class or reused code can.
                    if (prior and lid in old and lid not in ambiguous and not any(
                            isinstance(r, dict) and (r.get("Isin") == t["isin"]
                            or str(r.get("Code")) + "." + ex == prior["code"]) for r in listing)):
                        cache[lid] = dict(prior, unconfirmed=True)
                    reasons[lid] = "ambiguous" if lid in ambiguous else "no_symbol"
                    continue
                cache[lid] = {"code": matched[lid], "isin": t["isin"], "mic": t["mic"],
                              "currency": t["currency"], "matched": today.isoformat()}
                if code in requested:
                    cache[lid]["attempted"] = today.isoformat()
                elif prior.get("code") == code and _day(prior.get("attempted")):
                    cache[lid]["attempted"] = prior["attempted"]
            time.sleep(pause)

        codes = defaultdict(list)
        for lid in wanted.keys() & cache.keys():
            codes[cache[lid]["code"]].append(lid)
        for ids in codes.values():
            if len(ids) > 1:
                for lid in ids:
                    cache.pop(lid, None)
                    by.pop(lid, None)
                    reasons[lid] = "ambiguous"

        def priority(lid):
            tried = _day(cache.get(lid, {}).get("attempted"))
            return (tried if tried and tried <= today else date.min,
                    old.get(lid, {}).get("date", batch[lid].get("recoveryAfter", "")), lid)

        order = sorted(batch, key=priority)
        for lid in order:
            if lid in reasons:
                continue
            if lid in old and old[lid]["date"] == batch[lid].get("through"):
                reasons[lid] = "current"
                continue
            if stopped or calls + spent >= CALL_BUDGET:
                reasons[lid] = "deferred"
                continue
            if lid not in cache or cache[lid].get("unconfirmed") is True:
                reasons[lid] = "awaiting_list"
                continue
            t, code = wanted[lid], cache[lid]["code"]
            if code in requested or cache[lid].get("attempted") == today.isoformat():
                reasons[lid] = "already_attempted"
                continue
            requested.add(code)
            cache[lid] = dict(cache[lid], attempted=today.isoformat())
            calls += 1
            try:
                got = eligible_bars(t, parse(get_bars(code, key, today), today))
            except OverLimit:
                reasons[lid] = "quota"
                stopped = quota = True
                continue
            except ValueError:
                got = []
            time.sleep(pause)
            if (got and lid in old and got[0]["date"] == old[lid]["date"]
                    and any(got[0][k] != old[lid][k] for k in ("open", "high", "low", "close"))):
                reasons[lid] = "conflicting_close"
                failed.append(lid)
                continue
            if not got or (lid in old and got[0]["date"] < old[lid]["date"]):
                reasons[lid] = "older_close" if got else "no_bars"
                failed.append(lid)
                continue
            row = {"listingId": lid, "mic": t["mic"], "isin": t["isin"], "symbol": code,
                   "currency": t["currency"], **got[0], "sourceUrl": "https://eodhd.com/financial-summary/" + code}
            if len(got) > 1:
                row["previous"] = {"date": got[1]["date"], "close": got[1]["close"]}
                row["changePct"] = round((got[0]["close"] / got[1]["close"] - 1) * 100, 2)
            by[lid] = row
    fresh = len(by)
    for lid, row in old.items():
        if lid not in by and lid not in revoked and row["symbol"] == cache.get(lid, {}).get("code"):
            by[lid] = row | {"priceStatus": "retained"}
    stats = {"targets": len(want), "matched": sum(not cache[lid].get("unconfirmed") for lid in wanted.keys() & cache.keys()), "refreshed": fresh,
             "retained": len(by) - fresh, "calls": calls, "failed": failed, "stoppedEarly": stopped or "deferred" in reasons.values(),
             "skipped": reasons, "revoked": sorted(revoked)}
    updated = {"exchanges": exchanges, "symbols": cache, "callDate": today.isoformat(), "calls": spent + calls}
    if quota:
        updated["quotaBlocked"] = True
    return sorted(by.values(), key=lambda r: r["listingId"]), updated, stats


def document(rows: list[dict], now: datetime) -> dict:
    return {"schemaVersion": 1, "source": "EODHD", "sourceUrl": "https://eodhd.com/", "notice": NOTICE,
            "generated": now.strftime("%Y-%m-%dT%H:%M:%SZ"), "session": max((r["date"] for r in rows), default=None),
            "rows": rows, "coverage": {"listings": len(rows), "retained": sum(1 for r in rows if r.get("priceStatus") == "retained")}}


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--write", action="store_true")
    args = ap.parse_args()
    key = os.environ.get("STOCKWATCH_EODHD_API_KEY", "").strip()
    if not key:
        print("NORDIC_CLOSES {\"status\": \"not_configured\"}", flush=True)
        return
    from cboe_public import tracked
    from registry_isin import isin_map
    from us_closes import priced_elsewhere
    now = datetime.now(timezone.utc)
    want = planned_targets(tracked(), isin_map(), priced_elsewhere(), now, targets)
    previous = json.loads(OUT.read_text(encoding="utf-8")) if OUT.exists() else None
    symbols = json.loads(SYMBOLS.read_text(encoding="utf-8")) if SYMBOLS.exists() else {}
    rows, symbols, stats = run(want, symbols, previous, key, now.date())
    print("NORDIC_CLOSES " + json.dumps(stats), flush=True)
    # An empty collection is not evidence that the whole prior dataset should disappear.
    if args.write and want:
        SYMBOLS.write_text(json.dumps({"schemaVersion": 1, "source": "EODHD exchange symbol lists, matched by ISIN",
                                       **symbols}, indent=1, sort_keys=True) + "\n", encoding="utf-8")
        prior_ids = {r.get("listingId") for r in (previous or {}).get("rows", [])}
        if rows or (prior_ids and prior_ids.issubset(stats["revoked"])):
            OUT.write_text(json.dumps(document(rows, now), indent=1, ensure_ascii=False) + "\n", encoding="utf-8")


if __name__ == "__main__":
    main()
