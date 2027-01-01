"""News for every tracked listing outside the hourly scan, in rotation.

The hourly scan (scripts/scan.py) already follows the 139 watchlist companies.
This covers the rest of the tracked universe (data/listing-coverage-v1.json plus
data/grid-listing-expansion-v1.json): exchange disclosures from Oslo NewsWeb and
MFN matched on the issuer name the exchange itself gives, and open-web headlines
from the same Google News search the scan uses, a batch of companies per run.

Nothing is translated (the translation allowance belongs to the scan), no article
bodies are read, and every item keeps its original source link. Identity tiers
come from the same rules as the main archive (scripts/news_quality.py); weak
matches are kept for review, never shown as issuer news.

Writes data/news-universe/: YYYY-MM.json (append-only monthly archive),
latest.json (last seven days, for the site) and index.json (counts, rotation).
"""
from __future__ import annotations

import hashlib
import json
import os
import re
import sys
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone
from email.utils import parsedate_to_datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))

from news_quality import annotate, norm  # noqa: E402

OUT = ROOT / "data" / "news-universe"
BATCH = int(os.environ.get("NEWS_UNIVERSE_BATCH", "40"))   # companies searched per run
MAX_AGE_DAYS = 31        # first look at a company seeds a month of history
LATEST_DAYS = 7
LATEST_CAP = 1200
PER_FEED = 40
ROUTINE = (
    "buy-back", "buyback", "tilbakekj", "acquisition of own shares", "egne aksjer",
    "nokkelinformasjon", "nøkkelinformasjon", "finansiell kalender", "financial calendar",
    "share capital and votes", "aksjekapital og stemmer", "weekly report", "ukesrapport",
    "rentefastsettelse", "interest rate fixing", "coupon fixing", "flagging", "mandatory notification",
)
HOME = {"Oslo": "no", "Stockholm": "sv", "Copenhagen": "da", "Helsinki": "fi", "XETRA": "de",
        "Vienna": "de", "SIX Swiss": "de", "Paris": "fr", "Brussels": "fr", "Amsterdam": "nl",
        "MCE": "es", "Milan": "it"}
MIC_VENUE = {"XETR": "XETRA", "XSWX": "SIX Swiss", "XZAG": "Zagreb", "XIST": "Istanbul", "XNYS": "New York",
             "XNAS": "New York", "XKRX": "Seoul", "XTKS": "Tokyo", "XSHG": "Shanghai", "XNSE": "Mumbai",
             "XTSE": "Toronto", "XOSL": "Oslo", "XSTO": "Stockholm", "XCSE": "Copenhagen", "XHEL": "Helsinki"}
LEGAL = re.compile(r"\b(asa|as|ab|publ|oyj|abp|a s|plc|se|sa|s a|nv|n v|ag|spa|s p a|ltd|limited|inc|corp|corporation|holding ab)\b")


def strip_legal(name: str) -> str:
    """'AASEN SPAREBANK ASA' -> 'aasen sparebank'; used for exact issuer-name matching."""
    return " ".join(LEGAL.sub(" ", norm(name)).split())


def search_name(name: str) -> str:
    """Readable search phrase without the legal form: 'Aasen Sparebank'."""
    cleaned = strip_legal(name)
    return " ".join(w.capitalize() for w in cleaned.split())


def iso(value) -> str | None:
    if not value:
        return None
    try:
        if isinstance(value, (int, float)):
            dt = datetime.fromtimestamp(value / (1000 if value > 1e11 else 1), timezone.utc)
        elif re.match(r"\d{4}-\d{2}-\d{2}", str(value)):
            dt = datetime.fromisoformat(str(value).replace("Z", "+00:00"))
        else:
            dt = parsedate_to_datetime(str(value))
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=timezone.utc)
        return dt.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    except (TypeError, ValueError, OverflowError):
        return None


def load(path: Path, default):
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return default


def universe(root: Path = ROOT) -> list[dict]:
    """Every tracked listing that the hourly scan does not already follow."""
    watch = {t["ticker"] for t in load(root / "watchlist.json", {}).get("tickers", [])}
    out, seen = [], set()
    for r in load(root / "data/listing-coverage-v1.json", {}).get("records", []):
        if r["id"] in watch or r["id"] in seen or r.get("group") == "monitored":
            continue
        seen.add(r["id"])
        out.append({"id": r["id"], "name": r.get("name") or r["id"], "venue": r.get("venue"), "sector": r.get("sector")})
    for r in load(root / "data/grid-listing-expansion-v1.json", {}).get("records", []):
        if r["id"] in seen:
            continue
        seen.add(r["id"])
        out.append({"id": r["id"], "name": r.get("name") or r["id"], "venue": MIC_VENUE.get(r.get("mic"), r.get("market")), "sector": r.get("sector")})
    return sorted(out, key=lambda c: c["id"])


def review_search_aliases(as_of: datetime, root: Path = ROOT) -> list[dict]:
    """Private, offline triage only. No phrase is enrolled in web_news or the queue."""
    if as_of.tzinfo is None or as_of.utcoffset() is None:
        raise ValueError("An aware review time is required")

    def snapshot(name):
        doc = load(root / "data" / (name + ".json"), {})
        return doc if isinstance(doc, dict) else {}

    def records(doc):
        rows = doc.get("records")
        return rows if isinstance(rows, list) and all(isinstance(r, dict) for r in rows) else []

    def recent(raw):
        if not isinstance(raw, str) or "T" not in raw:
            return False
        try:
            stamp = datetime.fromisoformat(raw.replace("Z", "+00:00"))
            return stamp.tzinfo is not None and timedelta(0) <= as_of - stamp <= timedelta(days=1)
        except (ValueError, OverflowError):
            return False

    index = snapshot("news-universe/index")
    listing = snapshot("listing-coverage-v1")
    research = snapshot("research-coverage")
    directory = snapshot("instrument-directory")
    listings, mappings, instruments = map(records, (listing, research, directory))
    queries = index.get("queries")
    if not isinstance(queries, dict):
        return []
    current = all(recent(doc.get("generated")) for doc in (index, listing, research, directory))

    def review(lid, query):
        if not current:
            return "stale_snapshot"
        rows = [r for r in listings if r.get("id") == lid]
        refs = [r for r in mappings if "ref:" + str(r.get("id")) == lid]
        if len(rows) != 1 or len(refs) != 1:
            return "missing_or_duplicate_reference"
        row, ref = rows[0], refs[0]
        name, venue, mic = row.get("name"), row.get("venue"), row.get("mic")
        ticker = ref.get("symbol")
        if (not all(isinstance(x, str) and x.strip() for x in (name, venue, mic, ticker))
                or lid != f"ref:{mic}:{ticker}" or ("London" if mic == "XLON" else MIC_VENUE.get(mic)) != venue
                or (ref.get("mic"), ref.get("name")) != (mic, name)
                or query.get("identity") != hashlib.sha256(json.dumps([name, venue]).encode()).hexdigest()
                or len(norm(name).replace(" ", "")) >= 4 or row.get("group") != "target"):
            return "listing_changed"
        if not recent(ref.get("lastChecked")):
            return "stale_mapping"
        status = ref.get("mappingStatus")
        if status in ("ambiguous", "unresolved"):
            return status
        candidate = ref.get("currentCandidate")
        if status != "candidate" or not isinstance(candidate, dict):
            return "missing_current_mapping"
        figi, isin = row.get("figi"), row.get("isin")
        if (not isinstance(figi, str) or not re.fullmatch(r"BBG[A-Z0-9]{8}[0-9]", figi)
                or candidate.get("mic", mic) != mic or candidate.get("isin", isin) != isin
                or candidate.get("figi") != figi or candidate.get("providerTicker") != ticker
                or candidate.get("securityType") != "Common Stock" or ref.get("isin") != isin
                or (isin is not None and (not isinstance(isin, str) or not re.fullmatch(r"[A-Z]{2}[A-Z0-9]{9}[0-9]", isin)))
                or candidate.get("method") != ("ISIN + MIC" if isin else "Ticker + MIC")):
            return "identifier_conflict"
        matches = [r for r in instruments if r.get("figi") == figi
                   or (r.get("mic"), r.get("ticker")) == (mic, ticker)]
        if not matches:
            return "missing_instrument"
        alias = candidate.get("providerName")
        inst = matches[0]
        if (len(matches) != 1 or (inst.get("mic"), inst.get("ticker"), inst.get("venue")) != (mic, ticker, venue)
                or inst.get("figi") != figi or inst.get("isin", isin) != isin
                or inst.get("name") != alias or inst.get("securityType") != "Common Stock"):
            return "instrument_conflict"
        if (not isinstance(alias, str) or alias != alias.strip() or not alias.isprintable()
                or len(alias) > 120 or any(c in alias for c in '/\\<>"')
                or len(norm(alias).replace(" ", "")) < 4 or not strip_legal(alias)):
            return "unsafe_name"
        keys = {strip_legal(name), strip_legal(alias)} - {""}
        for other in [*listings, *mappings]:
            if other is row or other is ref:
                continue
            other_map = other.get("currentCandidate")
            other_map = other_map if isinstance(other_map, dict) else {}
            if (figi in (other.get("figi"), other_map.get("figi")) or (isin and other.get("isin") == isin)
                    or strip_legal(other.get("name")) in keys or strip_legal(other_map.get("providerName")) in keys):
                return "identity_collision"
        return {"name": alias, "mic": mic, "ticker": ticker, "figi": figi, "isin": isin,
                "checked": ref["lastChecked"]}

    out = []
    for lid, query in sorted(queries.items()):
        if not isinstance(query, dict) or query.get("status") != "needs_search_alias":
            continue
        result = review(lid, query)
        if isinstance(result, str):
            out.append({"listingId": lid, "status": "held", "reason": result, "verified": False})
        else:
            out.append({"listingId": lid, "status": "candidate", "reason": "manual_review_required",
                        "verified": False, **result})
    return out


def _search_time(raw):
    # Display dates in iso() are second-granularity. A shared deadline or
    # a cross-process receipt must retain its full precision.
    if isinstance(raw, str):
        try:
            stamp = datetime.fromisoformat(raw.replace("Z", "+00:00"))
        except ValueError:
            pass
        else:
            if stamp.tzinfo is None:
                stamp = stamp.replace(tzinfo=timezone.utc)
            return stamp.astimezone(timezone.utc)
    normalized = iso(raw)  # includes HTTP dates
    return datetime.fromisoformat(normalized.replace("Z", "+00:00")) if normalized else None


def pending_until(raw, now):
    until = _search_time(raw)
    return until if until and until > now else None


def retry_time(error, now, minimum):
    # Do not subtract the time spent on earlier requests from a server delay.
    received = pending_until((error.headers or {}).get("Date"), now)
    now = received or now
    delay = str((error.headers or {}).get("Retry-After", "")).strip()
    if delay.isascii() and delay.isdigit() and len(delay) <= 9:
        return now + max(minimum, timedelta(seconds=int(delay)))
    return max(now + minimum, pending_until(delay, now) or now)


def _runner_pause_path():
    # The monitored scan precedes N41 in a different process. Share only a
    # deadline in this job's disposable directory, never in the published tree.
    run = os.getenv("GITHUB_RUN_ID", "")
    temp = os.getenv("RUNNER_TEMP")
    if os.getenv("GITHUB_ACTIONS") == "true" and temp and re.fullmatch(r"[0-9]+", run):
        return Path(temp) / ("stockwatch-rss-" + run + ".json")
    return None


def shared_news_pause(root, now):
    data = root / "data"
    marker = _runner_pause_path()
    values = [load(data / "unlisted-news-latest-n41.json", {}).get("provider", {}).get("resumeAfter"),
              load(data / "news-universe/index.json", {}).get("webResumeAfter")]
    if marker:
        values.append(load(marker, {}).get("until"))
    return max((stamp for value in values if (stamp := pending_until(value, now))), default=None)


class NewsGate:
    """Stop queued searches on backpressure. In-flight requests can still finish."""
    def __init__(self, now, clock=None):
        from threading import Lock
        self.lock = Lock()
        self.until = None
        self.clock = clock or (lambda: now)

    def call(self, fetch, *args):
        from urllib.error import HTTPError
        with self.lock:
            if self.until:
                return None
        try:
            return fetch(*args)
        except HTTPError as exc:
            if exc.code in (403, 429) or 500 <= exc.code < 600:
                until = retry_time(exc, self.clock(), timedelta(minutes=15))
                with self.lock:
                    self.until = max(self.until or until, until)
            raise


def rotate_ids(ids, prior):
    """Keep waiters ahead of new arrivals, even during sustained growth."""
    active = dict.fromkeys(ids)
    order = dict.fromkeys(key for key in prior if key in active)
    order.update(active)
    return list(order)


def unlisted_order(companies, prior):
    """Preserve FIFO for incumbents. Give one new admission the second slot.

    Never displace the next waiter, including when recovery permits one request.
    A pause, collision or skipped turn must not consume this opportunity.
    """
    previous = prior.get("rotation", [])
    order = rotate_ids(companies, previous)
    known = set(previous)
    # Do not let a stream of arrivals repeatedly jump unserved waiters.
    waiting = prior.get("coverage", {})
    if any(companies[key].get("onboarding") and not waiting.get(key, {}).get("lastAttempt")
           for key in order if key in known):
        return order
    for key in order[2:]:
        if key not in known and companies[key].get("onboarding"):
            order.remove(key)
            order.insert(1, key)
            break
    return order


def repeated_backpressure(root):
    """An unresolved series of N41 throttles affects the same RSS endpoint."""
    prior = load(root / "data/unlisted-news-latest-n41.json", {}).get("provider", {})
    failures = prior.get("failures")
    return type(failures) is int and failures >= 2


def first_queue(index):
    """Normal scan order is primary -> unlisted -> rotating. Yield after a throttle."""
    first = index.get("nextSearchQueue")
    return first if first in ("unlisted", "rotating") else "primary"


# One slot is one language request. Keep the primary queue at four even
# after clean scans, so it cannot consume the first eight calls on its own.
PRIMARY_LIMIT = 4
MIN_SHARE, MAX_SHARE = 2, 3
RECOVERY_ROTATING = 16  # Existing limit for standalone collection.


def rss_share(index, root, now):
    """Only a clean coordinated pass can add one slot to each later queue."""
    primary = index.get("primarySearch", {})
    snapshot = load(root / "data/unlisted-news-latest-n41.json", {})
    unlisted = snapshot.get("provider", {})
    generated = _search_time(index.get("generated"))
    started = _search_time(primary.get("at"))
    attempted = _search_time(snapshot.get("attemptedAt"))
    # The published generation time is rounded down to seconds.
    if (not generated or not started or not attempted
            or not now - timedelta(hours=2) <= generated <= now
            or not generated - timedelta(hours=1) <= started <= attempted <= now
            or attempted >= generated + timedelta(seconds=1)
            or recovery_scan(index, root) or unlisted.get("status") != "available"):
        return MIN_SHARE
    if index.get("listings"):
        rotating = [q.get("status") for q in index.get("queries", {}).values()
                    if isinstance(q, dict) and q.get("attempted") == index["generated"]]
        if "complete" not in rotating or "retry" in rotating:
            return MIN_SHARE
    count = primary.get("attempted")
    later = unlisted.get("attempted")
    if (type(count) is not int or count != PRIMARY_LIMIT or primary.get("succeeded") != count
            or type(later) is not int or not MIN_SHARE <= later <= MAX_SHARE
            or unlisted.get("succeeded") != later):
        return MIN_SHARE
    return MAX_SHARE


def rss_key(phrase, lang):
    from sources import LOCALES
    return hashlib.sha256(json.dumps([" ".join(phrase.casefold().split()),
                                     LOCALES.get(lang, LOCALES["en"])]).encode()).hexdigest()


def rss_plan(receipt):
    """Only the private, per-job receipt may carry a plan between steps."""
    plan = receipt.get("rssPlan", {})
    share = plan.get("share") if isinstance(plan, dict) else None
    if type(share) is int and MIN_SHARE <= share <= 4 and isinstance(plan.get("seen"), list):
        # Old in-flight plans may still carry four. Preserve their duplicate keys.
        return dict(plan, share=min(share, MAX_SHARE))
    return {"share": MIN_SHARE, "seen": []}


def recovery_scan(index, root):
    prior = index.get("primarySearch", {})
    # An interrupted rotating step can leave the index behind the unlisted
    # receipt. Check both sides of the handoff, including the first recovery.
    unlisted = load(root / "data/unlisted-news-latest-n41.json", {}).get("provider", {})
    return bool(unlisted.get("resumeAfter") or unlisted.get("status") in ("recovered", "unavailable")
                or index.get("webResumeAfter") or first_queue(index) != "primary"
                or prior.get("status") in ("cooldown", "queued", "unavailable")
                or prior.get("throttled"))


def primary_receipt_path():
    marker = _runner_pause_path()
    return marker.with_suffix(".primary.json") if marker else None


def recovered_this_scan(root, now, previous=None):
    """Keep a successful single-company probe from triggering a burst in the same job."""
    path = primary_receipt_path()
    if not path:
        return False
    receipt = load(path, {})
    snapshot = load(root / "data/unlisted-news-latest-n41.json", {})
    if not isinstance(receipt, dict) or not isinstance(snapshot, dict):
        return False
    started = _search_time(receipt.get("at"))
    prior = (previous or {}).get("primarySearch")
    if isinstance(prior, dict) and started:
        consumed = _search_time(prior.get("at"))
        if consumed and started <= consumed:
            return False
    observed = _search_time(snapshot.get("attemptedAt"))
    provider = snapshot.get("provider")
    return (started is not None and observed is not None and started <= observed <= now
            and isinstance(provider, dict) and provider.get("recoveryProbe") is True
            and provider.get("status") == "recovered"
            and type(provider.get("attempted")) is int and type(provider.get("succeeded")) is int
            and provider["attempted"] == provider["succeeded"] == 1)


def attach_search_progress(index, previous, root, gate, *, rotated=False, collision=None):
    """Join the three existing scan steps. A cooldown alone never consumes a turn."""
    path = primary_receipt_path()
    receipt = load(path, {}) if path else {}
    first = first_queue(previous)
    if not receipt:
        # Standalone exchange refreshes must not lose a pending recovery turn.
        for key in ("primarySearch", "nextSearchQueue"):
            if key in previous:
                index[key] = previous[key]
        return
    receipt.pop("limitRecovery", None)  # Only for this run, never published.
    receipt.pop("rssPlan", None)
    index["primarySearch"] = receipt
    # The pause can end between processes. Prefer actual work in the
    # latest step over the primary step's earlier view of the deadline.
    # An interrupted optional step can leave yesterday's snapshot in place.
    snapshot = load(root / "data/unlisted-news-latest-n41.json", {})
    started = _search_time(receipt.get("at"))
    observed = _search_time(snapshot.get("attemptedAt"))
    unlisted = snapshot.get("provider", {})
    attempts = unlisted.get("attempted")
    tried = (started and observed and started <= observed
             and type(attempts) is int and attempts > 0)
    if first == "rotating" and index.get("listings") == 0:
        first = "primary"
    elif (first == "unlisted" and started and observed and started <= observed
          and attempts == 0 and unlisted.get("deferred") == 0):
        first = "primary"
    elif first == "unlisted" and not tried:
        # A late rotating search cannot spend an interrupted unlisted turn.
        first = "unlisted"
    elif gate.until or rotated:
        first = "primary"
    elif tried:
        first = "rotating" if unlisted.get("resumeAfter") else "primary"
    elif receipt.get("throttled"):
        first = "unlisted"
    # With no attempts (cooldown or interrupted step), keep the turn.
    # Give a duplicate that was skipped for another queue the next first
    # turn. Never displace the handoff required by an actual refusal.
    if first == "primary" and not (gate.until or receipt.get("throttled") or unlisted.get("resumeAfter")):
        if collision in ("unlisted", "rotating"):
            first = collision
    index["nextSearchQueue"] = first


def pick_batch(companies: list[dict], checked: dict, size: int) -> list[dict]:
    """Never-checked companies first, then the longest since last checked."""
    return sorted(companies, key=lambda c: (checked.get(c["id"]) or "", c["id"]))[:size]


def item_id(url: str, title: str) -> str:
    return "u:" + hashlib.sha256((url or title).encode("utf-8")).hexdigest()[:32]


def disclosures(companies: list[dict], feeds: list[dict], now: datetime) -> list[dict]:
    """Exchange disclosures whose issuer, as named by the exchange, is a tracked company."""
    by_name = {}
    for c in companies:
        key = strip_legal(c["name"])
        if len(key) >= 3:
            by_name.setdefault(key, []).append(c)
    out = []
    for f in feeds:
        issuer = f.get("issuerName") or ""
        if f.get("source") == "mfn":
            # MFN gives no issuer field, but every release lives under the issuer's own page: mfn.se/a/<issuer>/...
            slug = re.search(r"mfn\.se/a/([a-z0-9-]+)/", f.get("url") or "")
            issuer = slug.group(1).replace("-", " ") if slug else ""
        issuer = strip_legal(issuer)
        matches = by_name.get(issuer, [])
        if len(matches) != 1:  # unknown or ambiguous issuer: never guess
            continue
        c, published = matches[0], iso(f.get("published"))
        if not published or not timedelta(0) <= now - datetime.fromisoformat(published.replace("Z", "+00:00")) <= timedelta(days=MAX_AGE_DAYS):
            continue
        title = (f.get("title") or "").strip()
        out.append({"id": item_id(f.get("url"), title), "ticker": c["id"], "name": c["name"], "venue": c["venue"],
                    "sector": c.get("sector"), "type": "disclosure", "headline": title, "english": None, "lang": None,
                    "publisher": "Oslo NewsWeb" if f.get("source") == "newsweb" else "MFN", "url": f.get("url"),
                    "published": published, "regulatory": f.get("regulatory"), "sourceFeed": f.get("source"),
                    "match": "source_issuer_name", "routine": any(m in title.lower() for m in ROUTINE)})
    return out


def web_news(batch: list[dict], fetch, now: datetime, workers: int = 8, outcomes=None, gate=None, request_limit=None, plan=None) -> list[dict]:
    """Open-web headlines for one batch: home language and English."""
    jobs = []
    gate = gate or NewsGate(now)
    if outcomes is None:
        outcomes = {}
    full = False
    reserved = set()
    for c in batch:
        if full:
            outcomes[c["id"]] = "deferred"
            continue
        phrase = search_name(c["name"])
        if len(phrase.replace(" ", "")) < 4:
            # Try the full registered name when stripping its suffix made it ambiguous.
            phrase = c["name"].strip()
        if len(norm(phrase).replace(" ", "")) < 4:
            outcomes[c["id"]] = "needs_search_alias"
            continue  # too short to search without collecting noise
        languages = list(dict.fromkeys([HOME.get(c["venue"], "en"), "en"]))
        outcomes[c["id"]] = "complete"
        if request_limit is not None and len(jobs) + len(languages) > request_limit:
            # Preserve FIFO order across the boundary. Only an isolated probe
            # may split a bilingual issuer, and it cannot certify full coverage.
            full = True
            if request_limit == 1 and not jobs:
                languages = languages[:1]
                outcomes[c["id"]] = "retry"
            else:
                outcomes[c["id"]] = "deferred"
                continue
        if plan is not None:
            keys = {rss_key(phrase, lang) for lang in languages}
            overlap = keys.intersection(plan["seen"])
            if overlap or keys & reserved:
                if overlap:
                    plan.setdefault("collision", "rotating")
                outcomes[c["id"]] = "deferred"
                continue
            reserved.update(keys)
        for lang in languages:
            jobs.append((c, phrase, lang))
    newest = {}
    deferred = object()
    contacted = set()

    def one(job):
        c, phrase, lang = job
        try:
            result = gate.call(fetch, phrase, PER_FEED, lang)
            if result is None and gate.until:
                return c, deferred
            if not isinstance(result, list) or not all(isinstance(item, dict) for item in result):
                raise ValueError("invalid feed")
            return c, result
        except Exception as error:  # noqa: BLE001
            print(f"  ! {c['id']} [{lang}]: {type(error).__name__}")
            return c, None

    with ThreadPoolExecutor(max_workers=workers) as pool:
        for c, items in pool.map(one, jobs):
            if items is deferred:
                outcomes[c["id"]] = "retry" if c["id"] in contacted else "deferred"
                continue
            contacted.add(c["id"])
            if outcomes[c["id"]] == "deferred":
                outcomes[c["id"]] = "retry"
            if items is None:
                outcomes[c["id"]] = "retry"
                continue
            for i in items:
                # Do not let malformed headline metadata abort a contacted batch
                # and discard a later worker's cooldown or valid sibling rows.
                if i.get("junk"):
                    continue
                if (not all(isinstance(i.get(k), str) and i[k].strip() for k in ("title", "url"))
                        or not all(i.get(k) is None or isinstance(i[k], str) for k in ("lang", "publisher"))
                        or any(re.search(r"[\ud800-\udfff]", i.get(k) or "") for k in ("title", "url", "lang", "publisher"))):
                    outcomes[c["id"]] = "retry"
                    continue
                try:
                    stamp = _search_time(i.get("published"))
                except (ValueError, OSError, OverflowError):
                    stamp = None
                if not stamp:
                    outcomes[c["id"]] = "retry"
                    continue
                if not timedelta(0) <= now - stamp <= timedelta(days=MAX_AGE_DAYS):
                    continue
                title = i["title"].strip()
                # A URL can recur across languages. Compare full UTC instants
                # per listing before rounding to the archive's display precision.
                key = (c["id"], item_id(i["url"], title))
                if key in newest and newest[key][0] >= stamp:
                    continue
                published = stamp.strftime("%Y-%m-%dT%H:%M:%SZ")
                newest[key] = (stamp, {"id": key[1], "ticker": c["id"], "name": c["name"], "venue": c["venue"],
                            "sector": c.get("sector"), "type": "news", "headline": title, "english": None,
                            "lang": i.get("lang"), "publisher": i.get("publisher"), "url": i.get("url"),
                            "published": published, "sourceFeed": "google_news_rss", "match": "headline_search",
                            "routine": any(m in title.lower() for m in ROUTINE)})
    return [row for _, row in newest.values()]


def finish(items: list[dict]) -> list[dict]:
    """Shared identity/category annotation; exchange-named issuers count as verified."""
    out = []
    for x in annotate(items):
        if x.get("match") == "source_issuer_name" and x.get("type") == "disclosure":
            x["relevance"], x["identityTier"] = "strong", "issuer_verified"
            x["identityReviewReason"] = "issuer named by the exchange feed matches the tracked listing exactly"
            x["priority"] = "high" if x.get("category") != "General" else "normal"
        out.append(x)
    return out


def merge_months(new: list[dict], out_dir: Path) -> dict[str, int]:
    """Append to monthly archives; an item already stored is never changed or removed."""
    by_month: dict[str, list[dict]] = {}
    for x in new:
        by_month.setdefault(x["published"][:7], []).append(x)
    added = {}
    for month, items in by_month.items():
        path = out_dir / f"{month}.json"
        doc = load(path, {"month": month, "items": []})
        have = {x["id"] for x in doc["items"]}
        fresh = [x for x in items if x["id"] not in have and not have.add(x["id"])]
        if fresh:
            doc["items"] = sorted(doc["items"] + fresh, key=lambda x: x["published"], reverse=True)
            path.write_text(json.dumps(doc, ensure_ascii=False, indent=1) + "\n", encoding="utf-8", newline="\n")
        added[month] = len(fresh)
    return added


def write_latest(out_dir: Path, now: datetime) -> list[dict]:
    cutoff = (now - timedelta(days=LATEST_DAYS)).strftime("%Y-%m-%dT%H:%M:%SZ")
    items = []
    for month in sorted({now.strftime("%Y-%m"), (now - timedelta(days=LATEST_DAYS)).strftime("%Y-%m")}):
        items += [x for x in load(out_dir / f"{month}.json", {"items": []})["items"] if x["published"] >= cutoff]
    items.sort(key=lambda x: x["published"], reverse=True)
    keep = ("id", "ticker", "name", "venue", "sector", "type", "headline", "lang", "publisher", "url", "published",
            "category", "identityTier", "routine", "regulatory")
    slim = [{**{k: x.get(k) for k in keep}, "duplicate": bool(x.get("duplicateOf"))} for x in items[:LATEST_CAP]]
    latest = {"generated": now.strftime("%Y-%m-%dT%H:%M:%SZ"), "days": LATEST_DAYS, "total": len(items), "items": slim,
              "notice": "Headlines and exchange disclosures for tracked listings outside the hourly scan. Original links only; "
                        "no article bodies or translations. Review-tier matches are kept for transparency and hidden by default."}
    (out_dir / "latest.json").write_text(json.dumps(latest, ensure_ascii=False, indent=1) + "\n", encoding="utf-8", newline="\n")
    return items


def official_target(company):
    """Use only public directory keys. A name match alone never qualifies."""
    from exchange_identity import valid_isin
    isin = company.get("isin")
    if company.get("kind") == "listed" and isinstance(isin, str) and valid_isin(isin):
        return "isin", isin
    members = [x for x in company.get("members", []) if x.startswith("entity:")]
    if len(members) == 1 and re.fullmatch(r"entity:[A-Z]{2}:[A-Za-z0-9.-]{3,48}", members[0]):
        _, country, key = members[0].split(":")
        if country == company.get("country"):
            if country == "NO" and re.fullmatch(r"[0-9]{9}", key):
                return "brreg", key
            return "register", members[0]
    return None


def official_url(company, target):
    from urllib.parse import urlencode
    kind, key = target
    if kind == "brreg":
        return "https://data.brreg.no/enhetsregisteret/api/enheter/" + key
    field, term = ("isin", key) if kind == "isin" else ("entity.legalName", company["name"])
    return "https://api.gleif.org/api/v1/lei-records?" + urlencode({
        "filter[" + field + "]": term, "page[size]": 4})


def official_match(company, target, doc):
    """Keep identifier evidence only, never raw replies, personnel or addresses."""
    from gleif_isin_lei import valid_lei
    kind, key = target
    if kind == "brreg":
        form = doc.get("organisasjonsform", {}).get("kode")
        # SÆR includes other statutory entities. Only accept the explicit HF subtype.
        public_enterprise = (company.get("kind") == "unlisted" and (
            (form == "SF" and company["name"].upper().endswith(" SF")) or
            (form == "SÆR" and company["name"].upper().endswith(" HF"))))
        if (doc.get("organisasjonsnummer") != key or (form not in ("AS", "ASA") and not public_enterprise)
                or doc.get("registrertIForetaksregisteret") is not True
                or doc.get("konkurs") is not False or doc.get("underAvvikling") is not False
                or doc.get("slettedato") or norm(doc["navn"]) != norm(company["name"])):
            return None
        facts = {"organisation": key}
        code = (doc.get("naeringskode1") or {}).get("kode", "")
        if re.fullmatch(r"\d{2}\.\d{3}", code):
            facts["industryCode"] = code
        return facts

    total = doc["meta"]["pagination"]["total"]
    records = doc["data"]
    if type(total) is not int or not isinstance(records, list) or not 1 <= total == len(records):
        return None
    if kind == "register":
        # A substring query can return several organisations. Require the complete
        # response and a unique registration before checking name and status.
        _, country, registration = key.split(":")
        records = [row for row in records if
                   row["attributes"]["entity"].get("jurisdiction") == country and
                   re.sub("[^A-Z0-9]", "", (row["attributes"]["entity"].get("registeredAs") or "").upper())
                   == registration]
    if len(records) != 1:
        return None
    item = records[0]
    attr = item["attributes"]
    entity = attr["entity"]
    name = entity["legalName"]["name"]
    if (entity["status"] != "ACTIVE" or attr["registration"]["status"] != "ISSUED"
            or entity.get("category") != "GENERAL" or not valid_lei(item["id"])
            or attr.get("lei", item["id"]) != item["id"]):
        return None
    expected = company["name"]
    if kind == "register":
        # Swedish AB (publ) is a legal form marker, never listing evidence.
        if country == "SE":
            suffix = re.compile(r"(\bAB)\s+\(publ\)$", re.I)
            name, expected = suffix.sub(r"\1", name), suffix.sub(r"\1", expected)
        if not norm(expected) or norm(name) != norm(expected):
            return None
    else:
        # Keep the country-specific form out of generic news-name matching.
        if (company.get("country") == "PL" and company.get("mic") == "XWAR" and
                key == company.get("isin") and key.startswith("PL") and
                re.search(r"(?i)\sS\.?A\.?$", expected)):
            name = re.sub(r"(?i)\s+spółka\s+akcyjna$", " SA", name)
        if not strip_legal(name) or strip_legal(name) != strip_legal(expected):
            return None
    return {"lei": item["id"]}


def french_register_review(company, doc, today):
    """Private SIREN evidence only. No listing inference, admission or live feed."""
    target = official_target(company)
    if not target or target[0] != "register" or not re.fullmatch(r"entity:FR:[0-9]{9}", target[1]):
        return None
    if not isinstance(doc, dict) or doc.get("total_results") != 1:
        return None
    rows = doc.get("results")
    if not isinstance(rows, list) or len(rows) != 1 or not isinstance(rows[0], dict):
        return None
    row = rows[0]
    number = target[1].split(":")[-1]
    if (row.get("siren") != number or row.get("etat_administratif") != "A" or
            row.get("nature_juridique") != "5710" or not isinstance(row.get("nom_raison_sociale"), str)):
        return None
    name = norm(row["nom_raison_sociale"])
    if not name or norm(company["name"]) not in (name, name + " sas"):
        return None
    try:
        updated = datetime.fromisoformat(row["date_mise_a_jour"]).date()
    except (ValueError, KeyError, TypeError):
        return None
    if updated > today:
        return None
    return {"status": "review_registration", "updated": updated.isoformat(),
            "source": "https://recherche-entreprises.api.gouv.fr/search?q=" + number + "&minimal=true"}


def review_issuer_notice(company, page, text, approved_pages, lookup, today):
    """Private replay only. Never fetch the notice or write an inferred identity.

    The caller must independently verify each issuer page and check for other
    owners in the full directory. Only query fixed government endpoints.
    """
    from urllib.parse import urlsplit
    if (company.get("kind") != "unlisted" or company.get("members") or
            not company.get("id") or not isinstance(page, str) or not page or
            approved_pages.get(company["id"]) != page or not isinstance(text, str)
            or len(text) > 200000 or not isinstance(company.get("name"), str)):
        return None
    try:
        parts = urlsplit(page)
        if (parts.scheme != "https" or not parts.hostname or parts.username is not None
                or parts.port is not None or parts.query or parts.fragment or "\\" in page):
            return None
    except ValueError:
        return None
    # Reject multiple identities even when a name could disambiguate them.
    labels = {"NO": r"org\.?\s*(?:no|nr|nummer)\.?|organisasjonsnummer",
              "FR": r"siren|r\.?c\.?s\.?\)?(?: de [\w -]+? sous le numéro| under number)?"}
    hits = set()
    for country, label in labels.items():
        pattern = rf"\b(?:{label})\s*[:.]?\s*(?:NO\s*)?([0-9]{{3}}\s*[0-9]{{3}}\s*[0-9]{{3}})\b"
        hits.update((country, "".join(m.split())) for m in re.findall(pattern, text, re.I))
    if len(hits) != 1:
        return None
    country, number = hits.pop()
    if company.get("country") not in (None, country):
        return None
    name = company["name"]
    if country == "NO" and not name.upper().endswith((" AS", " ASA")):
        name += " AS"
    probe = dict(company, name=name, country=country, members=[f"entity:{country}:{number}"])
    target = official_target(probe)
    if not target:
        return None
    source = (official_url(probe, target) if country == "NO" else
              "https://recherche-entreprises.api.gouv.fr/search?q=" + number + "&minimal=true")
    doc = lookup(source)
    if country == "FR":
        review = french_register_review(probe, doc, today)
    else:
        review = {"status": "review_registration"} if official_match(probe, target, doc) else None
    if not review:
        return None
    return dict(review, issuerPage=page, source=source, checked=today.isoformat())


def official_fetch(url):
    from urllib.request import build_opener, HTTPRedirectHandler, Request
    from time import sleep
    # Fixed official endpoints. Stop on backpressure instead of retrying within a run.
    class Direct(HTTPRedirectHandler):
        def redirect_request(self, *args):
            return None
    sleep(1.1)
    request = Request(url, headers={"User-Agent": "StockwatchResearch/1.0 (+https://stocks.nordl.dev/)",
                                    "Accept": "application/json"})
    with build_opener(Direct).open(request, timeout=10) as response:
        payload = response.read(430001)
    if len(payload) > 430000:
        raise ValueError("oversized response")
    return json.loads(payload)


def review_missing_keys(directory, listings, candidates, lookup, *, propagate_errors=False):
    """Private replay only. Never write these leads into the public scan or the signed registry.

    candidates are dated, exact ESMA/OpenFIGI pairs from listing_identity_batch, or
    verified registry-isin rows. Independently check the same ISIN at GLEIF. A group
    member can corroborate an issuer but cannot supply another share class's ISIN.
    """
    from collections import defaultdict
    from exchange_identity import valid_isin
    from gleif_isin_lei import valid_lei
    from research_coverage import valid_figi
    companies = directory["companies"]
    if len({c["id"] for c in companies}) != len(companies):
        raise ValueError("duplicate companies")
    owners, by_id, instruments, known, pairs = (defaultdict(set) for _ in range(5))
    for c in companies:
        for lid in c["listingIds"]:
            owners[lid].add(c["id"])
        if c.get("isin"):
            known[c["isin"]].add(c["id"])
    for row in listings:
        lid, mic, figi = row["id"], row.get("mic"), row.get("figi")
        by_id[lid].add((mic, figi, row.get("isin")))
        instruments[mic, figi].add(lid)
        if row.get("isin"):
            known[row["isin"]].update(owners[lid] or {lid})
    for row in candidates:
        if row.get("status") not in ("verified", "exact_candidate_join"):
            continue
        lid = row["listingId"]
        mic = row.get("mic") or row.get("registryMic")
        isin = row.get("isin")
        pairs[lid].add((mic, row.get("figi"), isin, row.get("lei")))
        if isin:
            known[isin].update(owners[lid] or {lid})
    result = {}
    paused = False
    for c in companies:
        if official_target(c):
            continue
        key = c["id"]
        result[key] = {"status": "needs_identity_review"}
        if c["kind"] != "listed":
            continue
        requested = [lid for lid in c["listingIds"] if pairs.get(lid)]
        if len(requested) != 1:
            continue
        lid = requested[0]
        if len(pairs[lid]) != 1 or owners[lid] != {key} or len(by_id[lid]) != 1:
            continue
        mic, figi, isin, lei = next(iter(pairs[lid]))
        if (not valid_isin(isin) or not valid_lei(lei) or not valid_figi(figi)
                or not re.fullmatch(r"[A-Z0-9]{4}", mic or "")
                or mic != c.get("mic") or known[isin] != {key}
                or instruments[mic, figi] != {lid}
                or next(iter(by_id[lid])) not in ((mic, figi, None), (mic, figi, isin))
                or (lid != key and (mic, figi, isin) not in by_id[lid])):
            continue
        result[key] = {"status": "needs_evidence_review"}
        if paused:
            result[key] = {"status": "deferred"}
            continue
        try:
            doc = lookup(official_url(c, ("isin", isin)))
            if doc["meta"]["pagination"]["total"] != 1 or len(doc["data"]) != 1:
                continue
            record = doc["data"][0]
            attr = record["attributes"]
            entity = attr["entity"]
            if (record["id"] != lei or attr.get("lei", lei) != lei or entity.get("category") != "GENERAL"
                    or attr["registration"]["status"] != "ISSUED" or entity["status"] != "ACTIVE"):
                continue
        except (OSError, ValueError, TypeError, KeyError, AttributeError, IndexError):
            if propagate_errors:
                raise
            result[key] = {"status": "retry"}
            paused = True
            continue
        # The identifier remains attached to its exact security, including in review.
        result[key] = {"status": "review_exact_listing" if key == lid else "review_related_class",
                       "listingId": lid, "lei": lei, "isin": isin, "mic": mic}
    return result


def private_notice_review(company, notice, lookup, today):
    """Match a caller-approved issuer notice to a fresh registry response, in memory."""
    from urllib.parse import urlsplit
    from gleif_isin_lei import valid_lei
    page, text = notice["url"], notice["text"]
    parts = urlsplit(page)
    if (company.get("kind") != "unlisted" or company.get("members") or
            notice.get("companyId") != company["id"] or notice.get("checked") != today.isoformat()
            or parts.scheme != "https" or not parts.hostname or parts.username is not None
            or parts.port is not None or parts.query or parts.fragment or "\\" in page
            or not isinstance(text, str) or not 1 <= len(text) <= 200000):
        return None
    country = notice["country"]
    if company.get("country") not in (country, None):
        return None
    if country in ("NO", "FR"):
        row = review_issuer_notice(dict(company, country=country), page, text,
                                   {company["id"]: page}, lookup, today)
        if row:
            row["registration"] = country + ":" + re.search(r"(\d{9})(?:&|$)", row["source"])[1]
        return row
    patterns = {"DE": r"\bHRB\s*([0-9]{4,8})\b",
                "FI": r"\b([0-9]{7}-[0-9])\b",
                "SE": r"\b([0-9]{6}-[0-9]{4})\b"}
    if country not in patterns:
        return None
    numbers = set(re.findall(patterns[country], text, re.I))
    legal = notice.get("legalName", "")
    if (len(numbers) != 1 or not norm(legal) or
            " " + norm(legal) + " " not in " " + norm(text) + " "):
        return None
    number = ("HRB" if country == "DE" else "") + numbers.pop().replace("-", "")
    # German HRB numbers are local to the registry court.
    authority = notice.get("authority")
    if country == "DE" and not re.fullmatch(r"RA[0-9]{6}", authority or ""):
        return None
    probe = dict(company, name=legal, country=country, members=[f"entity:{country}:{number}"])
    target = official_target(probe)
    doc = lookup(official_url(probe, target))
    facts = official_match(probe, target, doc)
    if not facts or not valid_lei(facts["lei"]):
        return None
    matches = [r for r in doc["data"] if r["id"] == facts["lei"]]
    if len(matches) != 1 or (authority and
            matches[0]["attributes"]["entity"]["registeredAt"]["id"] != authority):
        return None
    # Matching an imprint to a registry does not establish a brand relationship.
    suffixes = {"DE": r" (?:gmbh|se|ag)$", "FI": r" (?:oy|oyj)$",
                "SE": r" (?:aktiebolag|ab)(?: publ)?$"}
    def base(value):
        return re.sub(suffixes[country], "", norm(value)).strip()
    directory_names = [company["name"], *company.get("aliases", [])]
    matches_name = any(norm(legal) == norm(value) or base(legal) == norm(value)
                       for value in directory_names if isinstance(value, str) and norm(value))
    status = "review_registration" if matches_name else "review_legal_name"
    return {"status": status, "registration": country + ":" + number,
            "issuerPage": page, "checked": today.isoformat(), "lei": facts["lei"],
            "source": "https://api.gleif.org/api/v1/lei-records/" + facts["lei"]}


def private_research(directory, listings, prior, now, lookup, mapping, *,
                     notices=None, filing_leis=None, batch=6):
    """One private review batch. No enabled providers, write path or listing decisions.

    Supply today's approved notices keyed by company id, never URLs scraped from
    search results. The caller retains the returned private checkpoint per sweep.
    """
    from collections import Counter, defaultdict
    from urllib.error import HTTPError
    import registry_isin as ref
    from research_coverage import valid_figi
    if type(batch) is not int or not 1 <= batch <= 6 or not now.tzinfo:
        raise ValueError("invalid batch or clock")
    today = now.date()
    companies = directory["companies"]
    pool = {c["id"]: c for c in companies if not official_target(c)}
    if len({c["id"] for c in companies}) != len(companies):
        raise ValueError("duplicate company")
    notices, filing_leis = notices or {}, filing_leis or {}
    # Reset old results on a new day or changed source inputs, including collisions.
    digest = hashlib.sha256(json.dumps([today.isoformat(), directory, listings, filing_leis,
                                         notices], sort_keys=True).encode()).hexdigest()
    retained = prior.get("fingerprint") == digest
    rows = {k: dict(v) for k, v in prior.get("records", {}).items() if retained and k in pool}
    order = rotate_ids([k for k in pool if k not in rows], prior.get("rotation", []))
    if not order:
        return {"fingerprint": digest, "records": rows, "rotation": []}
    # Keep timed-out lookups in the queue, even across a new input generation.
    delays = {key: deadline.isoformat() for key in order
              if (deadline := pending_until(prior.get("lookupAfter", {}).get(key), now))}
    limits = {k: size for k, size in prior.get("retrySizes", {}).items()
              if k in pool and type(size) is int and 1 <= size < 6}
    snapshot = {"fingerprint": digest, "records": rows, "rotation": order}
    if limits:
        snapshot["retrySizes"] = limits
    if delays:
        snapshot["lookupAfter"] = delays
    pause = pending_until(prior.get("resumeAfter"), now)
    if pause:
        return dict(snapshot, resumeAfter=pause.isoformat())
    ready = [key for key in order if key not in delays]
    if not ready:
        return dict(snapshot, waitingUntil=min(delays.values(), key=datetime.fromisoformat))
    first = pool[ready[0]]
    # Copenhagen name queries can time out even with four issuers.
    cap = min(batch, 2) if first.get("mic") == "XCSE" else batch
    width = min(cap, limits.get(ready[0], cap))
    group = [k for k in ready if (pool[k]["kind"], pool[k].get("mic")) ==
             (first["kind"], first.get("mic")) and min(cap, limits.get(k, cap)) == width][:width]
    group_set = set(group)
    rotation = [k for k in order if k not in group_set]
    snapshot["rotation"] = rotation
    querying_reference = False
    pending = {key: {"status": "needs_evidence", "checked": today.isoformat()} for key in group}
    try:
        if first["kind"] == "unlisted":
            for key in group:
                if key not in notices:
                    pending[key]["status"] = "needs_issuer_notice"
                    continue
                result = private_notice_review(pool[key], notices[key], lookup, today)
                if result:
                    pending[key] = result
        else:
            mic = first.get("mic")
            members = {lid for key in group for lid in pool[key]["listingIds"]}
            known_leis = sorted({filing_leis[lid] for lid in members if lid in filing_leis})
            url = ref.reference_query(mic, [pool[k]["name"] for k in group], known_leis[:6]) if mic else None
            querying_reference = True
            options = ref.current_equities(lookup(url), mic, today) if url else []
            querying_reference = False
            if len(options) > 30:
                if len(group) > 1:
                    return private_research(directory, listings, prior, now, lookup, mapping,
                                            notices=notices, filing_leis=filing_leis, batch=len(group)//2)
                raise ValueError("excessive ambiguity")
            owners = defaultdict(set)
            for record in listings:
                if valid_figi(record.get("figi") or ""):
                    owners[record["figi"], record["mic"]].add(record["id"])
            identified = {lid for (_, venue), ids in owners.items() if venue == mic and len(ids) == 1 for lid in ids}
            mapped = []
            for start in range(0, len(options), 10):
                for match in ref.map_equities(options[start:start+10], mapping):
                    ids = owners[match["figi"], mic]
                    if len(ids) == 1 and ids <= members:
                        mapped.append(dict(match, listingId=next(iter(ids)), status="exact_candidate_join"))
            dates = {(m["listingId"], m["isin"]): m["published"] for m in mapped}
            results = review_missing_keys(directory, listings, mapped, lookup, propagate_errors=True)
            for key in group:
                row = results[key]
                if row["status"] in ("retry", "deferred"):
                    raise ValueError("incomplete issuer checks")
                if "isin" in row:
                    lid = row["listingId"]
                    if filing_leis.get(lid, row["lei"]) != row["lei"]:
                        pending[key]["status"] = "conflicting_filing"
                        continue
                    pending[key].update(row, published=dates[lid, row["isin"]],
                                        sources=[ref.FIRDS, ref.OPENFIGI,
                                                 official_url(pool[key], ("isin", row["isin"]))])
                elif identified.isdisjoint(pool[key]['listingIds']):
                    pending[key]["status"] = "needs_listing_identifier"
    except (OSError, ValueError, TypeError, KeyError, AttributeError, IndexError) as error:
        # Never mark an interrupted group as checked. Try other waiters first.
        until = (retry_time(error, now, timedelta(hours=1)) if isinstance(error, HTTPError)
                 else now + timedelta(minutes=15))
        if len(group) > 1 and (not isinstance(error, HTTPError) or error.code == 504):
            limits.update({k: len(group) // 2 for k in group})
        # Only a transient reference lookup timeout without provider instructions
        # can be isolated. Throttling and downstream failures keep the global pause.
        from urllib.error import URLError
        timed_out = (isinstance(error, TimeoutError)
                     or isinstance(error, URLError) and isinstance(error.reason, TimeoutError)
                     or isinstance(error, HTTPError) and error.code == 504
                     and not (error.headers or {}).get("Retry-After"))
        if querying_reference and timed_out:
            delays.update({k: until.isoformat() for k in group})
            return dict(snapshot, rotation=rotation + group, lookupAfter=delays,
                        issue="reference_timeout", retrySizes=limits)
        return dict(snapshot, rotation=rotation + group, resumeAfter=until.isoformat(),
                    issue=type(error).__name__, retrySizes=limits)
    for k in group:
        limits.pop(k, None)
    if not limits:
        snapshot.pop("retrySizes", None)
    rows.update(pending)
    # A later group can conflict with a prior candidate. Keep both out of the
    # positive totals, including conflicts with any already registered entity.
    taken = Counter(m[7:] for c in companies for m in c.get("members", []) if m.startswith("entity:"))
    taken.update(row["registration"] for row in rows.values() if "registration" in row)
    securities = Counter(row["isin"] for row in rows.values() if "isin" in row)
    entity_owners = defaultdict(set)
    for c in companies:
        for lid in c["listingIds"]:
            if filing_leis.get(lid):
                entity_owners[filing_leis[lid]].add(c["id"])
        for member in c.get("members", []):
            if member.lower().startswith("lei:"):
                entity_owners[member[4:].upper()].add(c["id"])
        if c.get("issuerLei"):
            entity_owners[c["issuerLei"]].add(c["id"])
    for key, row in rows.items():
        if row.get("lei"):
            entity_owners[row["lei"]].add(key)
    for key, row in rows.items():
        if row.get("lei") and entity_owners[row["lei"]] != {key}:
            row["status"] = "identity_conflict"
        if taken[row.get("registration")] > 1 or securities[row.get("isin")] > 1:
            row["status"] = "identity_conflict"
    return snapshot


def admission_order(directory, registry):
    """Map enabled signed additions to exact canonical issuers, never by name.

    None means the snapshot cannot be used. An empty map is a valid snapshot
    without eligible signed arrivals. Several share classes share one turn.
    """
    from company_history import same_snapshot
    if not isinstance(directory, dict):
        return None
    coverage = directory.get("coverage")
    companies = directory.get("companies")
    if (not same_snapshot(directory, registry) or registry.get("signed") is not True
            or not isinstance(coverage, dict) or not isinstance(companies, list)
            or not all(isinstance(c, dict) for c in companies)
            or coverage != registry.get("companyCoverage")):
        return None
    for field, expected in (("generation", directory["generation"]), ("total", len(companies)),
                            ("listed", sum(c.get("kind") == "listed" for c in companies)),
                            ("unlisted", sum(c.get("kind") == "unlisted" for c in companies))):
        for counts in (coverage, registry["companyCoverage"]):
            if field == "total" or field in counts:
                if type(counts.get(field)) is not int or counts[field] != expected:
                    return None
    owners, listings = {}, {}
    seen = set()
    for c in companies:
        if (c.get("kind") not in ("listed", "unlisted") or not isinstance(c.get("id"), str)
                or not c["id"] or c["id"] in seen):
            return None
        seen.add(c["id"])
        for field, mapping in (("members", owners), ("listingIds", listings)):
            keys = c.get(field, [])
            if not isinstance(keys, list):
                return None
            for key in keys:
                if not isinstance(key, str) or not key or (key in mapping and mapping[key]["id"] != c["id"]):
                    return None
                mapping[key] = c
    result = {}
    additions = registry.get("added", [])
    if not isinstance(additions, list):
        return None
    known = set()
    for row in additions:
        if not isinstance(row, dict) or not isinstance(row.get("id"), str) or row["id"] in known:
            return None
        known.add(row["id"])
        company = owners.get(row["id"])
        admitted = row.get("admittedGeneration")
        if not company:
            continue
        if (row.get("status") != "enabled" or company["kind"] != row.get("kind")
                or type(admitted) is not int or not 0 < admitted <= directory["generation"]):
            return None  # a conflicting member must not fall through to ordinary lookups
        key = company["id"]
        result[key] = min(admitted, result.get(key, admitted))
    return result


def official_cycle(directory, prior, now, fetch, budget=10, *, clock=None, registry=None):
    """Rotate all eligible entities. Keep missing keys and collisions in review."""
    from collections import Counter
    from company_history import company_key, same_snapshot
    from urllib.error import HTTPError
    if type(budget) is not int or budget < 0:
        raise ValueError("invalid official budget")
    arrivals = admission_order(directory, registry) if registry is not None else {}
    if arrivals is None:
        return prior  # wait for directory regeneration, preserving all backoff state
    current = same_snapshot(directory, prior) or (registry is None and not directory.get("payloadHash"))
    companies = {c["id"]: c for c in directory["companies"]}
    if len(companies) != len(directory["companies"]):
        raise ValueError("duplicate directory identity")
    targets = {k: official_target(c) for k, c in companies.items()}
    counts = Counter(targets.values())
    today = now.date()
    states, due = {}, []
    for key, c in companies.items():
        identity = company_key(c)
        record = prior.get("records", {}).get(key, {})
        if record.get("identity") != identity:
            record = {}
        row = states[key] = {"identity": identity, "status": "queued"}
        if not targets[key] or counts[targets[key]] != 1:
            row["status"] = "needs_identity_review"
            continue
        # Scheduling survives a directory refresh. Evidence must match this
        # exact generation, payload and issuer before it can be projected.
        if record.get("attempted"):
            row["attempted"] = record["attempted"]
        if not current:
            record = {}
        if record.get("status") in ("retry", "needs_evidence_review", "expired"):
            row.update(status=record["status"], attempted=record.get("attempted"))
        if record.get("matched") and isinstance(record.get("facts"), dict):
            try:
                age = (today - datetime.fromisoformat(record["matched"]).date()).days
            except (TypeError, ValueError):
                age = -1
            if 0 <= age < 30:
                row.update(matched=record["matched"], facts=record["facts"], status=record.get("status"),
                           attempted=record.get("attempted"))
                if age < 7:
                    continue
            elif row["status"] != "retry":
                row["status"] = "expired"
        due.append(key)
    # Preserve FIFO within both groups. Alternate the first turn even with budget=1.
    from collections import deque
    turn = "unlisted" if prior.get("nextKind") == "unlisted" else "listed"
    # Keep unsuccessful turns ahead of tomorrow's arrivals, behind current waiters.
    previous = prior.get("rotation", []) + prior.get("retryTail", [])
    backlog = set(previous)
    fifo = rotate_ids(due, previous)
    # Migrate the old listing-first queue once. Keep turns already assigned
    # ahead of retries and new arrivals, even as the directory keeps growing.
    order = [k for k in fifo if k in backlog and "nextKind" in prior]
    assigned = set(order)
    waiting = {kind: deque() for kind in ("listed", "unlisted")}
    for key in fifo:
        if key not in assigned:
            waiting[companies[key]["kind"]].append(key)
    queues = (waiting[turn], waiting["listed" if turn == "unlisted" else "unlisted"])
    while any(queues):
        for queue in queues:
            if queue:
                order.append(queue.popleft())

    old = prior.get("providerResume", {})
    pauses = {}
    for provider in ("gleif", "brreg"):
        until = pending_until(old.get(provider, prior.get("resumeAfter")), now)
        if until:
            pauses[provider] = until.isoformat()
    # Promote first attempts only. Alternate listed and unlisted within a
    # small slice of the existing budget. Even a one-call run shares turns.
    first_kind = prior.get("admissionKind", "listed")
    early = [k for k in order if k in arrivals and not states[k].get("attempted")]
    early.sort(key=lambda k: (companies[k]["kind"] != first_kind, arrivals[k], k))
    leaders = {}
    for key in early:
        leaders.setdefault(companies[key]["kind"], key)
    # A provider pause cannot spend a slot or move the ordinary queue.
    share = min(2, max(1, budget // 3)) if budget > 1 else int(not prior.get("fifoFirst"))
    promoted = 0
    attempted = {}
    for key, priority in ([(k, True) for k in leaders.values()] + [(k, False) for k in order]):
        if len(attempted) >= budget:
            break
        if key in attempted or (priority and promoted >= share):
            continue
        row, c, target = states[key], companies[key], targets[key]
        provider = "brreg" if target[0] == "brreg" else "gleif"
        if provider in pauses:
            continue
        attempted[key] = True
        if priority:
            promoted += 1
            first_kind = "unlisted" if c["kind"] == "listed" else "listed"
        turn = "listed" if c["kind"] == "unlisted" else "unlisted"
        row.update(attempted=now.isoformat(), status="retry")
        try:
            facts = official_match(c, target, fetch(official_url(c, target)))
        except HTTPError as exc:
            if exc.code in (403, 429) or 500 <= exc.code < 600:
                pauses[provider] = retry_time(exc, clock() if clock else now, timedelta(hours=1)).isoformat()
        except (OSError, ValueError, TypeError, KeyError, AttributeError, IndexError):
            continue
        else:
            if facts:
                row.update(status="matched", matched=today.isoformat(), facts=facts)
            else:
                row.pop("matched", None)
                row.pop("facts", None)
                row["status"] = "needs_evidence_review"
    remaining = [key for key in order if key not in attempted]
    retries = [key for key in attempted if states[key]["status"] != "matched"]
    return {"records": states, "rotation": remaining, "retryTail": retries,
            "providerResume": pauses, "nextKind": turn, "admissionKind": first_kind,
            "fifoFirst": (promoted == len(attempted)) if attempted else bool(prior.get("fifoFirst")),
            "generation": directory.get("generation"), "payloadHash": directory.get("payloadHash"),
            "attribution": ["Brønnøysundregistrene · NLOD 2.0", "GLEIF · CC0"]}


def run(now: datetime | None = None, root: Path = ROOT, fetch_web=None, fetch_feeds=None, batch_size: int = BATCH, *,
        fetch_official=None) -> dict:
    clock = (lambda: datetime.now(timezone.utc)) if now is None else None
    now = now or datetime.now(timezone.utc)
    out_dir = root / "data" / "news-universe"
    out_dir.mkdir(parents=True, exist_ok=True)
    if fetch_web is None or fetch_feeds is None:
        import sources  # network access only when actually collecting
        fetch_web = fetch_web or (lambda *args: sources.news(*args, strict=True))
        if fetch_feeds is None:
            fetch_feeds = {"newsweb": lambda: sources.newsweb(200, strict=True),
                           "mfn": lambda: sources.mfn(120, strict=True)}
    companies = universe(root)
    index = load(out_dir / "index.json", {})
    # Old "checked" entries also counted failures. Use them only to seed rotation.
    pool = {c["id"]: c for c in companies}
    old = index.get("queries", {})
    keys = {k: hashlib.sha256(json.dumps([c["name"], c["venue"]]).encode()).hexdigest()
            for k, c in pool.items()}
    queries = {k: v for k, v in old.items() if k in pool and v.get("identity") == keys[k]}
    previous = index.get("rotation")
    if previous is None:
        previous = [c["id"] for c in pick_batch(companies, index.get("checked", {}), len(pool))]
    order = rotate_ids(pool, previous)
    batch = [pool[k] for k in order[:max(0, batch_size)]]
    # N41 runs first in the same scan. Honour a shared RSS backoff without
    # consuming listing turns or suppressing independent exchange feeds.
    gate = NewsGate(now, clock)
    web_resume = shared_news_pause(root, now)
    probing = repeated_backpressure(root)
    if web_resume or recovered_this_scan(root, now, index):
        batch = []
    elif probing:
        batch = batch[:1]
    outcomes = {}
    print(f"News universe: {len(companies)} listings outside the hourly scan; searching {len(batch)} this run")
    feeds = fetch_feeds if isinstance(fetch_feeds, dict) else {"combined": fetch_feeds}
    feed_items, providers = [], {}
    for provider, collect in feeds.items():
        try:
            rows = collect()
            if not isinstance(rows, list) or not all(isinstance(item, dict) for item in rows):
                raise ValueError("invalid disclosure response")
            # Validate this feed independently before combining it with the other one.
            feed_items.extend(disclosures(companies, rows, now))
            providers[provider] = {"status": "received" if rows else "empty", "count": len(rows)}
        except Exception as error:
            print(f"  ! {provider}: {type(error).__name__}")
            providers[provider] = {"status": "retry"}
    successes = sum(v["status"] != "retry" for v in providers.values())
    feed_status = ("retry" if not successes else "partial" if successes < len(providers)
                   else "received" if any(v["count"] for v in providers.values()) else "empty")
    # The rotating queue may be first after a shared pause. Probe serially
    # so a new refusal stops the next scheduled web search immediately.
    # N41 overwrites its own snapshot between the two searches. A bounded
    # primary receipt must still constrain this job if that clears the pause.
    receipt = primary_receipt_path()
    progress = load(receipt, {}) if receipt else {}
    plan = rss_plan(progress) if receipt else None
    limited = progress.get("limitRecovery") is True
    recovering = recovery_scan(index, root) or probing or limited
    limit = 1 if probing else RECOVERY_ROTATING if recovering else None
    if plan is not None:
        limit = 1 if probing else plan["share"]
    items = finish(feed_items + web_news(batch, fetch_web, now, workers=1 if recovering or plan else 2,
                                        outcomes=outcomes, gate=gate, request_limit=limit, plan=plan))
    web_resume = gate.until or web_resume
    # Leave entirely skipped listings at the front without changing timestamps.
    batch = [c for c in batch if outcomes[c["id"]] != "deferred"]
    rotated = {c["id"] for c in batch}
    added = merge_months(items, out_dir)
    stamp = now.strftime("%Y-%m-%dT%H:%M:%SZ")
    for c in batch:
        key = c["id"]
        record = queries.setdefault(key, {"identity": keys[key]})
        record.update(status=outcomes[key], attempted=stamp)
        if outcomes[key] == "complete":
            record["success"] = stamp
    checked = {k: v["success"] for k, v in queries.items() if v.get("success")}
    recent = write_latest(out_dir, now)
    months = []
    for path in sorted(out_dir.glob("[0-9][0-9][0-9][0-9]-[0-9][0-9].json"), reverse=True):
        months.append({"month": path.stem, "count": len(load(path, {"items": []})["items"])})
    per_company = {}
    for x in recent:
        per_company[x["ticker"]] = per_company.get(x["ticker"], 0) + 1
    official = index.get("official", {})
    if fetch_official is not None:
        directory = load(root / "data/company-directory-v1.json", {})
        registry = load(root / "data/onboarding-registry.json", {})
        # The directory may be one run behind an admission. Never join across snapshots.
        official = official_cycle(directory, official, now, fetch_official, clock=clock, registry=registry or {})
    previous_index = index
    index = {"generated": stamp, "listings": len(companies), "batchSize": batch_size,
             "checkedOnce": sum(1 for c in companies if c["id"] in checked), "months": months,
             "total": sum(m["count"] for m in months), "companiesWithNews7d": len(per_company),
             "checked": checked, "queries": queries, "exchangeFetch": feed_status, "exchangeSources": providers,
             "rotation": [key for key in order if key not in rotated] + [c["id"] for c in batch],
             "sources": ["Oslo NewsWeb", "MFN", "Google News RSS search"]}
    contacted = any(outcomes[key] != "needs_search_alias" for key in rotated)
    attach_search_progress(index, previous_index, root, gate, rotated=contacted,
                           collision=plan.get("collision") if plan else None)
    if web_resume:
        index["webResumeAfter"] = web_resume.isoformat()
    if official:
        index["official"] = official
    temp = out_dir / "index.json.tmp"
    temp.write_text(json.dumps(index, ensure_ascii=False, indent=1) + "\n", encoding="utf-8", newline="\n")
    temp.replace(out_dir / "index.json")
    print(f"  added {sum(added.values())} items; {index['total']} stored; {index['checkedOnce']} of {len(companies)} listings searched at least once")
    return {"added": added, "batch": [c["id"] for c in batch], "index": index}


if __name__ == "__main__":
    # Disabled unless separately activated for the existing scan.
    run(fetch_official=official_fetch if os.getenv("STOCKWATCH_OFFICIAL_ENRICHMENT") == "1" else None)
