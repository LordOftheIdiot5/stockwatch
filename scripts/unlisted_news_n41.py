"""N41 private-company news: reuse existing open-web metadata provider.

Separate research identities from traded securities; no automatic IPO
promotion, quote inputs, article bodies, alerts or new licensed feeds.
"""
from datetime import datetime, timezone, timedelta
from email.utils import parsedate_to_datetime
import hashlib
import json
from pathlib import Path
from urllib.parse import urlsplit
from urllib.error import HTTPError
from news_quality import has_phrase, norm, topic

ROOT = Path(__file__).resolve().parents[1]
SEED = ROOT / "data/unlisted-news-reviewed-n41.json"
OUTPUT = ROOT / "data/unlisted-news-latest-n41.json"
BATCH = 24  # Keep the existing per-run provider volume as the directory grows.
LIMIT = 15
DAYS = 30


def relevant_name(company, title):
    import re
    # The museum and the investment company share a name and a founder.
    if company.get("id") == "kistefos" and re.search(
            r"\b(?:museum\w*|artistic|sculpture\w*|exhibitions?|kunstmuseum|skulptur\w*|utstilling\w*)\b",
            title, re.I):
        return False
    return any(has_phrase(title, alias) for alias in [*company["aliases"], search_alias(company)])


def search_alias(company):
    """Drop trailing company-form punctuation left by onboarding, never the distinctive name."""
    import re
    alias = company["aliases"][0]
    if not company.get("onboarding"):
        return alias
    # Use a trading name only for the corresponding reviewed registry identity.
    if company.get("onboarding") == "entity:NL:30046259" and norm(alias) == norm("Coöperatieve Rabobank U.A."):
        return "Rabobank"
    if company.get("onboarding") == "entity:DK:37474592" and norm(alias) == norm("NCT Offshore A/S"):
        return "NCT Offshore"
    clean = re.sub(r"(?:\s+Co\.)?,$", "", alias, flags=re.I).strip()
    return clean if len(clean) >= 5 and len(clean.split()) >= 2 else alias


def candidate(company, raw, now, *, retained=False):
    title = raw.get("title")
    url = raw.get("url")
    publisher = raw.get("publisher")
    if not all(isinstance(x, str) and x.strip() for x in (title, url, publisher)):
        return None
    if raw.get("junk") or len(title)>500 or len(url)>4096 or len(publisher)>150:
        return None
    if any("\ud800" <= ch <= "\udfff" for ch in title + url + publisher):
        return None
    if not relevant_name(company, title):
        return None
    try:
        u = urlsplit(url)
        if (u.scheme != "https" or u.netloc != "news.google.com"
                or not u.path.startswith("/rss/articles/")):
            return None
        if retained:
            if (raw.get("dateType") != "reported publication time"
                    or raw.keys() - {"id", "company", "date", "category", "title", "url",
                                     "publisher", "tier", "dateType"}):
                return None
            date = datetime.fromisoformat(raw.get("date"))
        else:
            if not isinstance(raw.get("published"), str):
                return None
            date = parsedate_to_datetime(raw["published"])
        if date.tzinfo is None:
            return None
        date = date.astimezone(timezone.utc)
    except (ValueError, TypeError, OverflowError):
        return None
    if date > now or date < now-timedelta(days=DAYS):
        return None
    ident = "web-"+hashlib.sha256((company["id"]+"\n"+url).encode()).hexdigest()
    if retained and raw.get("id") != ident:
        return None
    return {"id": ident,
            "company": company["id"], "date": date.isoformat(), "category": topic(title),
            "title": title, "url": url, "publisher": publisher,
            "tier": "named reference", "dateType": "reported publication time"}


def news_identity(company):
    return hashlib.sha256(json.dumps([company.get("onboarding"), company["aliases"]]).encode()).hexdigest()


def collect(registry, prior, fetch, now, *, shared_pause=None, clock=None, yield_turn=False, plan=None):
    items, status = [], {}
    from news_universe import unlisted_order, pending_until, retry_time, rss_key
    provider = prior.get("provider", {})
    resume = pending_until(provider.get("resumeAfter"), now)
    shared = (provider.get("pauseOrigin") == "shared" or not resume)
    if shared_pause and shared_pause > now:
        if resume and shared_pause > resume:
            shared = True
        resume = max(resume or shared_pause, shared_pause)
    blocked = bool(resume)
    failures = provider.get("failures", 0)
    if type(failures) is not int or failures < 0:
        failures = 0
    unavailable = provider.get("httpStatus") if blocked and not shared else None
    successful = 0
    companies = {c["id"]: c for c in registry["companies"]}
    order = unlisted_order(companies, prior)
    attempted = 0
    # After repeated backpressure, try one company before resuming the
    # normal batch on a later scan. Keep unattempted companies in order.
    probing = failures >= 2
    limit = 1 if probing else min(BATCH, plan["share"]) if plan else BATCH
    submitted = []
    reserved = set()
    by_company = {}
    prior_items = prior.get("items")
    for item in prior_items if isinstance(prior_items, list) else []:
        if (isinstance(item, dict) and item.get("tier") == "named reference"
                and isinstance(item.get("company"), str) and isinstance(item.get("title"), str)):
            by_company.setdefault(item["company"], []).append(item)
    for ident in order:
        company = companies[ident]
        identity = news_identity(company)
        previous = prior.get("coverage", {}).get(ident, {})
        old = by_company.get(ident, [])
        if "identity" not in previous and not company.get("onboarding"):
            old = [x for x in old if any(has_phrase(x.get("title",""), a) for a in company["aliases"])]
        elif previous.get("identity") != identity:
            old = []
        rows = []
        error = None
        if blocked:
            state = "queued" if shared else "provider_skipped_after_error"
            if not shared:
                error = unavailable
        elif yield_turn or attempted >= limit:
            state = "queued"
        elif plan and (key := rss_key(search_alias(company), "en")) in plan["seen"]:
            if key not in reserved:
                plan["collision"] = "unlisted"
            state = "queued"
        else:
            if plan:
                reserved.add(key)
                plan["seen"].append(key)
            submitted.append(ident)
            attempted += 1
            try:
                raw = fetch(search_alias(company), count=LIMIT, locale="en")
                if not isinstance(raw, list) or not all(isinstance(item, dict) for item in raw):
                    raise ValueError("Invalid results")
                rows = [x for item in raw[:LIMIT] if (x:=candidate(company,item,now))]
                successful += 1
                state = "named_references_observed" if rows else "no_usable_results_or_unconfirmed"
            except HTTPError as exc:
                state, error = "provider_http_error", exc.code
                if exc.code in (403, 429) or 500 <= exc.code < 600:
                    blocked = True
                    shared = False
                    unavailable = exc.code
                    failures = min(failures + 1, 6)
                    delay = timedelta(minutes=15 * 2 ** (failures - 1))
                    resume = retry_time(exc, clock() if clock else now, delay)
            except Exception:
                state = "unconfirmed"
        seen, seen_ids = set(), set()
        # Track the version that actually survives date ordering and deduplication.
        fresh_ids = []
        # Validate before ordering: a broken retained row must not lose a
        # throttle just observed. Stable ordering favours fresh evidence on a tie.
        candidates = [(row, True) for row in rows]
        for item in old:
            retained = candidate(company, item, now, retained=True)
            if retained:
                candidates.append((retained, False))
        for item, fresh in sorted(candidates, key=lambda pair: datetime.fromisoformat(pair[0]["date"]), reverse=True):
            key = norm(item["title"])
            if not key or key in seen or item["id"] in seen_ids:
                continue
            seen.add(key)
            seen_ids.add(item["id"])
            items.append(item)
            if fresh:
                fresh_ids.append(item["id"])
            if len(seen) >= LIMIT:
                break
        status[ident]={"identity":identity,"status":state,"freshNamedReferences":len(fresh_ids),
                       "freshReferenceIds":fresh_ids,
                       "retainedReferences":len(seen)}
        if state in ("queued", "provider_skipped_after_error") and blocked:
            status[ident]["deferredReason"] = "shared_cooldown" if shared else "provider_cooldown"
        if state not in ("queued", "provider_skipped_after_error"):
            status[ident].update(lastAttempt=now.isoformat(), lastOutcome=state)
        elif previous.get("identity") == identity and previous.get("lastAttempt"):
            status[ident].update(lastAttempt=previous["lastAttempt"], lastOutcome=previous.get("lastOutcome"))
        if state in ("named_references_observed", "no_usable_results_or_unconfirmed"):
            status[ident]["lastSuccess"] = now.isoformat()
        elif previous.get("identity") == identity and previous.get("lastSuccess"):
            status[ident]["lastSuccess"] = previous["lastSuccess"]
        if error is not None:
            status[ident]["httpStatus"] = error
    if blocked and not attempted:
        health = "cooldown"
    elif successful < attempted:
        health = "partial" if successful else "unavailable"
    elif not attempted:
        health = "queued" if yield_turn and order else "idle"
    elif probing or provider.get("status") in ("cooldown", "unavailable", "partial"):
        health = "recovered"
    else:
        health = "available"
    summary = {"status":health, "attempted":attempted, "succeeded":successful,
               "deferred":len(order)-attempted}
    if probing and attempted == successful == 1:
        summary["recoveryProbe"] = True
    if not successful and failures:
        summary['failures'] = failures
    if blocked:
        summary.update(pauseOrigin="shared" if shared else "unlisted",
                       httpStatus=unavailable, resumeAfter=resume.isoformat(), failures=failures)
    sent = set(submitted)
    remaining = [ident for ident in order if ident not in sent]
    return {"schema":1, "provider":summary, "rotation":remaining+submitted, "attemptedAt":now.isoformat(),"items":items,"coverage":status,
            "notice":"Open-web headline references only; no verified issuer event, IPO or trading status inferred."}


def main():
    import sources
    registry=json.loads(SEED.read_text(encoding="utf-8"))
    previous=json.loads(OUTPUT.read_text(encoding="utf-8"))
    def paced_news(*args, **kwargs):
        return sources.news(*args, **kwargs, strict=True)

    from news_universe import shared_news_pause, first_queue, load, primary_receipt_path, rss_plan
    path = primary_receipt_path()
    turn = first_queue(load(ROOT / 'data/news-universe/index.json', {}))
    receipt = load(path, {}) if path else {}
    plan = rss_plan(receipt) if path else None
    now = datetime.now(timezone.utc)
    doc = collect(registry, previous, paced_news, now, yield_turn=turn == "rotating" and bool(path),
                  shared_pause=shared_news_pause(ROOT, now), plan=plan, clock=lambda: datetime.now(timezone.utc))
    if path and receipt:
        receipt["rssPlan"] = plan
        temp = path.with_suffix(".tmp")
        temp.write_text(json.dumps(receipt), encoding="utf-8")
        temp.replace(path)
    temp=OUTPUT.with_suffix(".tmp")
    temp.write_text(json.dumps(doc,ensure_ascii=False,indent=2)+"\n",encoding="utf-8")
    temp.replace(OUTPUT)
    print(json.dumps({"attemptedAt":doc["attemptedAt"], "provider":doc["provider"],
                      "count":len(doc["items"])}))


if __name__=="__main__":
    main()
