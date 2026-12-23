"""Daily OHLC for London and SIX listings from Cboe UK (CHIX book) public minute trade files.

Cboe publishes the CEUX (EU) book as one daily file but the CHIX (UK) book only as minute files,
under the same delayed-data folder. London (GBP) and Swiss (CHF) lines trade on CHIX, not CEUX.
This reads the minute files for one completed session, keeps lit continuous-book trades
(CHIX, CLOB, MONE, no flags but ALGO), drops cancelled and amended trades, and returns one
end-of-day row per listing in the same shape as the CEUX rows. Raw trades are never kept.
Same policy as CEUX: Cboe Europe Data Policy, end-of-day data, Cboe named as source.
"""
from __future__ import annotations

import csv
import io
import re
from collections import defaultdict
from concurrent.futures import ThreadPoolExecutor
from datetime import date, datetime, timedelta, timezone
from decimal import Decimal
from urllib.error import HTTPError
from urllib.request import Request, urlopen

from exchange_identity import valid_isin

UK_CCY = {"XLON": "GBP", "XSWX": "CHF"}
BASE = "https://cdn.cboe.com/data/europe/equities/delayed_data/eqt_trade_CHIX/{folder}/minute/eqt_trade_CHIX_{day}_{hhmm}.csv"
AGENT = "Nordl Stockwatch research (+https://stocks.nordl.dev/)"
MAX_FILE = 16 * 1024 * 1024
MIN_FILES = 100  # a normal session has about 510 minute files


def folder_of(ceux_url: str) -> str:
    m = re.fullmatch(r"https://cdn[.]cboe[.]com/data/europe/equities/delayed_data/eqt_trade_CEUX/([a-z0-9]+)/daily/"
                     r"eqt_trade_CEUX_[0-9]{8}_daily[.]csv", ceux_url)
    if not m:
        raise ValueError("CEUX daily file required")
    return m[1]


def minute_urls(folder: str, session: date) -> list[str]:
    day = session.strftime("%Y%m%d")
    return [BASE.format(folder=folder, day=day, hhmm=f"{h:02d}{m:02d}") for h in range(7, 17) for m in range(60)]


def fetch(url: str) -> str | None:
    try:
        with urlopen(Request(url, headers={"User-Agent": AGENT, "Accept-Encoding": "identity"}), timeout=30) as r:
            if r.status != 200 or r.geturl() != url:
                return None
            raw = r.read(MAX_FILE + 1)
    except HTTPError as e:
        if e.code in (403, 404):
            return None
        raise
    if len(raw) > MAX_FILE:
        raise ValueError("minute file size")
    return raw.decode("utf-8-sig")


def targets(inventory: list[dict]) -> dict[tuple[str, str], str]:
    """(ISIN, currency) -> listing id, for London and SIX listings with a unique exact identity."""
    pairs = defaultdict(list)
    for r in inventory:
        mic, isin = r.get("mic"), r.get("isin") or ""
        if mic in UK_CCY and valid_isin(isin):
            pairs[(isin, UK_CCY[mic])].append(r["id"])
    return {k: v[0] for k, v in pairs.items() if len(v) == 1}


def _stamp(v: str) -> datetime:
    if not re.fullmatch(r"\d{4}-\d\d-\d\d[ T]\d\d:\d\d:\d\d\.\d{6}Z?", v):
        raise ValueError("timestamp")
    return datetime.fromisoformat(v.removesuffix("Z")).replace(tzinfo=timezone.utc)


def daily_rows(texts: list[str], wanted: dict[tuple[str, str], str], known: dict[str, dict],
               session: date, now: datetime) -> tuple[list[dict], set[str]]:
    trades, cancel, blocked = {}, set(), set()
    for text in texts:
        for f in csv.reader(io.StringIO(text, newline="")):
            f = [x.strip() for x in f]
            if len(f) != 12 or f[0].lower().startswith("update"):
                continue
            t, isin, price, ccy, notation, qty, venue, system, pub, pubvenue, tid, flags = f
            ident = wanted.get((isin, ccy))
            if not ident:
                continue
            key = (venue, tid)
            tags = {x.strip() for x in flags.split(",") if x.strip()}
            if tags & {"CANC", "AMND"}:
                cancel.add(key)
                blocked.add(ident)
                continue
            if venue != "CHIX" or pubvenue != "CHIX" or system != "CLOB" or notation != "MONE" or tags - {"ALGO"}:
                continue
            try:
                trade, publication = _stamp(t), _stamp(pub)
                if trade.date() != session or not trade <= publication <= now - timedelta(minutes=15):
                    continue
                if not re.fullmatch(r"\d+(?:\.\d+)?", price) or not re.fullmatch(r"\d+(?:\.\d+)?", qty):
                    raise ValueError("number")
                p, q = Decimal(price), Decimal(qty)
                if p <= 0 or q <= 0:
                    raise ValueError("number")
            except (ValueError, ArithmeticError):
                blocked.add(ident)
                continue
            value = (ident, trade, p)
            if key in trades and trades[key] != value:
                blocked.add(ident)
                continue
            trades[key] = value
    by = defaultdict(list)
    for k, (i, t, p) in trades.items():
        if k not in cancel and i not in blocked:
            by[i].append((t, p))
    isin_of = {i: k for k, i in wanted.items()}
    rows = []
    for i, rs in sorted(by.items()):
        first, last = min(t for t, _ in rs), max(t for t, _ in rs)
        opens, closes = {p for t, p in rs if t == first}, {p for t, p in rs if t == last}
        if len(opens) != 1 or len(closes) != 1:
            blocked.add(i)
            continue
        q = lambda v: str(v.quantize(Decimal("0.0001")))
        isin, ccy = isin_of[i]
        rows.append({"listingId": i, "isin": isin, "mic": known[i]["mic"], "executionMic": "CHIX", "currency": ccy,
                     "date": str(session), "open": q(next(iter(opens))), "high": q(max(p for _, p in rs)),
                     "low": q(min(p for _, p in rs)), "close": q(next(iter(closes))), "eligibleTradeCount": len(rs),
                     "kind": "observed_chix_clob_daily_ohlc", "officialClose": False})
    return rows, blocked


def collect(ceux_url: str, inventory: list[dict], now: datetime, workers: int = 8) -> list[dict]:
    """End-of-day rows for London and SIX listings for the CEUX file's session; [] when CHIX is unavailable."""
    session = datetime.strptime(re.search(r"_([0-9]{8})_daily[.]csv$", ceux_url)[1], "%Y%m%d").date()
    wanted = targets(inventory)
    if not wanted:
        return []
    with ThreadPoolExecutor(workers) as pool:
        texts = [t for t in pool.map(fetch, minute_urls(folder_of(ceux_url), session)) if t]
    print(f"CBOE_UK_MINUTE_FILES {len(texts)}", flush=True)
    if len(texts) < MIN_FILES:
        return []
    rows, blocked = daily_rows(texts, wanted, {r["id"]: r for r in inventory}, session, now)
    print(f"CBOE_UK_ROWS {len(rows)} blocked {len(blocked)}", flush=True)
    return rows
