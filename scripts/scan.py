"""Scan the watchlist and emit signals.

Two rules govern what counts as a signal, and both exist to stop this becoming
a noise generator:

1. Everything is measured against the instrument's own recent behaviour. A 4%
   move means nothing for a small-cap biotech and a lot for a utility, so moves
   are scored in standard deviations rather than percent. Volume is scored
   against a rolling *median*, because a mean that includes last week's spike
   quietly raises the bar for noticing the next one.

2. A disclosure only matters if it is new. Every run records what it has already
   seen, so a headline is reported once and then stops shouting.
"""
from __future__ import annotations

import json
import os
import re
import statistics
from collections import Counter
import sys
import unicodedata
from datetime import datetime, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
import feed                                                      # noqa: E402
import sources                                                   # noqa: E402
import translate as translate_module                              # noqa: E402
from translate import Translator                                  # noqa: E402
from last_known import load,company_row,context_rows,dated,numeric,recover_previous
import source_telemetry                                            # noqa: E402
from price_freshness import comparison_date,price_quality,market_session_baseline,venue_completed_date,prior_comparison_date,session_day,CALENDAR_VERSION,coverage_date,valid_move
from news_quality import identity_evidence
from price_quality_diagnostics import outcome as price_outcome,summarize as price_diagnostics
from venue_session_probe import SessionProbe
source_telemetry.install(sources)

ROOT = Path(__file__).resolve().parent.parent
DATA = ROOT / "data"
# Committed with the results, not ignored. The runner is thrown away between
# scans, so a seen-list that only exists on disk is empty at the start of every
# run - which made every story new every hour. Harmless on the page, where it
# only lights a marker, and not harmless at all once a notification is wired to
# it: nineteen alerts, nineteen of them "new", twelve times a day.
SEEN_PATH = DATA / "seen.json"
OUT_PATH = DATA / "signals.json"
CONTEXT_PATH = DATA / "context.json"

# Thresholds. Deliberately not tuned - nothing here has been backtested yet, so
# these are starting points to be measured, not settings that are known to work.
RVOL_ALERT = 2.5          # times the 20-day median volume
MOVE_SIGMA = 2.0          # standard deviations of daily return
BASELINE_DAYS = 20
# Materiality and source quality are weighed separately in sources.py; see
# worth_alerting there for why a single summed threshold could not work.
NEWS_MAX_AGE_H = 48       # older than this is history, not an alert
NEWS_PER_TICKER = 6       # enough to read under a company, not a flood
# A story worth reading under a company is not automatically worth interrupting
# someone for. Four accounts of one oil alliance belong on the page together;
# only the one that names the event belongs in a notification.
ALERT_MATERIAL = 2
# The signals panel is a summary, not an archive. Everything it leaves out is
# still on the page, under the company it belongs to.
MAX_ALERTS_SHOWN = 40

# Disclosed short positions move in steps of a tenth of a percent, and the
# reporting floor is half a percent, so a shift of this size is somebody taking
# or closing a real position rather than noise.
SHORT_MOVE = 0.4
# Positions only change when someone crosses a threshold, so the register is
# full of entries last touched months ago. Without this, every scan would
# rediscover the same old change and call it news.
SHORT_MAX_AGE_DAYS = 6
NEWS_PER_LOCALE = 40      # how deep to read each language's feed
# SHARED_MIN, below, replaced a similarity threshold that could not work.
MAX_SEEN = 4000

# Disclosures a company is obliged to file but which carry no information. Left
# visible in the data and kept out of alerts, because a feed that shouts about
# daily buyback tallies trains you to stop reading it.
ROUTINE = (
    "buy-back", "buyback", "tilbakekj", "acquisition of own shares",
    "egne aksjer", "nokkelinformasjon", "nøkkelinformasjon",
    "finansiell kalender", "financial calendar", "share capital and votes",
    "aksjekapital og stemmer", "weekly report", "ukesrapport",
    "rentefastsettelse", "interest rate fixing", "raentefastsaettelse",
    "coupon fixing", "flagging", "mandatory notification",
)


def is_routine(title: str) -> bool:
    lowered = title.lower()
    # Ownership-threshold and PDMR notices are material even though their
    # generic filing labels contain routine markers such as "flagging" or
    # "mandatory notification". Keep these in the regulated-disclosure feed.
    ownership_or_pdmr = any(marker in lowered for marker in (
        "major holding", "major holdings", "notification of major holdings",
        "major shareholder notification", "flagging notification", "flaggemelding",
        "melding om flaggepliktig", "flaggningsmeddelande", "storaktionærmeddelelse",
        "liputusilmoitus", "ilmoitus huomattavasta omistusosuudesta",
        "primary insider", "pdmr", "person discharging managerial responsibilities",
        "primærinnsider", "primarinnsider", "primärinsider",
        "mandatory notification of trade by primary insider",
    ))
    if ownership_or_pdmr:
        return False
    return any(marker in lowered for marker in ROUTINE)


def load_watchlist() -> list[dict]:
    return json.loads((ROOT / "watchlist.json").read_text(encoding="utf-8"))["tickers"]


def load_seen() -> set[str]:
    if SEEN_PATH.exists():
        return set(json.loads(SEEN_PATH.read_text(encoding="utf-8")))
    return set()


def save_seen(seen: set[str]) -> None:
    DATA.mkdir(exist_ok=True)
    SEEN_PATH.write_text(json.dumps(sorted(seen)[-MAX_SEEN:]), encoding="utf-8")


def score(bars: list[dict]) -> dict | None:
    """Relative volume and a volatility-normalised return for the latest bar."""
    if len(bars) < BASELINE_DAYS + 2:
        return None

    latest, prior = bars[-1], bars[-2]
    # Both prices come from adjacent bars in the very same listing response.
    # Never reverse-engineer a close from rounded percentages or spark points.
    if (any(not dated(b.get("date")) or not numeric(b.get("close")) or b["close"] <= 0
            for b in (latest, prior)) or prior["date"] >= latest["date"]):
        return None
    history = bars[-(BASELINE_DAYS + 1):-1]

    volumes = [b["volume"] for b in history if b["volume"]]
    median_volume = statistics.median(volumes) if volumes else 0
    rvol = latest["volume"] / median_volume if median_volume else 0

    returns = []
    for a, b in zip(history, history[1:]):
        if a["close"]:
            returns.append((b["close"] - a["close"]) / a["close"])
    sigma = statistics.pstdev(returns) if len(returns) > 2 else 0
    change = (latest["close"] - prior["close"]) / prior["close"] if prior["close"] else 0
    z = change / sigma if sigma else 0

    return {
        "date": latest["date"],
        "close": latest["close"],
        "previous": {"date": prior["date"], "close": prior["close"]},
        "changePct": round(change * 100, 2),
        "sigma": round(z, 2),
        "volume": latest["volume"],
        "medianVolume": int(median_volume),
        "rvol": round(rvol, 2),
    }


# --- telling one story from another -------------------------------------------
# Comparing headlines by shared words does not work here, and the failure is
# measurable: "SEB upgrades Sandvik to buy" and "Sandvik climbs after SEB
# upgrade" - the same event - overlap 0.077, exactly as much as Infineon's
# acquisition overlaps its guidance cut, which are different events. No
# threshold separates those, so the comparison itself had to change.
#
# Four changes, each aimed at a case that was getting it wrong:
#   accent folding   so "Vaar" and "Vår" are one word, and Norwegian headlines
#                    tokenise at all - the old [a-zA-Z] pattern dropped them
#   stemming         so "upgrades" and "upgrade" meet
#   synonyms         so "raises outlook" and "lifts guidance" meet
#   drop the subject every headline from a per-company query names the company,
#                    so the name says nothing about which story this is
#
# And two vetoes, because the errors are not symmetric: a surviving duplicate
# costs a line, a wrong merge deletes a story you needed to see.
#
# Known limit: English and Norwegian headlines with no shared cognate - "Q2
# results beat expectations" against "kvartalsresultat over forventningene" -
# are not matched. That needs a dictionary. It fails toward showing both.

STOP = {"with","from","that","this","into","over","after","will","than","have",
        "been","more","said","says","about","their","they","its","for","and",
        "the","are","was","were","has","new","not","but","all","can"}

def fold(text):
    """Accent-fold so Norwegian and its transliteration meet: vår/vaar -> var."""
    t = unicodedata.normalize("NFKD", text.lower())
    t = "".join(c for c in t if not unicodedata.combining(c))
    return t.replace("ø","o").replace("æ","ae").replace("ß","ss").replace("aa","a")

# Suffixes safe to remove from a word of any length.
_SUFFIX = ("ingen", "ing", "ene", "ed", "en")

# These need length behind them. Swedish, Norwegian and Danish attach the
# definite article to the noun, so "kvartal" and "kvartalet" are one word - two
# Swedish reports of one chairman-fee cut stayed separate until "-et" came off.
# But "-et" also ends "target", "market" and "budget", and "-er" ends "order".
# The Scandinavian compounds that carry the article are long; the English words
# they collide with are six letters or fewer.
_SUFFIX_LONG = ("erna", "arna", "arne", "ion", "et", "er")
_LONG_FROM = 7


def stem(w):
    """Plural first, then at most one further suffix.

    The order is what makes this idempotent. Stripping suffixes in a single
    undifferentiated pass gives one word two stems - "orders" loses its "s" and
    stops at "order", while "order" goes on to lose "er" and reaches "ord".
    Repeating the pass instead is worse: "raises" would fall through "rais" to
    "rai" while "raise" stops at "rais". Taking the plural off first means both
    forms enter the second stage identical, so they must leave it identical.
    """
    if len(w) > 3 and w.endswith("s"):
        w = w[:-1]
        if len(w) > 3 and w.endswith("ie"):        # companies -> company
            w = w[:-2] + "y"
    pool = (_SUFFIX_LONG + _SUFFIX) if len(w) >= _LONG_FROM else _SUFFIX
    for suf in pool:
        if len(w) - len(suf) >= 3 and w.endswith(suf):
            w = w[:-len(suf)]
            break
    # A silent trailing 'e' survives on one side only: 'upgrades' -> 'upgrad'
    # but 'upgrade' -> 'upgrade'. Drop it from both.
    return w[:-1] if len(w) >= 5 and w.endswith("e") else w


# The same event gets reported in different words. These are the equity-news
# synonyms frequent enough to be worth collapsing, so that "raises outlook" and
# "lifts guidance" reduce to the same tokens.
#
# Written as whole words, not stems, and put through the stemmer below. Hand
# written stems rot: nine of them were silently unreachable, and "stans" - the
# stem of Norwegian "stanser" - is not even its own stem. Words cannot rot,
# because the stemmer is the same one the headlines go through.
# Named, because the polarity veto below has to refer to them and a loose
# string drifted once already: the canon was renamed and the veto kept looking
# for the old token, silently merging a guidance raise with a guidance cut.
RAISE, CUT = "raise", "cut"

SYNONYM_WORDS = {
    RAISE: ("lifts", "hikes", "boosts", "upgrades", "increases", "raises",
              "hever", "oppjusterer", "hojer", "hoyer", "okar", "oker",
              "hojner"),
    CUT: ("lowers", "slashes", "reduces", "downgrades", "trims", "cutter",
          "kutter", "nedjusterer", "senker", "sanker", "saenker", "sanka",
          "reduserer", "reducerer", "minskar"),
    "guidance": ("outlook", "forecast", "prognose", "utsikter", "guidance"),
    "acq": ("acquires", "acquisition", "takeover", "buyout", "merger",
            "oppkjop", "kjoper", "koper", "forvarv", "overtagelse"),
    "stop": ("halts", "suspends", "shutdown", "closes", "stanser", "stenger",
             "stopper", "lukker"),
    "split": ("separation", "separates", "demerger", "spinoff", "delning",
              "utskillelse"),
    "earnings": ("profit", "results", "quarter", "resultat", "kvartal",
                 "rapport", "earnings"),
}

# Built by running every word through the same stemmer the headlines use, so a
# key cannot be unreachable by construction.
SYNONYM = {stem(fold(w)): canon
           for canon, words in SYNONYM_WORDS.items() for w in words}


def tokens(title):
    out = set()
    for word in re.findall(r"[a-z0-9]{3,}", fold(title)):
        if word in STOP:
            continue
        root = stem(word)
        out.add(SYNONYM.get(root, root))
    return out

def distinctive(title, subject):
    """Drop the company's own name. Every headline from a per-company query
    mentions it, so it says nothing about which story this is."""
    drop = tokens(subject) | {"group","asa","ab","nv","plc","technologies","aktiebolag"}
    return tokens(title) - drop

SHARED_MIN = 2

# Two vetoes, because a wrong merge is worse than a duplicate: a duplicate
# wastes a line, a wrong merge deletes a story you needed to see.

def _proper(title, subject):
    """Capitalised words that are not the company and not sentence-initial.
    Place and entity names: Tertre, Sluiskil, Balder, C2i."""
    drop = tokens(subject)
    found = set()
    for word in re.findall(r"[A-Za-zÀ-ÿ0-9]+", title):
        if word[:1].isupper() and len(word) >= 3:
            token = stem(fold(word))
            if token not in drop and token not in STOP:
                found.add(token)
    return found


def _opposed(a, b):
    """A guidance raise and a guidance cut are never the same story, however
    much wording they share."""
    return (RAISE in a and CUT in b) or (CUT in a and RAISE in b)


def same_story(title, others, subject):
    mine = distinctive(title, subject)
    if len(mine) < SHARED_MIN:
        return False
    my_names = _proper(title, subject)
    for other in others:
        theirs = distinctive(other, subject)
        if len(mine & theirs) < SHARED_MIN or _opposed(mine, theirs):
            continue
        their_names = _proper(other, subject)
        # Both name places or entities, and none in common: different events.
        if my_names and their_names and not (my_names & their_names):
            continue
        return True
    return False


def hours_old(published: str) -> float:
    """Google News gives RFC 822 dates. Anything unparseable is treated as old."""
    from email.utils import parsedate_to_datetime
    try:
        when = parsedate_to_datetime(published)
    except Exception:                                            # noqa: BLE001
        return 1e6
    if when.tzinfo is None:
        when = when.replace(tzinfo=timezone.utc)
    return (datetime.now(timezone.utc) - when).total_seconds() / 3600


def ticker_from_title(title: str) -> str | None:
    """MFN puts the ticker in the headline rather than a field: 'PNO: Q2 report'."""
    match = re.match(r"^([A-Z0-9\-]{2,10}):", title.strip())
    return match.group(1) if match else None


def locales_for(entry: dict, extra: list[str]) -> list[str]:
    """Which languages to ask about this company in.

    Its home market always, because that is where it is covered first and in
    most detail. English always, because that is where the wires are. Anything
    else the watchlist asks for.
    """
    return sources.primary_locales(entry, extra)


def spark(bars: list[dict], points: int = 30) -> list[float]:
    """Closes for a sparkline."""
    return [round(b["close"], 4) for b in bars[-points:] if b["close"]]


def web_story_association(ticker, company_name, original_title, translated_title=None):
    """Candidate news identity before alerts; never pretend the source is a filing."""
    return identity_evidence({
        'ticker':ticker, 'name':company_name, 'type':'news',
        'match':'name_mentioned', 'headline':original_title,
        'english':translated_title
    })


def filing_entry(item, watchlist):
    """Use a source-provided Oslo issuer code; never confuse shared symbols across venues."""
    explicit = str(item.get("issuerCode") or "").strip().upper()
    primary = item.get("source") == "newsweb"
    candidates = [e for e in watchlist if not primary or e["ticker"].endswith(".OL")]
    if primary and explicit:
        matches = [e for e in candidates if e["ticker"].split(".")[0].upper() == explicit]
        return (matches[0], explicit) if len(matches)==1 else (None,None)
    for code in (str(item.get("issuer") or "").strip().upper(), ticker_from_title(item.get("title") or "")):
        if not code:
            continue
        matches = [e for e in candidates if e["ticker"].split(".")[0].upper() == code]
        if len(matches) == 1:
            return matches[0], None
        if len(matches) > 1:
            return None, None
    return None, None


def market_baseline(companies, previous, now):
    """Headline market move: (median, sample size, session, carried-from).

    While the day's sessions are still open the rows already carry intraday
    bars, so the last completed session has too few rows of its own. Then the
    previous scan's baseline is kept when it is for exactly that session,
    marked with the scan it came from; otherwise the move stays missing.
    """
    market, size, session = market_session_baseline(companies, now)
    expected = coverage_date({"companies":companies},now)
    if market is not None and session == expected:
        return market, size, session, None
    prior_pct = previous.get("marketPct")
    if (type(prior_pct) in (int, float) and previous.get("marketComparisonDate") == expected
            and isinstance(previous.get("marketSampleSize"), int) and previous["marketSampleSize"] >= 10):
        return prior_pct, previous["marketSampleSize"], expected, previous.get("marketBaselineCarriedFrom") or previous.get("generated")
    return None, size if session == expected else 0, expected, None


def reference_symbols(root):
    """Only attach reviewed links to unchanged registry records. No quote requests."""
    rows = load(root / "data" / "listing-coverage-v1.json").get("records", [])
    known = {r["id"]: r for r in rows}
    refs = json.loads((root / "scripts" / "reference-symbols.json").read_text(encoding="utf8"))
    return {r["listingId"]: {k: v for k, v in r.items() if k != "listingId"} for r in refs
            if all(known.get(r["listingId"], {}).get(k) == r[k] for k in ("name", "mic"))}


def main() -> int:
    from publish_data import refresh_scan_news
    refresh_scan_news()
    config = json.loads((ROOT / "watchlist.json").read_text(encoding="utf-8"))
    watchlist = config["tickers"]
    extra = config.get("extraLocales", [])
    seen = load_seen()
    now = datetime.now(timezone.utc)
    translator = Translator()

    print(f"Scanning {len(watchlist)} tickers at {now:%Y-%m-%d %H:%M} UTC")

    # --- prices ---------------------------------------------------------
    companies: list[dict] = []
    previous=load(OUT_PATH)
    prior={r["ticker"]:r for r in previous.get("companies",[]) if r.get("ticker")}
    close_seeds=load(ROOT / "scripts" / "previous-close-seeds.json")
    movement_seeds=load(ROOT / "scripts" / "last-valid-movement-seeds.json")
    stamp=now.isoformat(timespec="seconds")
    price_reasons={}
    session_probe=SessionProbe(comparison_date(now))
    for entry in watchlist:
        fresh=None
        data=None
        measured=None
        price_error=False
        try:
            data=sources.chart(entry["ticker"])
            measured=score(data["bars"]) if data and data.get("ticker")==entry["ticker"] else None
            if measured:
                fresh={"ticker":entry["ticker"],"name":entry.get("name",entry["ticker"]),"sector":entry.get("sector",""),"exchange":data["exchange"],"currency":data["currency"],"thin":bool(entry.get("thin")),"spark":spark(data["bars"]),"stories":[],**{k:entry[k] for k in ("isin","mic") if entry.get(k)},**measured}
        except Exception as error:
            price_error=True
            print(f"  ! {entry['ticker']}: {type(error).__name__}")
        if fresh:
            fresh["sessionComplete"] = (session_day(fresh["exchange"],datetime.fromisoformat(fresh["date"]).date())
                                        and fresh["date"] <= venue_completed_date(fresh["exchange"], now))
            fresh["comparisonEligible"] = valid_move(data["bars"],fresh["exchange"])
            # Keep intraday quotes intact. Only retain proof of a prior comparison.
            if not fresh["sessionComplete"]:
                prior_day = prior_comparison_date(data["bars"],fresh["exchange"])
                if prior_day:
                    fresh["priorComparisonDate"] = prior_day
        chosen=company_row(entry,fresh,prior.get(entry["ticker"]),now.date().isoformat(),stamp,previous.get("generated"),movement_seeds.get(entry["ticker"]))
        recover_previous(chosen, close_seeds.get(entry["ticker"]))
        companies.append(chosen)
        price_reasons[entry["ticker"]]=price_outcome(entry,data,measured,prior.get(entry["ticker"]),chosen,price_error)
        session_probe.add(entry,data,measured,chosen,price_reasons[entry["ticker"]])

    # The market baseline is the watchlist's own median move. If everything is
    # up three percent, a stock up four has moved one - and that is what counts.
    # Each row counts on the session its own venue has completed (see
    # price_freshness.VENUE_CLOSE); sessions are never pooled.
    market, sample_size, market_session, market_carried = market_baseline(companies,previous,now)
    target = comparison_date(now)
    print(f"  comparable market baseline: {market}, {sample_size} observations on {market_session}")

    alerts: list[dict] = []
    for row in companies:
        comparable = (price_quality(row,target)=="comparable" and row.get("sessionComplete") is True
                      and venue_completed_date(row.get("exchange"),now)==target)
        # Excess moves only against a baseline from the alert gate's own
        # session: a row is never compared with another day's median.
        eligible = comparable and market is not None and market_session == target
        row["marketPct"] = round(market,2) if eligible else None
        row["excessPct"] = round(row["changePct"]-market,2) if eligible else None
        sigma_day = abs(row["changePct"]/row["sigma"]) if row.get("sigma") and row.get("changePct") is not None else 0
        row["excessSigma"] = round(row["excessPct"]/sigma_day,2) if eligible and sigma_day else None
        # Do not mark a price alert seen before the completed-session gate
        # permits it. News collection is independent of this restriction.
        if not eligible:
            continue
        reasons=[]
        if row["rvol"] >= RVOL_ALERT and not row["thin"]:
            reasons.append(f"volume {row['rvol']}x its 20-day median")
        if row["excessSigma"] is not None and abs(row["excessSigma"]) >= MOVE_SIGMA:
            direction = "up" if row["excessSigma"] > 0 else "down"
            reasons.append(f"{direction} {abs(row['excessPct'])}% against a {market:+.2f}% market ({abs(row['excessSigma'])} sigma)")
        if reasons:
            key=f"px:{row['ticker']}:{row['date']}"
            alerts.append({"kind":"price","key":key,"ticker":row["ticker"],"name":row["name"],
                "headline":" and ".join(reasons),"url":f"https://finance.yahoo.com/quote/{row['ticker']}","fresh":key not in seen})
            seen.add(key)

    by_ticker = {c["ticker"]: c for c in companies}

    # --- disclosed short positions ----------------------------------------
    register = sources.short_positions()
    if register:
        print(f"  short register: {len(register)} issuers")
    for entry in watchlist:
        row = by_ticker.get(entry["ticker"])
        if not row:
            continue
        found = sources.match_short(entry.get("name") or entry["ticker"], register)
        if not found or found["percent"] is None:
            continue
        row["short"] = {"percent": found["percent"], "previous": found["previous"],
                        "date": found["date"], "holders": found["holders"],
                        "largest": found.get("largest"),
                        "largestPercent": found.get("largestPercent"),
                        "largestDate": found.get("largestDate"),
                        "isin": found.get("isin")}
        if found["previous"] is None:
            continue
        change = found["percent"] - found["previous"]
        try:
            age = (now.date() - datetime.strptime(found["date"], "%Y-%m-%d").date()).days
        except Exception:                                        # noqa: BLE001
            continue
        if abs(change) < SHORT_MOVE or age > SHORT_MAX_AGE_DAYS:
            continue
        direction = "raised" if change > 0 else "cut"
        key = f"short:{row['ticker']}:{found['date']}:{found['percent']}"
        alerts.append({
            "kind": "short", "key": key, "ticker": row["ticker"],
            "name": row["name"], "lang": "en",
            "headline": (f"short interest {direction} to {found['percent']:.2f}% "
                         f"from {found['previous']:.2f}% of share capital"),
            "url": f"https://ssr.finanstilsynet.no/#/instrument/{found['isin']}"
                   if found.get("isin") else "https://ssr.finanstilsynet.no/",
            "publisher": "Finanstilsynet",
            "material": 3,
            "fresh": key not in seen,
        })
        seen.add(key)

    # --- gather regulated disclosures ------------------------------------
    told: dict[str, list[str]] = {}
    filings = []
    for item in sources.newsweb(120) + sources.mfn(80):
        entry, issuer_code = filing_entry(item, watchlist)
        if not entry or is_routine(item["title"]) or entry["ticker"] not in by_ticker:
            continue
        filings.append((entry, {**item, "verifiedIssuerCode": issuer_code}))

    # --- gather open web, in every language -------------------------------
    # The reading order moves with the hour. Translation is rationed, whoever
    # is read first spends it, and a fixed order would mean the companies at
    # the end of the list are permanently last in the queue.
    rotate = now.hour % len(watchlist)
    order = watchlist[rotate:] + watchlist[:rotate]
    queries = [(e.get("name") or e["ticker"], locales_for(e, extra)) for e in order]
    print(f"  fetching {sum(len(l) for _, l in queries)} feeds "
          f"across {len(queries)} companies")
    search_receipt = {}
    harvest = sources.news_everywhere(queries, count=NEWS_PER_LOCALE,
                                      scan_scope=(order, extra, stamp), audit=search_receipt)
    print(f"  {sum(len(v) for v in harvest.values())} raw items")

    web_candidates: dict[str, list[dict]] = {}
    candidates_to_translate: list[dict] = []
    # Filings first and unconditionally: a company is legally obliged to
    # publish them, so they are the last thing to ration.
    wanted: list[tuple[str, str]] = [
        (item["title"], sources.home_language(entry["ticker"]))
        for entry, item in filings]
    for entry in order:
        ticker = entry["ticker"]
        if ticker not in by_ticker:
            continue
        subject = entry.get("name") or ticker
        keep: list[dict] = []
        within_language: dict[str, list[str]] = {}
        items = sorted(harvest.get(subject, []),
                       key=lambda i: hours_old(i.get("published", "")))
        for item in items:
            if len(keep) >= NEWS_PER_TICKER * 3:
                break
            if hours_old(item.get("published", "")) > NEWS_MAX_AGE_H:
                continue
            if is_routine(item["title"]):
                continue
            # Cheap pass first: duplicates inside one language are recognised
            # without translation, and most duplicates are here.
            same_lang = within_language.setdefault(item["lang"], [])
            if same_story(item["title"], same_lang, subject):
                continue
            same_lang.append(item["title"])
            keep.append(item)
        web_candidates[ticker] = keep
        # Only pay to translate what could actually be shown, best first: the
        # allowance is monthly, and a headline translated and then discarded is
        # a headline that some other company does not get translated at all.
        for item in keep:
            if item["lang"] in translate_module.READABLE:
                continue
            if not sources.worth_translating(item):
                continue
            item["_age"] = hours_old(item.get("published", ""))
            candidates_to_translate.append(item)

    # --- translate once, in batches, before anything needs it -------------
    # Gathering first is what lets the keyed providers batch at all: a cold
    # start is over a thousand headlines, which is twenty requests rather than
    # a thousand. It also means the scan cannot stall halfway through a company
    # waiting on a slow service.
    candidates_to_translate.sort(key=sources.promise)
    wanted.extend((i["title"], i["lang"]) for i in candidates_to_translate)
    translator.warm(wanted)
    if (budgets := translator.budgets()):
        print(f"  {budgets}")

    # --- emit disclosures --------------------------------------------------
    for entry, item in filings:
        ticker = entry["ticker"]
        subject = entry.get("name") or ticker
        lang = sources.home_language(ticker)
        # Filings arrive in Norwegian and English; compare on English so both
        # forms of one filing land together.
        english = translator.english(item["title"], lang)
        compare = english or item["title"]
        prior = told.setdefault(ticker, [])
        if same_story(compare, prior, subject) or compare in prior:
            continue
        prior.append(compare)

        key = f"news:{item['source']}:{item['id']}"
        story = {
            "kind": "disclosure", "key": key,
            "headline": item["title"],
            "english": english if english != item["title"] else None,
            "lang": lang,
            "regulatory": item.get("regulatory"),
            "url": item["url"], "published": item.get("published"),
            "publisher": "Oslo NewsWeb" if item["source"] == "newsweb" else "MFN",
            "sourceIssuer": item.get("verifiedIssuerCode"),
            "sourceFeed": item["source"],
            "material": 3,
            "fresh": key not in seen,
        }
        by_ticker[ticker]["stories"].append(story)
        alerts.append({**story, "ticker": ticker, "name": subject})
        seen.add(key)

    # --- emit open-web stories ---------------------------------------------
    for entry in order:
        ticker = entry["ticker"]
        if ticker not in by_ticker:
            continue
        subject = entry.get("name") or ticker
        accepted = told.setdefault(ticker, [])
        kept = 0
        for item in web_candidates.get(ticker, []):
            if kept >= NEWS_PER_TICKER:
                break
            english = translator.english(item["title"], item["lang"])
            sources.rescore(item, english)
            if not sources.worth_reading(item):
                continue
            # Then across languages, on English, where one event reported in
            # eight markets finally collapses to one line.
            compare = english or item["title"]
            if same_story(compare, accepted, subject) or compare in accepted:
                continue
            accepted.append(compare)
            kept += 1

            key = f"web:{item['id']}"
            story = {
                "kind": "news", "key": key,
                "headline": item["title"],
                "english": english if english != item["title"] else None,
                "lang": item["lang"],
                "publisher": item.get("publisher"),
                "score": item["score"], "material": item["material"],
                "url": item["url"], "published": item.get("published"),
                "fresh": key not in seen,
            }
            # The alert/RSS path runs BEFORE build_research_data and must not
            # bypass the archive's company-identity guard. Keep review-tier
            # candidates in the source record, without treating them as events.
            identity, reason = web_story_association(ticker, subject, item["title"], english)
            story["identityTier"] = "named_reference" if identity == "mentioned" else "review_candidate"
            story["identityReviewReason"] = reason
            by_ticker[ticker]["stories"].append(story)
            if item["material"] >= ALERT_MATERIAL and identity == "mentioned":
                alerts.append({**story, "ticker": ticker, "name": subject})
            seen.add(key)

    translator.save()
    print(f"  {translator.report()}")

    fresh = [a for a in alerts if a["fresh"]]
    # Anything with news first, then the biggest movers: with a hundred rows
    # the ones worth opening should not be somewhere in the middle.
    companies.sort(key=lambda c: (c.get("sector", ""),
                                  not any(s["fresh"] for s in c["stories"]),
                                  -len(c["stories"]),
                                  -abs(c["excessSigma"] or 0)))
    for c in companies:
        c["stories"].sort(key=lambda s: (not s["fresh"], -(s.get("material") or 0)))

    DATA.mkdir(exist_ok=True)
    OUT_PATH.write_text(json.dumps({
        "generated": now.isoformat(timespec="seconds"),
        "tickers": len(watchlist),
        "marketPct": round(market, 2) if market is not None else None,
        "marketSampleSize": sample_size,
        "venueCalendar": CALENDAR_VERSION,
        "marketComparisonDate": market_session or target,
        **({"marketBaselineCarriedFrom": market_carried} if market_carried else {}),
        "priceDiagnostics": {**price_diagnostics(companies,price_reasons,target), "venueSessionProbe": session_probe.result()},
        "languages": sorted({l for _, ls in queries for l in ls}),
        "companies": companies,
        "referenceSymbols": reference_symbols(ROOT),
        "alerts": sorted(alerts, key=lambda a: (
            not a["fresh"], a["kind"], -(a.get("material") or 0)
        ))[:MAX_ALERTS_SHOWN],
        "alertsTotal": len(alerts),
    }, indent=1, ensure_ascii=False), encoding="utf-8")
    # Other queues run later. Reconcile only their last dated evidence.
    if os.environ.get("GITHUB_ACTIONS") == "true":
        try:
            from company_history import primary_audit_summary
            summary = primary_audit_summary(DATA, search_receipt, datetime.now(timezone.utc))
            print("Research outcomes (primary scan and latest stored queues)", json.dumps(summary,sort_keys=True))
        except Exception:
            print("Research outcome audit unavailable")

    # Market context: the commodities and freight rates several of these
    # companies are effectively a leveraged bet on. Written to its own file so
    # a failure here cannot cost the scan - the company signals are the
    # product, this is background.
    try:
        import context

        previous_context=load(CONTEXT_PATH)
        current=context.build()
        for key in ("commodities","freight","shareClasses"):
            current[key]=context_rows(current.get(key,[]),previous_context.get(key,[]),key,stamp,previous_context.get("generated"),now.date().isoformat())
        CONTEXT_PATH.write_text(
            json.dumps({"generated": stamp, **current},
                       indent=1, ensure_ascii=False),
            encoding="utf-8",
        )
    except Exception as error:                                   # noqa: BLE001
        print(f"context failed (continuing): {error}")
    try:
        source_telemetry.save(DATA / 'request-health.json')
    except Exception as error:                                   # noqa: BLE001
        print(f'source telemetry unavailable: {error}')
    save_seen(seen)
    # The feed is derived from what was just written, so it is built here
    # rather than as a separate step that could be skipped or fall behind.
    feed.main()

    stories = sum(len(c["stories"]) for c in companies)
    print(f"  {len(companies)} companies, {stories} stories, "
          f"{len(alerts)} alerts, {len(fresh)} of them new")
    for a in fresh:
        tag = "REG" if a.get("regulatory") else (a.get("lang") or "px").upper()[:3]
        print(f"  [{tag:^3}] {a['ticker']:<12} {a['headline'][:62]}")

    if os.environ.get("GITHUB_OUTPUT"):
        with open(os.environ["GITHUB_OUTPUT"], "a", encoding="utf-8") as fh:
            fh.write(f"fresh={len(fresh)}\n")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
