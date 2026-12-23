"""Suggest companies to add through the onboarding admin.

Reads the news Stockwatch already stores (data/news-store), finds company names with a
legal-form suffix ("Lerøy Seafood Group ASA", "Amplitude Energy Limited") that are not tracked
anywhere yet, scores them, and resolves each one to a legal identity through GLEIF (LEI,
country, national registration number, ISINs). ISINs are checked against OpenFIGI so only
shares count. The result is data/onboarding-suggestions.json, which the admin shows under
"Suggested companies". Admission is a separate verified HQ operation.

Sources: GLEIF API (CC0), OpenFIGI mapping API (free tier, no key). Both are queried politely,
at most --max-lookups new names per run; earlier answers are cached in the output file.

Usage: python scripts/find_onboarding_suggestions.py [--days 90] [--max-lookups 25] [--offline] [--commit]
"""
import argparse
import json
import re
import subprocess
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
from datetime import datetime, timedelta, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
from sync_onboarding_registry import CARD_LEGAL, name_key as _name_key  # noqa: E402

# Letters NFKD cannot split into ASCII (Ørsted would otherwise become RSTED).
FOLD = str.maketrans({"Ø": "O", "ø": "o", "Æ": "AE", "æ": "ae", "Œ": "OE", "œ": "oe", "ß": "ss", "Đ": "D", "đ": "d", "Ł": "L", "ł": "l"})


def name_key(name, legal=CARD_LEGAL):
    return _name_key(str(name or "").translate(FOLD), legal)

OUT = ROOT / "data/onboarding-suggestions.json"
UA = "stockwatch-onboarding-suggestions/1 (+https://stocks.nordl.dev)"
GLEIF = "https://api.gleif.org/api/v1"
OPENFIGI = "https://api.openfigi.com/v3/mapping"
RECHECK_DAYS = 30
MAX_ITEMS = 25

SUFFIX = (r"(?:ASA|AS|AB|AG|SE|SA|S\.A\.|plc|PLC|Inc\.?|Ltd\.?|Limited|GmbH|Oyj|Oy|NV|N\.V\.|SpA|S\.p\.A\.|"
          r"Corp\.?|Corporation|A/S|KGaA|BV|B\.V\.|SAS|AB \(publ\))")
NAME = re.compile(r"\b((?:(?:[A-ZÆØÅÄÖÜÉ][\w&\-\.'’]*|&)\s){0,4}[A-ZÆØÅÄÖÜÉ][\w&\-\.'’]*\s" + SUFFIX + r")(?=[\s,;:)'’–-]|$)")
EXCHANGE_TAG = re.compile(r"\((?:NYSE|NASDAQ|Nasdaq|TSX|TSXV|ASX|LSE|AIM|OTC|OTCQX|NYSEAMERICAN|CSE|JSE|HKEX|SGX)\s*:\s*[A-Z0-9.\-]+\)")
# Words that start a headline phrase rather than a company name; anything up to the last one is cut.
STOP = {"A", "AN", "THE", "AND", "OF", "WITH", "BY", "FROM", "FOR", "TO", "IN", "ON", "AT", "AS", "HOW", "HAS", "HAVE",
        "WHY", "WHAT", "ANNOUNCES", "ANNOUNCE", "ACQUISITION", "ACQUIRES", "ACQUIRE", "REMAINING", "REPORTING",
        "TRANSACTIONS", "TRANSACTION", "PARTNERSHIP", "STRATEGIC", "AGREEMENT", "CONTRACT", "AWARDED", "SIGNS",
        "WINS", "ORDER", "MERGER", "COMPLETION", "COMPLETES", "COMPLETED", "INTO", "ENTERED", "REG", "FORM",
        "SHARES", "SHARE", "IN", "OG", "MED", "AV", "FRA", "TIL", "PÅ", "TILDELT", "AVTALE", "DATTERSELSKAP",
        "SIGNERER", "INTENSJONSAVTALE", "UND", "MIT", "VON", "DER", "DIE", "DAS", "ET", "DE", "LA", "LE", "EN"}
BAD_KEYS = {"CO", "AND", "THE"}


def now_iso():
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat()


def read(path, default=None):
    p = ROOT / path
    return json.loads(p.read_text(encoding="utf-8")) if p.exists() else default


def tracked_index():
    """Name keys, first words, ISINs and tickers of everything Stockwatch already follows."""
    keys, firsts, isins, tickers = set(), set(), set(), set()

    def add(name):
        k = name_key(name, CARD_LEGAL)
        if k:
            keys.add(k)
            firsts.add(k.split()[0])

    for x in (read("watchlist.json", {}) or {}).get("tickers", []):
        tickers.add(str(x.get("ticker") or "").upper())
        for n in [x.get("name"), *(x.get("aliases") or [])]:
            if n:
                add(n)
        if x.get("isin"):
            isins.add(x["isin"])
    for f in ("data/listing-coverage-v1.json", "data/grid-listing-expansion-v1.json"):
        for r in (read(f, {}) or {}).get("records", []):
            if r.get("name"):
                add(r["name"])
            if r.get("isin"):
                isins.add(r["isin"])
    for x in (read("data/onboarding-registry.json", {}) or {}).get("added", []):
        if x.get("name"):
            add(x["name"])
        if x.get("isin"):
            isins.add(x["isin"])
    for x in (read("data/unlisted-news-reviewed-n41.json", {}) or {}).get("companies", []):
        for n in [x.get("name"), *(x.get("aliases") or [])]:
            if n:
                add(n)
    roots = {ticker_root(t) for t in tickers if len(ticker_root(t)) >= 3}
    return {"keys": keys, "firsts": firsts, "isins": isins, "tickers": tickers, "roots": roots}


def clean(raw):
    """Cut headline words before the company name; None when nothing name-like is left."""
    words = raw.replace("’", "'").split()
    # A financial headline can join two names into a spurious issuer.
    if any(w.upper() in {"UPGRADES", "DOWNGRADES", "REITERATES"} for w in words):
        return None
    cut = 0
    for i, w in enumerate(words[:-1]):
        if w.upper().strip(".,'") in STOP:
            cut = i + 1
    words = words[cut:]
    if len(words) < 2:
        return None
    name = " ".join(words).strip(" -–:")
    key = name_key(name, CARD_LEGAL)
    if not key or key in BAD_KEYS or len(key) < 3 or key.isdigit():
        return None
    return name, key


def ticker_root(t):
    return re.split(r"[.\-]", str(t or "").upper())[0]


def is_tracked(key, idx):
    words = key.split()
    acronym = "".join(w[0] for w in words if w != "AND") if len(words) > 1 else None
    return key in idx["keys"] or words[0] in idx["firsts"] or (acronym and acronym in idx["roots"])


def mentions(items, idx, since):
    """Untracked company names in stored headlines, with their evidence."""
    found = {}
    for it in items:
        published = str(it.get("published") or "")
        if published[:10] < since:
            continue
        headline = str(it.get("english") or it.get("headline") or "").strip()
        if not headline or headline.isupper():
            continue  # all-caps headlines have no usable name boundaries
        own = name_key(it.get("name") or "", CARD_LEGAL)
        bare = EXCHANGE_TAG.sub(" ", headline)
        # Weight: 1 when the tracked company is named in the headline too (a real co-mention),
        # 0.3 when the article only reached us through the tracked company's feed or a name collision.
        weight = 1.0 if own and own.split()[0] in name_key(bare, CARD_LEGAL).split() else 0.3
        for raw in NAME.findall(headline):
            got = clean(raw)
            if not got:
                continue
            name, key = got
            if is_tracked(key, idx) or (own and (key == own or key.split()[0] == own.split()[0])):
                continue
            f = found.setdefault(key, {"key": key, "name": name, "score": 0.0, "articles": set(), "coMentioned": set(), "evidence": [],
                                       "tagged": False})
            after = headline[headline.find(raw) + len(raw):][:30]
            if EXCHANGE_TAG.match(after.lstrip()):
                f["tagged"] = True  # "Amarc Resources Ltd. (TSXV:AHR)": listed somewhere, whatever GLEIF says
            url = it.get("url") or ""
            if url in f["articles"]:
                continue
            f["articles"].add(url)
            f["score"] += weight
            if it.get("ticker"):
                f["coMentioned"].add(it["ticker"])
            if len(f["evidence"]) < 3:
                f["evidence"].append({"headline": headline[:240], "url": url if url.startswith("https://") else None,
                                      "published": published[:10], "ticker": it.get("ticker")})
            if len(name) > len(f["name"]) and name_key(name, CARD_LEGAL) == key:
                f["name"] = name
    return found


class Net:
    """Polite JSON client: fixed pause between calls to each host, small retry on 429/5xx."""

    def __init__(self, offline=False, pause=None):
        self.offline = offline
        self.pause = pause or {"api.gleif.org": 1.2, "api.openfigi.com": 2.6}
        self.last = {}

    def call(self, url, body=None):
        if self.offline:
            raise RuntimeError("offline")
        host = urllib.parse.urlparse(url).hostname
        wait = self.pause.get(host, 1.0) - (time.time() - self.last.get(host, 0))
        if wait > 0:
            time.sleep(wait)
        data = json.dumps(body).encode() if body is not None else None
        headers = {"User-Agent": UA, "Accept": "application/json"}
        if data:
            headers["Content-Type"] = "application/json"
        for attempt in range(3):
            self.last[host] = time.time()
            try:
                with urllib.request.urlopen(urllib.request.Request(url, data=data, headers=headers), timeout=20) as r:
                    return json.loads(r.read(2_000_000))
            except urllib.error.HTTPError as e:
                if e.code == 404:
                    return None
                if e.code not in (429, 500, 502, 503) or attempt == 2:
                    raise
                time.sleep(10 * (attempt + 1))
        return None


def gleif_record(net, name, key):
    """Exact legal-name match in GLEIF (ACTIVE entities only); None when unsure."""
    q = urllib.parse.urlencode({"filter[entity.legalName]": name, "filter[entity.status]": "ACTIVE", "page[size]": "5"})
    hits = (net.call(f"{GLEIF}/lei-records?{q}") or {}).get("data") or []
    if not hits:
        q = urllib.parse.urlencode({"field": "entity.legalName", "q": name})
        for c in ((net.call(f"{GLEIF}/fuzzycompletions?{q}") or {}).get("data") or [])[:5]:
            lei = (((c.get("relationships") or {}).get("lei-records") or {}).get("data") or {}).get("id")
            if lei and name_key(c.get("attributes", {}).get("value"), CARD_LEGAL) == key:
                rec = (net.call(f"{GLEIF}/lei-records/{lei}") or {}).get("data")
                if rec:
                    hits.append(rec)
    if len(hits) >= 5:  # truncated result cannot establish uniqueness
        return None
    exact = [h for h in hits if name_key(h["attributes"]["entity"]["legalName"]["name"], CARD_LEGAL) == key
             and h["attributes"]["entity"].get("status") == "ACTIVE"]
    return exact[0] if len(exact) == 1 else None


def equity_isins(net, isins):
    """ISINs OpenFIGI knows as shares, each with how many listings it has."""
    out = {}
    for i in range(0, min(len(isins), 30), 10):
        chunk = isins[i:i + 10]
        jobs = [{"idType": "ID_ISIN", "idValue": x, "marketSecDes": "Equity"} for x in chunk]
        answer = net.call(OPENFIGI, jobs) or []
        for x, a in zip(chunk, answer):
            rows = [d for d in (a.get("data") or []) if d.get("securityType2") in ("Common Stock", "Depositary Receipt", "Preference")
                    or d.get("securityType") in ("Common Stock", "Ordinary Shares")]
            if rows:
                out[x] = len(rows)
    return out


def resolve(net, item, idx):
    checked = now_iso()
    try:
        rec = gleif_record(net, item["name"], item["key"])
    except Exception as e:  # network trouble: try again next run
        return {"status": "error", "error": type(e).__name__, "checkedAt": checked}
    if not rec:
        return {"status": "needs_human", "reason": "no single exact match in GLEIF", "checkedAt": checked}
    ent = rec["attributes"]["entity"]
    lei = rec["id"]
    res = {"registrationStatus": (rec["attributes"].get("registration") or {}).get("status"),
           "lei": lei, "legalName": ent["legalName"]["name"], "country": (ent.get("legalAddress") or {}).get("country"),
           "registrationNumber": ent.get("registeredAs"), "checkedAt": checked,
           "sourceUrl": f"https://search.gleif.org/#/record/{lei}"}
    try:
        isins = [d["attributes"]["isin"] for d in ((net.call(f"{GLEIF}/lei-records/{lei}/isins?page%5Bsize%5D=100") or {}).get("data") or [])]
        shares = equity_isins(net, isins) if isins else {}
    except Exception as e:
        return {"status": "error", "error": type(e).__name__, "checkedAt": checked}
    if shares:
        if any(x in idx["isins"] for x in shares):
            return {**res, "status": "tracked"}
        if len(shares) != 1:
            return {**res,"status":"needs_human","ambiguousSecurities":True,"reason":"Multiple share identifiers"}
        isin = next(iter(shares))
        return {**res, "status": "listed", "isin": isin}
    if res["country"] and res["registrationNumber"]:
        return unknown_listing(res)
    return {**res, "status": "needs_human", "reason": "GLEIF has no registration number"}


def unknown_listing(res):
    # An empty OpenFIGI mapping is not positive evidence of private status.
    return {**res, "status": "needs_human", "reason": "Listing status needs independent evidence"}


def stale(res):
    if not res or res.get("status") == "error" or (res.get("lei") and "registrationStatus" not in res):
        return True
    try:
        return datetime.fromisoformat(res["checkedAt"]) < datetime.now(timezone.utc) - timedelta(days=RECHECK_DAYS)
    except (KeyError, ValueError):
        return True


def counterparties(dataset, idx, since):
    """Reuse dated issuer disclosures. A counterparty is a lead only."""
    nodes = {e['id']:e for e in dataset.get('entities', [])}
    leads = []
    for r in dataset.get('relationships', []):
        date = r.get('disclosedOn') or ''
        url = r.get('sourceUrl') or ''
        if (r.get('evidenceStatus') != 'issuer_disclosed' or date < since or
                not url.startswith('https://') or not r.get('subject')):
            continue
        a, b = nodes.get(r['from']), nodes.get(r['to'])
        if not a or not b:
            continue
        for lead, other in ((a,b),(b,a)):
            key = name_key(lead['name'])
            if not key or key in idx['keys'] or name_key(other['name']) not in idx['keys']:
                continue
            leads.append(dict(key=key,name=lead['name'],tagged=bool(lead.get('listingId')),
                              url=url,published=date,headline=r['subject'][:240]))
    return leads


def expansion_leads(expansion, instruments, idx):
    """Reference-only candidates; never evidence of an active listing or rights."""
    refs = {}
    for r in instruments.get("records", []):
        refs.setdefault((r.get("figi"), r.get("mic")), []).append(r)
    # Include the broader retained reference universe, not just the historical expansion.
    seen = set()
    for r in [*expansion.get("records", []), *instruments.get("records", [])]:
        identity = (r.get("figi"), r.get("mic"))
        if identity in seen:
            continue
        seen.add(identity)
        key = name_key(r.get("name") or "")
        matches = refs.get((r.get("figi"), r.get("mic")), [])
        if (not key or key in idx["keys"] or len(matches) != 1 or
                r.get("securityType") != "Common Stock" or not r.get("figi") or
                any(r.get(k) != matches[0].get(k) for k in ("name", "ticker", "securityType", "shareClassFIGI"))):
            continue
        yield dict(key=key, name=r["name"], tagged=True, url="https://www.openfigi.com/api/documentation",
                   published=(r.get("sourceObservedAt") or "")[:10], headline="Instrument reference lead: " + r["figi"], referenceOnly=True)


def build(items, idx, prior, net, days, max_lookups, today=None, relationships=None, expansion=None, instruments=None):
    today = today or datetime.now(timezone.utc).date()
    since = (today - timedelta(days=days)).isoformat()
    cache = dict((prior or {}).get("resolutions") or {})
    cache = {k: unknown_listing(v) if v.get("status") == "unlisted" else v for k, v in cache.items()}
    first_seen = {x["key"]: x.get("firstSeen") for x in (prior or {}).get("items", [])}
    found = mentions(items, idx, since)
    for lead in [*counterparties(relationships or {}, idx, since), *expansion_leads(expansion or {}, instruments or {}, idx)]:
        f = found.setdefault(lead['key'], dict(key=lead['key'],name=lead['name'],score=0.0,articles=set(),
                                               coMentioned=set(),evidence=[],tagged=False))
        if not lead.get("referenceOnly"):
            f["directDiscovery"] = True
        elif not f["articles"]:
            f["referenceOnly"] = True
        f['tagged'] |= lead['tagged']
        if lead['url'] not in f['articles']:
            f['articles'].add(lead['url'])
            f['score'] += 1
            if len(f['evidence']) < 3:
                f['evidence'].append({k:lead[k] for k in ('headline','url','published')})
    ranked = sorted(found.values(), key=lambda f: (-f["score"], -len(f["articles"]), f["key"]))
    lookups = 0
    # Resolve never-attempted leads first, then oldest cached attempts.
    lookup_order = sorted(ranked, key=lambda f: ((cache.get(f["key"]) or {}).get("checkedAt") or "", bool(f.get("referenceOnly") and not f.get("directDiscovery")), -f["score"], f["key"]))
    for f in lookup_order:
        if f["score"] < 0.3 or not stale(cache.get(f["key"])):
            continue
        if lookups >= max_lookups:
            break
        cache[f["key"]] = resolve(net, f, idx)
        lookups += 1
    out = []
    # Rotate the review shortlist independently of the lookup budget.
    # Prefer legal-identity evidence, then leads least recently shown.
    shown = dict((prior or {}).get("lastShown") or {})
    def review_priority(f):
        r = cache.get(f["key"]) or {}
        return (not bool(r.get("lei") and r.get("registrationNumber")), shown.get(f["key"], ""), -f["score"], f["key"])
    for f in sorted(ranked, key=review_priority):
        res = cache.get(f["key"]) or {"status": "pending"}
        if res.get("status") == "tracked":
            continue
        ready = res.get("status") == "listed" or bool(res.get("lei") and res.get("registrationNumber"))
        if not (f["score"] >= 1 or (ready and f["score"] >= 0.3)):
            continue
        out.append({"key": f["key"], "name": f["name"], "score": round(f["score"], 2), "articles": len(f["articles"]),
                    "tickerMentioned": bool(f["tagged"] or res.get("ambiguousSecurities")), "coMentioned": sorted(f["coMentioned"])[:5], "evidence": f["evidence"],
                    "firstSeen": first_seen.get(f["key"]) or today.isoformat(), "resolution": res})
        if len(out) >= MAX_ITEMS:
            break
    for row in out:
        shown[row["key"]] = today.isoformat()
    shown = {k: v for k, v in shown.items() if k in found}
    keep = {k: v for k, v in cache.items() if k in found}
    return {"schema": 1, "generated": now_iso(), "windowDays": days, "lookups": lookups,
            "notice": "Suggestions from stored news and issuer disclosures, resolved through GLEIF and OpenFIGI. "
                      "HQ checks verified legal identities, independent listing status and publication rights before admission.",
            "items": out, "resolutions": keep, "lastShown": shown}


def news_items(days):
    cutoff = (datetime.now(timezone.utc).date() - timedelta(days=days + 31)).strftime("%Y-%m")
    items = []
    for p in sorted((ROOT / "data/news-store").glob("[0-9][0-9][0-9][0-9]-[0-9][0-9].json")):
        if p.stem >= cutoff:
            items += json.loads(p.read_text(encoding="utf-8")).get("items", [])
    return items


def review_queue(doc):
    from sync_onboarding_registry import fetch_registry
    # Never consume an approved status from the suggestions cache itself.
    packet = {"snapshot": fetch_registry(), "window": doc}
    proc = subprocess.run(["node", str(ROOT/"scripts/onboarding_verifier.mjs")],
                          input=json.dumps(packet), capture_output=True, encoding="utf-8", timeout=45)
    if proc.returncode:
        raise ValueError("Registry or evidence check failed. Keeping the previous queue.")
    result = json.loads(proc.stdout)
    if (result["mode"] != "review" or len(result["decisions"]) != len(doc["items"])
            or [r["key"] for r in result["decisions"]] != [x["key"] for x in doc["items"]]):
        raise ValueError("invalid verifier result")
    for item, decision in zip(doc["items"], result["decisions"]):
        # The resolution cache stores candidates only. Recheck evidence even on cache hits.
        item["resolution"] = dict(item["resolution"], status=decision["status"], reason=decision["reason"])
    doc["registryGeneration"] = result["generation"]
    print("Verified signed registry generation", result["generation"], "review only")
    return doc


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--days", type=int, default=90)
    ap.add_argument("--max-lookups", type=int, default=25)
    ap.add_argument("--offline", action="store_true", help="no network: reuse cached resolutions only")
    ap.add_argument("--commit", action="store_true")
    ap.add_argument("--verify", action="store_true", help="verify discovery queue without committing")
    a = ap.parse_args(argv)
    prior = json.loads(OUT.read_text(encoding="utf-8")) if OUT.exists() else None
    doc = build(news_items(a.days), tracked_index(), prior, Net(offline=a.offline), a.days, a.max_lookups,
                relationships=read("data/company-relationships.json", {}),
                expansion=read("data/research-expansion.json", {}), instruments=read("data/instrument-directory.json", {}))
    if a.commit or a.verify:
        if a.offline:
            ap.error("verified discovery requires the signed registry")
        doc = review_queue(doc)
    same = prior and {k: v for k, v in prior.items() if k != "generated"} == {k: v for k, v in doc.items() if k != "generated"}
    summary = {"items": len(doc["items"]), "lookups": doc["lookups"],
               "ready": sum(1 for x in doc["items"] if x["resolution"].get("status") in ("listed", "unlisted"))}
    print(json.dumps(summary))
    # Give HQ a fresh receipt once per completed discovery day, including quiet days.
    if (same and prior.get("generated", "")[:10] == doc["generated"][:10]) or (a.verify and not a.commit):
        return 0
    OUT.write_text(json.dumps(doc, ensure_ascii=False, indent=1) + "\n", encoding="utf-8", newline="\n")
    if a.commit:
        run = lambda *c: subprocess.run(["git", *c], cwd=ROOT, check=True)
        run("config", "user.name", "stockwatch")
        run("config", "user.email", "actions@github.com")
        run("add", "--", str(OUT.relative_to(ROOT)))
        run("commit", "-m", f"onboarding: {summary['items']} suggested companies ({summary['ready']} resolved)")
        for _ in range(5):
            if subprocess.run(["git", "pull", "--rebase", "-q"], cwd=ROOT).returncode == 0 and \
               subprocess.run(["git", "push", "-q"], cwd=ROOT).returncode == 0:
                break
        else:
            print("push failed", file=sys.stderr)
            return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
