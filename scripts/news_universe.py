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
    # Add admitted listings missing from the legacy inventories, preserving archive IDs.
    directory = load(root / "data/company-directory-v1.json", {})
    for c in directory.get("companies", []):
        if c.get("kind") != "listed" or not c.get("name"):
            continue
        for ident in c.get("listingIds", []):
            if not ident or ident in seen or ident in watch:
                continue
            seen.add(ident)
            out.append({"id": ident, "name": c["name"], "venue": MIC_VENUE.get(c.get("mic")), "sector": c.get("sector")})
    return sorted(out, key=lambda c: c["id"])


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
        if not published or now - datetime.fromisoformat(published.replace("Z", "+00:00")) > timedelta(days=MAX_AGE_DAYS):
            continue
        title = (f.get("title") or "").strip()
        out.append({"id": item_id(f.get("url"), title), "ticker": c["id"], "name": c["name"], "venue": c["venue"],
                    "sector": c.get("sector"), "type": "disclosure", "headline": title, "english": None, "lang": None,
                    "publisher": "Oslo NewsWeb" if f.get("source") == "newsweb" else "MFN", "url": f.get("url"),
                    "published": published, "regulatory": f.get("regulatory"), "sourceFeed": f.get("source"),
                    "match": "source_issuer_name", "routine": any(m in title.lower() for m in ROUTINE)})
    return out


def web_news(batch: list[dict], fetch, now: datetime, workers: int = 8) -> list[dict]:
    """Open-web headlines for one batch: home language and English."""
    jobs = []
    for c in batch:
        phrase = search_name(c["name"])
        if len(phrase.replace(" ", "")) < 4:
            continue  # too short to search without collecting noise
        for lang in dict.fromkeys([HOME.get(c["venue"], "en"), "en"]):
            jobs.append((c, phrase, lang))
    out = []

    def one(job):
        c, phrase, lang = job
        try:
            return c, fetch(phrase, PER_FEED, lang)
        except Exception as error:  # noqa: BLE001
            print(f"  ! {c['id']} [{lang}]: {type(error).__name__}")
            return c, []

    with ThreadPoolExecutor(max_workers=workers) as pool:
        for c, items in pool.map(one, jobs):
            for i in items:
                published = iso(i.get("published"))
                if not published or i.get("junk"):
                    continue
                if now - datetime.fromisoformat(published.replace("Z", "+00:00")) > timedelta(days=MAX_AGE_DAYS):
                    continue
                title = (i.get("title") or "").strip()
                out.append({"id": item_id(i.get("url"), title), "ticker": c["id"], "name": c["name"], "venue": c["venue"],
                            "sector": c.get("sector"), "type": "news", "headline": title, "english": None,
                            "lang": i.get("lang"), "publisher": i.get("publisher"), "url": i.get("url"),
                            "published": published, "sourceFeed": "google_news_rss", "match": "headline_search",
                            "routine": any(m in title.lower() for m in ROUTINE)})
    return out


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


def run(now: datetime | None = None, root: Path = ROOT, fetch_web=None, fetch_feeds=None, batch_size: int = BATCH) -> dict:
    now = now or datetime.now(timezone.utc)
    out_dir = root / "data" / "news-universe"
    out_dir.mkdir(parents=True, exist_ok=True)
    if fetch_web is None or fetch_feeds is None:
        import sources  # network access only when actually collecting
        fetch_web = fetch_web or sources.news
        fetch_feeds = fetch_feeds or (lambda: sources.newsweb(200) + sources.mfn(120))
    companies = universe(root)
    index = load(out_dir / "index.json", {})
    checked = index.get("checked", {})
    batch = pick_batch(companies, checked, batch_size)
    print(f"News universe: {len(companies)} listings outside the hourly scan; searching {len(batch)} this run")
    items = finish(disclosures(companies, fetch_feeds(), now) + web_news(batch, fetch_web, now))
    added = merge_months(items, out_dir)
    stamp = now.strftime("%Y-%m-%dT%H:%M:%SZ")
    for c in batch:
        checked[c["id"]] = stamp
    recent = write_latest(out_dir, now)
    months = []
    for path in sorted(out_dir.glob("[0-9][0-9][0-9][0-9]-[0-9][0-9].json"), reverse=True):
        months.append({"month": path.stem, "count": len(load(path, {"items": []})["items"])})
    per_company = {}
    for x in recent:
        per_company[x["ticker"]] = per_company.get(x["ticker"], 0) + 1
    index = {"generated": stamp, "listings": len(companies), "batchSize": batch_size,
             "checkedOnce": sum(1 for c in companies if c["id"] in checked), "months": months,
             "total": sum(m["count"] for m in months), "companiesWithNews7d": len(per_company),
             "checked": {c["id"]: checked[c["id"]] for c in companies if c["id"] in checked},
             "sources": ["Oslo NewsWeb", "MFN", "Google News RSS search"]}
    (out_dir / "index.json").write_text(json.dumps(index, ensure_ascii=False, indent=1) + "\n", encoding="utf-8", newline="\n")
    print(f"  added {sum(added.values())} items; {index['total']} stored; {index['checkedOnce']} of {len(companies)} listings searched at least once")
    return {"added": added, "batch": [c["id"] for c in batch], "index": index}


if __name__ == "__main__":
    run()
