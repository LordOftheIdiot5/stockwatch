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
    if row.get("comparisonEligible") is False:return "unconfirmed"
    return "older" if day<target else "comparable"

SESSION_BASIS = "venue-majority-v1"
DECEMBER_VERSION = "cash-dec2026-v1"
YEAR_END_VERSION = "cash-dec2026-jan2027-v2"
CALENDAR_VERSION = "cash-dec2026-jan2027-v3"
YEAR_END_VERSIONS = (YEAR_END_VERSION, CALENDAR_VERSION)
PAIR_VENUES = {"ST":"Stockholm", "OL":"Oslo", "CO":"Copenhagen", "HE":"Helsinki"}
# Reviewed regular cash-equity sessions only. Never extend these dates to
# another year, a derivatives market or another venue in the same country.
# Nordic equities: https://www.nasdaq.com/european-market-activity/trading-hours
# Oslo, Milan, Dublin and the four continental markets: https://live.euronext.com/en/resources/trading-hours-holidays
# Xetra: https://www.cashmarket.deutsche-boerse.com/resource/blob/4580826/3e974decb414d6769cc2bc8e601f6c9a/data/xetra-trading-calendar-2026.pdf
# NYSE: https://www.nyse.com/publicdocs/nyse/ICE_NYSE_2026_Yearly_Trading_Calendar.pdf
# Nasdaq: https://www.nasdaqtrader.com/TraderNews.aspx?id=ETA2026-79
US_EQUITIES = {"NYSE","NasdaqGS","NasdaqGM","NasdaqCM"}
CLOSED_DAYS = {
    **{v:{24,25,31} for v in (*PAIR_VENUES.values(),"XETRA","Milan")},
    **{v:{25} for v in (*US_EQUITIES,"Amsterdam","Brussels","Lisbon","Paris")},
    "Irish":{25,28},
}
# Local comparison cutoffs, including the usual processing buffer. The US
# regular session ends at 13:00 ET on Dec 24. Do not infer an auction price.
# Xetra Dec 30 auction starts at 14:00 CET. Use the end of post-trading at 15:00.
# https://www.cashmarket.deutsche-boerse.com/resource/blob/5673886/22764993c4b1617c5f465186066344e6/data/Final%20trading%20session%202026.pdf
# Dublin equities close by 12:30 local (Euronext above). Other half-day venues
# keep their normal conservative cutoff without a verified closing time.
EARLY_CUTOFF = {**{(v,24):(13,10) for v in US_EQUITIES},
                ("XETRA",30):(15,0), ("Irish",24):(12,35), ("Irish",31):(12,35)}


# Keep version 1's December tables unchanged for replay of published scans.
# Cash equities only. These additions expire after January 2027.
# https://www.londonstockexchange.com/en/resources/markets-products/business-days
# https://www.cashmarket.deutsche-boerse.com/resource/blob/4481272/0b9e7b9077d51d574b42224af5f425c9/data/deutsche-Boerse-Handelskalender-2026.pdf
# https://www.cashmarket.deutsche-boerse.com/resource/blob/5674438/fb6e22c77930acea97641cf7d65ef78a/data/deutsche-boerse-trading-calendar-2027.pdf
# https://www.nyse.com/markets/hours-calendars
# https://www.nasdaq.com/market-activity/stock-market-holiday-schedule
# Nordic and Euronext calendars above also list their January 2027 holidays.
DECEMBER_ADDITIONS = {"LSE":{25,28}, "Frankfurt":{24,25,31}}
JANUARY_CLOSED = {
    **{v:{1} for v in ("LSE","XETRA","Frankfurt","Oslo","Milan","Irish","Amsterdam",
                       "Brussels","Lisbon","Paris","Copenhagen")},
    "Stockholm":{1,6}, "Helsinki":{1,6},
    **{v:{1,18} for v in US_EQUITIES},
}
# LSE starts closing at 12:30 London time. Allow 30 min before comparison.
# Frankfurt Dec 30 and Stockholm Jan 5 use the end of post-trading.
YEAR_END_CUTOFF = {
    ("LSE",date(2026,12,24)):(13,0), ("LSE",date(2026,12,31)):(13,0),
    ("Frankfurt",date(2026,12,30)):(15,0), ("Stockholm",date(2027,1,5)):(13,30),
}

# PRICE5: keep the two previously published calendars immutable for replay.
# Vienna: https://www.wienerborse.at/en/trading/trading-information/trading-calendar/
# Prague: https://www.pse.cz/userfiles/related_documents/en/Kalendar-obchodnich-dnu-2026-Trading-callendar-2026.pdf
# https://www.pse.cz/en/trading/trading-information/trading-calendar
# SIX: https://www.six-group.com/en/products-services/the-swiss-stock-exchange/trading/download-center.html (2026 and 2027 trading calendars)
# Spain: https://www.bolsasymercados.es/en/bme-exchange/trading/trading-calendar.html
# India: https://nsearchives.nseindia.com/content/circulars/CMTR71775.pdf
# https://nsearchives.nseindia.com/content/circulars/CMTR78111.pdf
ADDITIONAL_CLOSURES = {
    (2026, 12): {"Vienna": {24, 25, 31}, "Prague": {24, 25, 31}, "Swiss": {24, 25, 31},
                 "MCE": {25}, "NSE": {25}},
    (2027, 1): {"Prague": {1}, "Swiss": {1}, "MCE": {1}, "NSE": {26}},
}
# BME closes at 14:00 CET. Preserve a 10-minute processing margin.
# Vienna Dec 30 starts its closing auction at 14:15, not a verified end time.
ADDITIONAL_CUTOFF = {("MCE", date(2026, 12, d)): (14, 10) for d in (24, 31)}


def _calendar_version(calendar):
    if calendar is True:
        return CALENDAR_VERSION
    if calendar is False:
        return None
    if calendar not in (DECEMBER_VERSION, *YEAR_END_VERSIONS):
        raise ValueError("Unknown venue calendar version")
    return calendar


def session_day(exchange, day, *, calendar=True):
    version = _calendar_version(calendar)
    if day.weekday()>=5:
        return False
    if version == CALENDAR_VERSION:
        closures = ADDITIONAL_CLOSURES.get((day.year, day.month), {})
        if day.day in closures.get(exchange, ()):
            return False
    if version and (day.year, day.month)==(2026,12):
        if day.day in CLOSED_DAYS.get(exchange, ()):
            return False
        if version in YEAR_END_VERSIONS and day.day in DECEMBER_ADDITIONS.get(exchange, ()):
            return False
    if version in YEAR_END_VERSIONS and (day.year, day.month)==(2027,1):
        return day.day not in JANUARY_CLOSED.get(exchange, ())
    return True


def previous_session(exchange, day):
    day -= timedelta(days=1)
    while not session_day(exchange, day):
        day -= timedelta(days=1)
    return day


def pair_venue(symbol):
    return PAIR_VENUES.get(str(symbol).rpartition(".")[2]) if "." in str(symbol) else None


def snapshot_calendar(snapshot):
    # A serialized pre-calendar scan must keep the weekday estimate. The
    # scanner also passes fresh inputs before its diagnostics envelope exists.
    if "venueCalendar" not in snapshot:
        return False if "priceDiagnostics" in snapshot else CALENDAR_VERSION
    version=snapshot["venueCalendar"]
    if not isinstance(version,str):
        raise ValueError("Unknown venue calendar version")
    return _calendar_version(version)


def calendar_enabled(snapshot):
    return bool(snapshot_calendar(snapshot))


def calendar_span(version):
    version = _calendar_version(version)
    if version == DECEMBER_VERSION:
        return "December 2026"
    if version in YEAR_END_VERSIONS:
        return "December 2026 and January 2027"
    return ""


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
    calendar=snapshot_calendar(snapshot)
    days = Counter(venue_completed_date(r["exchange"], at, calendar=calendar)
                   for r in snapshot.get("companies", []) if r.get("exchange"))
    return max(days, key=lambda d: (days[d], d)) if days else comparison_date(at)


def prior_comparison_date(bars, exchange=None):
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
    if not all(number(x.get("volume")) and x["volume"] > 0 and x.get("priceStatus")!="retained"
               for x in (older,prior,latest)):
        return None
    if any(x.get("sessionComplete") is False for x in (older,prior)):
        return None
    for earlier, later in zip(dates, dates[1:]):
        if not session_day(exchange,later) or earlier!=previous_session(exchange,later):
            return None
    return prior["date"]


def intraday_for(day, target, at):
    return day == at.astimezone(timezone.utc).date().isoformat() and day > target and at.weekday() < 5


def completed_quality(row, target, at, *, calendar=True):
    status = price_quality(row, target)
    if status == "unconfirmed" and row.get("priceStatus") == "reported" and row.get("sessionComplete") is False:
        previous = row.get("previous")
        if (number(row.get("volume")) and row["volume"]>0 and number(row.get("close")) and row["close"]>0
                and intraday_for(row.get("date"),target,at)
                and session_day(row.get("exchange"),date.fromisoformat(row["date"]),calendar=calendar)
                and row.get("priorComparisonDate") == target and isinstance(previous, dict)
                and previous.get("date") == target and number(previous.get("close")) and previous["close"] > 0
                and row.get("exchange") in VENUE_CLOSE and venue_completed_date(row["exchange"],at,calendar=calendar) == target
                and row.get("comparisonEligible") is not False and row.get("currency")):
            return "comparable"
    if status == "comparable" and (row.get("sessionComplete") is False
                                  or venue_completed_date(row.get("exchange"),at,calendar=calendar) != target):
        return "unconfirmed"
    return status


def pair_complete(p, target, at, *, calendar=True):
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
    venue=pair_venue(p.get("a"))
    return bool(venue and venue==pair_venue(p.get("b")) and p["a"]!=p["b"]
                and venue_completed_date(venue,at,calendar=calendar)==target and session_day(venue,date.fromisoformat(day),calendar=calendar))


def coverage(snapshot,watchlist,context,now):
    at = scan_clock(snapshot, now)
    target = coverage_date(snapshot, now)
    calendar=snapshot_calendar(snapshot)
    rows={x["ticker"]:x for x in snapshot.get("companies",[]) if x.get("ticker")}
    counts={k:0 for k in ("comparable","older","no_volume","unconfirmed","unavailable")}
    for entry in watchlist.get("tickers",[]):
        counts[completed_quality(rows.get(entry.get("ticker")),target,at,calendar=calendar)]+=1
    pairs=context.get("shareClasses") or []
    eligible=sum(pair_complete(p,target,at,calendar=calendar) for p in pairs)
    prior_equities = sum(r.get("date") != target and completed_quality(r,target,at,calendar=calendar) == "comparable"
                         for t in watchlist.get("tickers",[]) if (r := rows.get(t.get("ticker"))))
    prior_pairs = sum(p.get("priceDate") != target and pair_complete(p,target,at,calendar=calendar) for p in pairs)
    total=sum(counts.values())
    stale = now - at > timedelta(hours=26)
    return {"comparisonDate":target, "basis":SESSION_BASIS, "equities":counts,"total":total,
            "comparablePairs":eligible,"reportedPairs":len(pairs),
            "fromPriorSession":{"equities":prior_equities,"pairs":prior_pairs},
            "status":"unknown" if not total else "degraded" if stale or counts["comparable"]<total*.9 or eligible<len(pairs) else "coverage_ok",
            "calendarVersion":calendar or None,
            "method":(f"Venue-majority comparison with limited {calendar_span(calendar)} equity calendar exceptions. "
                      if calendar else "Venue-majority weekday estimate. ")+
                     "Unknown venues use 22:00 UTC. Prior bars count for coverage only."}


def review_venue_coverage(snapshot, watchlist, context, now):
    """Private reconciliation only. Do not pool returns or alter the comparison gate."""
    from collections import Counter

    headline = coverage(snapshot, watchlist, context, now)
    target = headline["comparisonDate"]
    at = scan_clock(snapshot, now)
    version = snapshot_calendar(snapshot)
    source = [r for r in snapshot.get("companies", []) if r.get("ticker")]
    rows = {r["ticker"]: r for r in source}
    tickers = [r.get("ticker") for r in watchlist.get("tickers", [])]
    if len(rows) != len(source) or len(set(tickers)) != len(tickers) or not all(tickers):
        raise ValueError("Ambiguous ticker in venue review")

    counts = Counter()
    details = []
    for ticker in tickers:
        row = rows.get(ticker) or {}
        venue = row.get("exchange")
        comparison = completed_quality(row, target, at, calendar=version)
        day = venue_completed_date(venue, at, calendar=version) if venue in VENUE_CLOSE else None
        # Never infer local coverage from the UTC fallback for an unknown venue.
        if not row or row.get("unavailable"):
            reason = "unavailable"
        elif not day:
            reason = "unknown_venue"
        elif row.get("priceStatus") == "retained":
            reason = "older" if comparison == "older" else "retained"
        elif row.get("priceStatus", "reported") != "reported":
            reason = "unavailable" if row.get("priceStatus") == "unavailable" else "unconfirmed"
        else:
            reason = completed_quality(row, day, at, calendar=version)
            if reason == "comparable":
                if row.get("date") == day:
                    reason = "completed"
                else:
                    # completed_quality checked the prior date and price. Respect
                    # extra negative evidence if present on the embedded bar.
                    prior = row["previous"]
                    blocked = (prior.get("sessionComplete") is False
                               or prior.get("priceStatus", "reported") != "reported"
                               or prior.get("comparisonEligible") is False
                               or prior.get("unavailable")
                               or ("volume" in prior and (not number(prior["volume"]) or prior["volume"] <= 0))
                               or prior.get("currency", row["currency"]) != row["currency"]
                               or prior.get("ticker", ticker) != ticker
                               or prior.get("exchange", venue) != venue)
                    reason = "unconfirmed" if blocked else "prior_verified"
        counts[reason] += 1
        details.append(dict(ticker=ticker, exchange=venue, sessionDate=day,
                            comparison=comparison, venueStatus=reason))
    return dict(comparison=headline, venueCounts=dict(sorted(counts.items())),
                covered=counts["completed"] + counts["prior_verified"],
                rows=details, publicPublication=False)


def direct_comparison(row,target,at):
    return bool(row and row.get("date")==target and completed_quality(row,target,at)=="comparable")


def valid_move(bars,exchange):
    if len(bars) < 2:
        return False
    latest,prior=bars[-1],bars[-2]
    day=date.fromisoformat(latest["date"])
    return (session_day(exchange,day) and previous_session(exchange,day).isoformat()==prior["date"]
            and number(prior.get("volume")) and prior["volume"]>0
            and prior.get("sessionComplete") is not False and prior.get("priceStatus")!="retained")


def current_alerts(snapshot,now):
    target=comparison_date(now)
    rows={x["ticker"]:x for x in snapshot.get("companies",[]) if x.get("ticker")}
    comparable=sum(direct_comparison(x,target,now) for x in rows.values())
    return [a for a in snapshot.get("alerts",[]) if a.get("fresh") and (a.get("kind")!="price" or
        (comparable>=10 and direct_comparison(rows.get(a.get("ticker")),target,now) and a.get("key")==f"px:{a.get('ticker')}:{target}"))]

def completed_market_baseline(rows,now,minimum=10):
    """Only compare observations from the same completed session."""
    target=comparison_date(now)
    sample=[x["changePct"] for x in rows if direct_comparison(x,target,now)]
    if len(sample)<minimum:return None,len(sample)
    from statistics import median
    return median(sample),len(sample)

# Venue close times (local wall clock, closing auction included) for the
# exchange names our chart provider reports. A row is a completed observation
# once its own venue has closed; one global 22:00 UTC cutoff made every
# European row of the running day "newer than target" until late evening, so
# the headline average fell to a handful of stragglers from the day before.
# Only explicit calendar exceptions above override local weekday cutoffs.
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

def venue_completed_date(exchange, now, *, calendar=True):
    """Latest scheduled local close estimate. Unknown venues retain the UTC fallback."""
    version = _calendar_version(calendar)
    spec = VENUE_CLOSE.get(exchange or "")
    if not spec:
        return comparison_date(now)
    from zoneinfo import ZoneInfo
    tz, hour, minute = spec
    local = now.astimezone(ZoneInfo(tz))
    day = local.date()
    if calendar and (day.year,day.month)==(2026,12):
        hour,minute=EARLY_CUTOFF.get((exchange,day.day),(hour,minute))
    if version in YEAR_END_VERSIONS:
        hour,minute=YEAR_END_CUTOFF.get((exchange,day),(hour,minute))
    if version == CALENDAR_VERSION:
        hour,minute=ADDITIONAL_CUTOFF.get((exchange,day),(hour,minute))
    if (local.hour, local.minute) < (hour, minute):
        day -= timedelta(days=1)
    while not session_day(exchange,day,calendar=calendar):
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
        if x.get("sessionComplete") is not False and x.get("date") == day and price_quality(x, day) == "comparable":
            by_day.setdefault(day, []).append(x["changePct"])
    if not by_day:
        return None, 0, None
    counts = Counter({d: len(v) for d, v in by_day.items()})
    session = max(counts, key=lambda d: (counts[d], d))
    sample = by_day[session]
    if len(sample) < minimum:
        return None, len(sample), session
    return median(sample), len(sample), session
