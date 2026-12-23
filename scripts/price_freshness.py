"""Conservative completed-session freshness checks; not an exchange calendar."""
from datetime import datetime, timezone, timedelta, date
import math

def comparison_date(now):
    now=now.astimezone(timezone.utc)
    day=now.date()-timedelta(days=now.hour<22)
    while day.weekday()>=5:
        day-=timedelta(days=1)
    return day.isoformat()

def number(v):
    return type(v) in (float,int) and math.isfinite(v)

def price_quality(row, target):
    if not row or row.get("unavailable") or not number(row.get("close")) or row["close"]<=0 or not number(row.get("changePct")):
        return "unavailable"
    day=row.get("date")
    try:
        if date.fromisoformat(day).isoformat()!=day or day>target:return "unconfirmed"
    except (TypeError,ValueError):
        return "unconfirmed"
    volume=row.get("volume")
    if not number(volume) or volume<0:return "unconfirmed"
    if row.get("priceStatus")=="retained":return "older" if day<target else "unconfirmed"
    if volume==0:return "no_volume"
    return "older" if day<target else "comparable"

SESSION_BASIS = "venue-majority-v1"


def scan_clock(snapshot, now):
    """Anchor close checks to observation time even if the build crosses a cutoff."""
    try:
        stamp = datetime.fromisoformat(snapshot["generated"].replace("Z", "+00:00"))
        if stamp.tzinfo and stamp <= now:
            return stamp
    except (KeyError, AttributeError, TypeError, ValueError):
        pass
    return now


def coverage_date(snapshot, now):
    """Same venue majority as the scanner, without trusting a supplied comparison date."""
    from collections import Counter
    at = scan_clock(snapshot, now)
    days = Counter(venue_completed_date(r["exchange"], at)
                   for r in snapshot.get("companies", []) if r.get("exchange"))
    return max(days, key=lambda d: (days[d], d)) if days else comparison_date(at)


def prior_comparison_date(bars):
    """Check the previous completed move inside this listing's daily response."""
    if len(bars) < 3:
        return None
    older, prior, latest = bars[-3:]
    try:
        dates = [date.fromisoformat(x["date"]) for x in (older, prior, latest)]
    except (TypeError, KeyError, ValueError):
        return None
    if not all(number(x.get("close")) and x["close"] > 0 for x in (older, prior, latest)):
        return None
    if not number(prior.get("volume")) or prior["volume"] <= 0:
        return None
    for earlier, later in zip(dates, dates[1:]):
        if later.weekday() >= 5 or earlier.weekday() >= 5 or (later-earlier).days != (3 if later.weekday()==0 else 1):
            return None
    return prior["date"]


def intraday_for(day, target, at):
    return day == at.astimezone(timezone.utc).date().isoformat() and day > target and at.weekday() < 5


def completed_quality(row, target, at):
    status = price_quality(row, target)
    if status == "unconfirmed" and row.get("priceStatus") == "reported" and row.get("sessionComplete") is False:
        previous = row.get("previous")
        if (row.get("priorComparisonDate") == target and isinstance(previous, dict)
                and previous.get("date") == target and number(previous.get("close")) and previous["close"] > 0
                and row.get("exchange") in VENUE_CLOSE and venue_completed_date(row["exchange"], at) == target
                and intraday_for(row.get("date"), target, at) and row.get("currency")):
            return "comparable"
    if status == "comparable" and (row.get("sessionComplete") is False
                                  or venue_completed_date(row.get("exchange"), at) != target):
        return "unconfirmed"
    return status


def pair_complete(p, target, at):
    day = p.get("priceDate")
    if (p.get("latestPairEligible") is not True or p.get("observationStatus") == "retained"
            or not p.get("currency") or not day or p.get("aLatestDate") != day or p.get("bLatestDate") != day):
        return False
    if day != target:
        # individual_pair_move checks symbols, positive volume and adjacent trading
        # days on each leg. A ratio, one leg, or a retained observation cannot qualify.
        if p.get("observationStatus") != "reported" or not intraday_for(day,target,at):
            return False
        for side in ("a", "b"):
            leg = p.get(side+"DailyMove")
            if (not isinstance(leg,dict) or leg.get("method") != "individual_daily_closes"
                    or leg.get("date") != day or leg.get("previousDate") != target
                    or not number(leg.get("previousClose")) or leg["previousClose"] <= 0
                    or not number(leg.get("changePct"))):
                return False
    venues = {"ST": "Stockholm", "OL": "Oslo", "CO": "Copenhagen", "HE": "Helsinki"}
    return all(venue_completed_date(venues.get(str(p.get(side)).split(".")[-1]), at) == target
               for side in ("a", "b"))


def coverage(snapshot,watchlist,context,now):
    at = scan_clock(snapshot, now)
    target = coverage_date(snapshot, now)
    rows={x["ticker"]:x for x in snapshot.get("companies",[]) if x.get("ticker")}
    counts={k:0 for k in ("comparable","older","no_volume","unconfirmed","unavailable")}
    for entry in watchlist.get("tickers",[]):
        counts[completed_quality(rows.get(entry.get("ticker")),target,at)]+=1
    pairs=context.get("shareClasses") or []
    eligible=sum(pair_complete(p,target,at) for p in pairs)
    prior_equities = sum(r.get("date") != target and completed_quality(r,target,at) == "comparable"
                         for t in watchlist.get("tickers",[]) if (r := rows.get(t.get("ticker"))))
    prior_pairs = sum(p.get("priceDate") != target and pair_complete(p,target,at) for p in pairs)
    total=sum(counts.values())
    stale = now - at > timedelta(hours=26)
    return {"comparisonDate":target, "basis":SESSION_BASIS, "equities":counts,"total":total,
            "comparablePairs":eligible,"reportedPairs":len(pairs),
            "fromPriorSession":{"equities":prior_equities,"pairs":prior_pairs},
            "status":"unknown" if not total else "degraded" if stale or counts["comparable"]<total*.9 or eligible<len(pairs) else "coverage_ok",
            "method":"Most common completed weekday at scan time. Newer intraday readings use independently checked prior bars for coverage only. Unknown venues use 22:00 UTC. Holidays are not modelled."}


def current_alerts(snapshot,now):
    target=comparison_date(now)
    rows={x["ticker"]:x for x in snapshot.get("companies",[]) if x.get("ticker")}
    comparable=sum(price_quality(x,target)=="comparable" for x in rows.values())
    return [a for a in snapshot.get("alerts",[]) if a.get("fresh") and (a.get("kind")!="price" or
        (comparable>=10 and price_quality(rows.get(a.get("ticker")),target)=="comparable" and a.get("key")==f"px:{a.get('ticker')}:{target}"))]

def completed_market_baseline(rows,now,minimum=10):
    """Only compare observations from the same completed session."""
    target=comparison_date(now)
    sample=[x["changePct"] for x in rows if price_quality(x,target)=="comparable"]
    if len(sample)<minimum:return None,len(sample)
    from statistics import median
    return median(sample),len(sample)

# Venue close times (local wall clock, closing auction included) for the
# exchange names our chart provider reports. A row is a completed observation
# once its own venue has closed; one global 22:00 UTC cutoff made every
# European row of the running day "newer than target" until late evening, so
# the headline average fell to a handful of stragglers from the day before.
# Holidays are not modelled: a venue holiday simply yields no row on that date.
VENUE_CLOSE = {
    "Oslo": ("Europe/Oslo", 16, 25), "Stockholm": ("Europe/Stockholm", 17, 35),
    "Copenhagen": ("Europe/Copenhagen", 17, 5), "Helsinki": ("Europe/Helsinki", 18, 35),
    "XETRA": ("Europe/Berlin", 17, 40), "Frankfurt": ("Europe/Berlin", 20, 5),
    "Paris": ("Europe/Paris", 17, 40), "Amsterdam": ("Europe/Amsterdam", 17, 40),
    "Brussels": ("Europe/Brussels", 17, 40), "Lisbon": ("Europe/Lisbon", 16, 40),
    "Irish": ("Europe/Dublin", 16, 35), "Milan": ("Europe/Rome", 17, 40),
    "MCE": ("Europe/Madrid", 17, 40), "Vienna": ("Europe/Vienna", 17, 40),
    "Swiss": ("Europe/Zurich", 17, 40), "Prague": ("Europe/Prague", 16, 30),
    "LSE": ("Europe/London", 16, 40), "NYSE": ("America/New_York", 16, 10),
    "NasdaqGS": ("America/New_York", 16, 10), "NasdaqGM": ("America/New_York", 16, 10),
    "NasdaqCM": ("America/New_York", 16, 10), "NSE": ("Asia/Kolkata", 15, 40),
    "HKSE": ("Asia/Hong_Kong", 16, 20), "KSE": ("Asia/Seoul", 15, 40),
    "Taiwan": ("Asia/Taipei", 13, 40),
}

def venue_completed_date(exchange, now):
    """Latest weekday whose session has closed at this venue, or the
    conservative global date when the venue is not in the table."""
    spec = VENUE_CLOSE.get(exchange or "")
    if not spec:
        return comparison_date(now)
    from zoneinfo import ZoneInfo
    tz, hour, minute = spec
    local = now.astimezone(ZoneInfo(tz))
    day = local.date()
    if (local.hour, local.minute) < (hour, minute):
        day -= timedelta(days=1)
    while day.weekday() >= 5:
        day -= timedelta(days=1)
    return day.isoformat()

def market_session_baseline(rows, now, minimum=10):
    """Median close-to-close move over one completed session.

    Each row counts only on the date its own venue has completed and only when
    reported with volume (price_quality "comparable" for that date). Sessions
    are never pooled: the session is the date with the most such rows.
    Returns (median or None, sample size, session date or None).
    """
    from collections import Counter
    from statistics import median
    by_day = {}
    for x in rows:
        day = venue_completed_date(x.get("exchange"), now)
        if x.get("date") == day and price_quality(x, day) == "comparable":
            by_day.setdefault(day, []).append(x["changePct"])
    if not by_day:
        return None, 0, None
    counts = Counter({d: len(v) for d, v in by_day.items()})
    session = max(counts, key=lambda d: (counts[d], d))
    sample = by_day[session]
    if len(sample) < minimum:
        return None, len(sample), session
    return median(sample), len(sample), session
