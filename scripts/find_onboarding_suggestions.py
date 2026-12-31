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
import unicodedata
import urllib.error
import urllib.parse
import urllib.request
from datetime import datetime, timedelta, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
from relationship_discovery import reviewable, safe_url, supplemental_items  # noqa: E402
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
MAX_ITEMS = 50
MAX_LOOKUPS = 25
MIN_ROTATING = 15

SUFFIX = (r"(?:Pte\.? Ltd\.?|Pty\.? Ltd\.?|Co\.,? Ltd\.?|S\.?à r\.?l\.?|Bhd\.?|Berhad|ApS|A\.S\.|"
          r"S\.A\.B\. de C\.V\.|S\.A\. de C\.V\.|S\.r\.l\.|Sp\. z o\.o\.|K\.K\.|SASU|SARL|"
          r"ASA|AS|AB|AG|SE|SA|S\.A\.|plc|PLC|Inc\.?|Ltd\.?|Limited|GmbH|Oyj|Oy|NV|N\.V\.|SpA|S\.p\.A\.|"
          r"Corp\.?|Corporation|A/S|KGaA|BV|B\.V\.|SAS|AB \(publ\))")
NAME = re.compile(r"\b((?:(?:[A-ZÆØÅÄÖÜÉ][\w&\-\.'’]*|&)\s){0,4}[A-ZÆØÅÄÖÜÉ][\w&\-\.'’]*\s" + SUFFIX + r")(?=[\s,;:)'’–-]|$)")
EXCHANGE_TAG = re.compile(r"\((?:NYSE|NASDAQ|Nasdaq|TSX|TSXV|ASX|LSE|AIM|OTC|OTCQX|NYSEAMERICAN|CSE|JSE|HKEX|SGX|TWSE|TSE|BSE|NSE|KRX|B3|SIX|XETRA|Euronext)\s*:\s*[A-Z0-9.\-]+\)")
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
    issuer_names = {}

    def add(name):
        k = name_key(name, CARD_LEGAL)
        if k:
            keys.add(k)
            firsts.add(k.split()[0])
            short = re.sub(r"^COOPERATIEVE (.+) U A$", r"\1", k)
            short = re.sub(r" A S$", "", short)
            if short != k and len(short) >= 5:
                keys.add(short)
                firsts.add(short.split()[0])

    for x in (read("watchlist.json", {}) or {}).get("tickers", []):
        ticker = str(x.get("ticker") or "").upper()
        tickers.add(ticker)
        if ticker:
            issuer_names.setdefault(ticker, set()).update(
                name_key(n) for n in [x.get("name"), *(x.get("aliases") or [])] if n)
        for n in [x.get("name"), *(x.get("aliases") or [])]:
            if n:
                add(n)
        if x.get("isin"):
            isins.add(x["isin"])
    for f in ("data/listing-coverage-v1.json", "data/grid-listing-expansion-v1.json"):
        for r in (read(f, {}) or {}).get("records", []):
            if r.get("name"):
                add(r["name"])
                if r.get("id"):
                    issuer_names.setdefault(r["id"].upper(), set()).add(name_key(r["name"]))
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
    listing_ids = set(tickers)
    for row in read("data/company-directory-v1.json", {}).get("companies", []):
        listing_ids.update(x for x in [row.get("id"), *row.get("listingIds", [])] if x)
        for label in [row.get("name"), *row.get("aliases", [])]:
            if label:
                add(label)
        if row.get("isin"):
            isins.add(row["isin"])
    listing_ids.discard("")
    roots = {ticker_root(t) for t in tickers if len(ticker_root(t)) >= 3}
    return {"keys": keys, "firsts": firsts, "isins": isins, "tickers": tickers, "roots": roots,
            "listing_ids": listing_ids, "issuer_names": issuer_names}


def clean(raw):
    """Cut headline words before the company name; None when nothing name-like is left."""
    # Joined section labels are not part of an issuer name. Drop the
    # ambiguous extraction instead of inventing a corrected legal name.
    if re.match(r"^Contracts[A-Z]", raw.lstrip()):
        return None
    words = raw.replace("’", "'").split()
    # A financial headline can join two names into a spurious issuer.
    if any(w.upper() in {"UPGRADES", "DOWNGRADES", "REITERATES"} for w in words):
        return None
    cut = 0
    # Do not strip the "de" inside a Mexican corporate legal form.
    suffix_size = 3 if re.search(r" S\.A\.(?:B\.)? de C\.V\.$", raw) else 1
    for i, w in enumerate(words[:-suffix_size]):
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


# Only distinctive internal capitals in issuer-attributed company roles.
# No invented suffix, security lookup or automatic admission from a brand.
BRAND = r"([A-Z][a-z][A-Za-z]{2,29})"
SUBJECT = re.compile(BRAND + r" (?:awarded|wins|signs|secures)\b")
OPTION = re.compile(r"(.+?) exercises " + BRAND + r" call option\b")


def brand_lead(it, headline, own, idx, published, through):
    issuer, sep, clause = headline.partition(":")
    if not sep:
        issuer, sep, clause = headline.partition(" - ")
    ticker = str(it.get("ticker") or "").upper()
    if (not sep or not own or own != name_key(issuer)
            or own not in idx.get("issuer_names", {}).get(ticker, ())
            or it.get("identityTier") != "issuer_verified"
            or any(it.get(k) for k in ("private", "restricted", "reviewRequired", "candidate"))
            or it.get("status") in ("held", "restricted", "blocked")):
        return None
    if it.get("sourceFeed") == "newsweb" and it.get("supplemental"):
        if (it.get("type") != "disclosure" or it.get("match") != "source_issuer_name"
                or it.get("relevance") != "strong" or it.get("sourceIssuer")
                or not re.fullmatch(r"https://newsweb\.oslobors\.no/message/[0-9]+", str(it.get("url") or ""))):
            return None
    elif it.get("sourceFeed") == "newsweb" and (
            it.get("match") != "issuer_code" or it.get("sourceIssuer") != ticker_root(ticker)
            or not re.fullmatch(r"https://newsweb\.oslobors\.no/message/[0-9]+", str(it.get("url") or ""))):
        return None
    url = it.get("url")
    if not isinstance(url, str) or not re.fullmatch(r"https://[A-Za-z0-9.-]+\.[A-Za-z]{2,}/[^\s]+", url):
        return None
    try:
        stamp = datetime.fromisoformat(published)
    except ValueError:
        return None
    if stamp.date() > through or published[:10] != stamp.date().isoformat():
        return None
    clause = clause.strip()
    subject = SUBJECT.match(clause.removeprefix("Subsidiary "))
    option = OPTION.match(clause)
    if subject and re.search(r"\b(?:contract|orders?|agreements?|systems?|projects?|partnership)\b",
                             clause[subject.end():], re.I):
        name = subject[1]
    elif option and name_key(option[1]) == own:
        name = option[2]
    else:
        return None
    key = name_key(name)
    if not re.search("[A-Z]", name[2:]) or not key or key in STOP or key in idx["roots"]:
        return None
    return name, key


def mentions(items, idx, since, through=None):
    """Untracked company names in stored headlines, with their evidence."""
    through = through or datetime.now(timezone.utc).date()
    found, brands = {}, {}
    for it in items:
        if not reviewable(it):
            continue
        published = str(it.get("published") or "")
        try:
            day = datetime.fromisoformat(published).date()
        except ValueError:
            continue
        if day > through or day.isoformat() != published[:10] or published[:10] < since:
            continue
        headline = str(it.get("english") or it.get("headline") or "").strip()
        if not headline or headline.isupper():
            continue  # all-caps headlines have no usable name boundaries
        own = name_key(it.get("name") or "", CARD_LEGAL)
        bare = EXCHANGE_TAG.sub(" ", headline)
        # Weight: 1 when the tracked company is named in the headline too (a real co-mention),
        # 0.3 when the article only reached us through the tracked company's feed or a name collision.
        weight = 1.0 if own and own.split()[0] in name_key(bare, CARD_LEGAL).split() else 0.3
        candidates = [(raw, clean(raw)) for raw in NAME.findall(headline)]
        brand = brand_lead(it, headline, own, idx, published, through)
        if brand:
            candidates.append((None, brand))
        for raw, got in candidates:
            if not got:
                continue
            name, key = got
            if is_tracked(key, idx) or (own and (key == own or key.split()[0] == own.split()[0])):
                continue
            bucket = brands if raw is None else found
            f = bucket.setdefault(key, {"key": key, "name": name, "score": 0.0, "articles": set(), "coMentioned": set(), "evidence": [],
                                       "tagged": False})
            if raw is None:
                f["brandOnly"] = True
            elif EXCHANGE_TAG.match(headline[headline.find(raw) + len(raw):][:30].lstrip()):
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
    # Never raise the score or change the evidence of a legal-name match.
    return {**brands, **found}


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


def complete_rows(page, limit):
    rows = page["data"]
    total = page.get("meta", {}).get("pagination", {}).get("total")
    if (not isinstance(rows, list) or len(rows) > limit or page.get("links", {}).get("next")
            or (total is not None and total != len(rows)) or (total is None and len(rows) == limit)):
        raise ValueError("Incomplete authority result")
    return rows


def japan_translation(hit, name):
    """Use only the LEI's legal alternative, retaining both names for EDINET."""
    entity = hit["attributes"]["entity"]
    if ((entity.get("legalAddress") or {}).get("country") != "JP"
            or (entity.get("registeredAt") or {}).get("id") != "RA000412"
            or not re.fullmatch(r"[0-9]{4}-[0-9]{2}-[0-9]{6}", entity.get("registeredAs") or "")):
        return None

    def exact(value):
        return "".join(c for c in unicodedata.normalize("NFKC", value).upper() if c.isalnum())

    alternatives = [x["name"] for x in entity.get("otherNames", [])
                    if x.get("type") == "ALTERNATIVE_LANGUAGE_LEGAL_NAME"
                    and x.get("name") and exact(x["name"]) == exact(name)]
    if not exact(name) or len(alternatives) != 1:
        return None
    # https://www.houjin-bangou.nta.go.jp/documents/houjinbangounokousei.pdf
    base = entity["registeredAs"].replace("-", "")
    digit = 9 - sum(int(n) * (1 + i % 2) for i, n in enumerate(reversed(base))) % 9
    return dict(legalName=unicodedata.normalize("NFKC", alternatives[0]).strip(),
                nativeLegalName=entity["legalName"]["name"], registrationNumber=str(digit)+base,
                registeredAs=entity["registeredAs"], registrationAuthority="RA000412")


def gleif_record(net, name, key, evidence=()):
    """Bounded legal-name search. A search hint never supplies identity or listing proof."""
    params = {"filter[entity.legalName]": name, "filter[entity.status]": "ACTIVE", "page[size]": "50"}
    # SEC CIK 0001056288, FY2026 Q3. The unrestricted name query is truncated.
    fhi = (key == "FEDERATED HERMES" and name.upper() == "FEDERATED HERMES INC" and
           any(re.search(r"Federated Hermes Inc\s*\(NYSE:FHI\)", x.get("headline", ""), re.I) for x in evidence))
    if fhi:
        params.update({"filter[entity.legalName]": "Federated Hermes", "filter[entity.jurisdiction]": "US-PA"})
    elif len(name.split()) > 1 and '"' not in name:
        params["filter[entity.legalName]"] = '"' + name + '"'
    page = net.call(f"{GLEIF}/lei-records?{urllib.parse.urlencode(params)}")
    try:
        hits = complete_rows(page, 50)
    except ValueError:
        return None
    if fhi:
        hits = [h for h in hits if h["attributes"]["entity"].get("jurisdiction") == "US-PA"
                and h["attributes"]["entity"]["legalAddress"]["country"] == "US"
                and h["attributes"]["entity"]["legalName"]["name"].upper() == "FEDERATED HERMES, INC."]
    elif not hits and params["filter[entity.legalName]"] != name:
        # Use the same second query budget for bilingual corporate names.
        if re.search(r"(?:Corporation|Co\.?[,]? Ltd\.?)$", name, re.I):
            params["filter[fulltext]"] = params.pop("filter[entity.legalName]")
        else:
            params["filter[entity.legalName]"] = name
        try:
            hits = complete_rows(net.call(f"{GLEIF}/lei-records?{urllib.parse.urlencode(params)}"), 50)
        except ValueError:
            return None
    # Fuzzy autocomplete is a ranked sample. It cannot establish uniqueness.
    exact = [h for h in hits if (name_key(h["attributes"]["entity"]["legalName"]["name"], CARD_LEGAL) == key
                 or japan_translation(h, name))
             and h["attributes"]["entity"].get("status") == "ACTIVE"]
    return exact[0] if len(exact) == 1 else None


class UnresolvedSecurity(ValueError):
    """The mapping service responded but did not identify every security."""


def equity_isins(net, isins):
    """ISINs OpenFIGI knows as shares, each with how many listings it has."""
    out = {}
    if len(isins) > 30:
        raise ValueError("Too many identifiers to check in full")
    for i in range(0, len(isins), 10):
        chunk = isins[i:i + 10]
        jobs = [{"idType": "ID_ISIN", "idValue": x, "marketSecDes": "Equity"} for x in chunk]
        answer = net.call(OPENFIGI, jobs) or []
        if not isinstance(answer, list) or len(answer) != len(chunk):
            raise ValueError("Incomplete security response")
        for x, a in zip(chunk, answer):
            if a == {"warning": "No identifier found."}:
                raise UnresolvedSecurity("Unknown instrument")
            if a.get("error") or a.get("warning") or not a.get("data") or not isinstance(a["data"], list):
                raise ValueError("Unresolved security")
            rows = [d for d in (a.get("data") or []) if d.get("securityType2") in ("Common Stock", "Depositary Receipt", "Preference")
                    or d.get("securityType") in ("Common Stock", "Ordinary Shares")]
            if rows:
                out[x] = len(rows)
    return out


def resolve(net, item, idx):
    checked = now_iso()
    try:
        rec = gleif_record(net, item["name"], item["key"], item.get("evidence", []))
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
    alternate = japan_translation(rec, item["name"])
    if alternate:
        res.update(alternate)
    try:
        page = net.call(f"{GLEIF}/lei-records/{lei}/isins?page%5Bsize%5D=100")
        isins = [d["attributes"]["isin"] for d in complete_rows(page, 100)]
        shares = equity_isins(net, isins) if isins else {}
    except UnresolvedSecurity:
        return {**res, "status": "needs_human", "ambiguousSecurities": True,
                "reason": "Incomplete instrument mapping"}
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
        complete = res.get("registrationStatus") == "ISSUED" and not res.get("ambiguousSecurities")
        days = RECHECK_DAYS if complete else min(RECHECK_DAYS, 3)
        age = datetime.now(timezone.utc) - datetime.fromisoformat(res["checkedAt"])
        return not timedelta(0) <= age <= timedelta(days=days)
    except (KeyError, TypeError, ValueError):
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
            if (not key or key in idx['keys'] or lead.get('listingId') in idx.get('listing_ids', ())
                    or name_key(other['name']) not in idx['keys']):
                continue
            leads.append(dict(key=key,name=lead['name'],tagged=bool(lead.get('listingId')),
                              url=url,published=date,headline=r['subject'][:240]))
    return leads


def rotate_after(rows, cursor):
    """Continue by stable name key even if a former lead vanished or scores changed."""
    ordered = sorted(rows, key=lambda x: x["key"])
    start = next((i for i, x in enumerate(ordered) if x["key"] > cursor), 0)
    return ordered[start:] + ordered[:start]


def review_batch(rows, previous, checked, official_leis, today):
    # This is a transport page, not a lifetime ceiling. Rebuild the eligible
    # population from current dated evidence, never resurrect an expired row.
    cycle = (previous or {}).get("cycle") or {}
    same_day = cycle.get("date") == today.isoformat()
    after = cycle.get("after", "")
    if len(rows) <= MAX_ITEMS:
        return rows, ""
    old = {x["key"] for x in (previous or {}).get("items", [])}
    if not cycle:
        page = rows[:MAX_ITEMS]
        return page, ""
    # Carry newly checked identities and regulator responses to the verifier.
    # Always reserve space for a walk through the entire eligible population.
    official = [x["key"] for x in rows if x["resolution"].get("lei") in official_leis]
    fresh = [x["key"] for x in rows if x["key"] in checked and x["resolution"].get("lei")]
    priority = list(dict.fromkeys(official + fresh))
    selected = set(priority[:MAX_ITEMS - MIN_ROTATING])
    if same_day:
        for x in rows:
            if len(selected) == MAX_ITEMS:
                break
            if x["key"] in old:
                selected.add(x["key"])
    for x in rotate_after(rows, after):
        if len(selected) == MAX_ITEMS:
            break
        if not same_day:
            after = x["key"]
        selected.add(x["key"])
    return [x for x in rows if x["key"] in selected], after


# Candidate boundaries are roles, never a guess at a registered legal name.
_PARTY = r"([A-Z][a-zA-Z0-9-]{3,39}|[A-Z]{2,8} [A-Z][a-z]{3,24})"
_ROLE = re.compile(
    r"(?i:\b(?:contract|order|supply|partnership|agreement|financing|facility|loan)\b)"
    r"[^;:.!?]{0,80}?\b(?i:with|from|by|to)\s+" + _PARTY + r"(?=$|[,.:;]|\s+(?:for|in|to|on|and|under|worth)\b)")
_PAIR = re.compile(r"^" + _PARTY + r"(?:, | and )(.{2,55}?) (?:Strike|Enter|Sign|Announce|Extend|Form)\b", re.I)
_EVENT = re.compile(r"\b(?:contracts?|orders?|supply|partnership|agreement|financing|facility|loan|deployments?)\b", re.I)
_GENERIC = {"INVESTING", "MALLORCA", "SLOVAKIA", "UNKNOWN", "UNDISCLOSED", "UNNAMED", "CUSTOMER", "CLIENT", "PARTNER", "EUROPE", "BANK",
            "CONTRACT", "GROUP", "COMPANY", "GOVERNMENT", "CHINA", "JAPAN", "NORWAY", "SWEDEN", "FRANCE", "DENMARK", "ITALY", "ALBANIA", "GERMANY", "SWITZERLAND"}


def named_parties(found, rows, idx, since, today):
    """Review-only names from a known issuer's dated metadata. No extra lookups."""
    blocked = {r["url"].partition("#")[0] for r in rows if isinstance(r, dict)
               and isinstance(r.get("url"), str) and not reviewable(r)}
    for row in rows:
        if not reviewable(row) or row.get("identityTier") not in ("named_reference", "issuer_verified"):
            continue
        url = row.get("url")
        title = row.get("english") or row.get("headline")
        if not isinstance(title, str) or len(title) > 500 or not isinstance(url, str) or not safe_url(url):
            continue
        if url.partition("#")[0] in blocked or re.search(r"[\\\s]", url):
            continue
        title = title.strip()
        if not _EVENT.search(title) or re.search(r"\b(?:rumou?rs?|unconfirmed|denies|reportedly|undisclosed|unnamed)\b", title, re.I):
            continue
        try:
            stamp = datetime.fromisoformat(row["published"].replace("Z", "+00:00"))
            if not stamp.tzinfo:
                continue
            stamp = stamp.astimezone(timezone.utc)
        except (ValueError, KeyError, TypeError, AttributeError):
            continue
        if not since <= stamp.date().isoformat() <= today.isoformat() or stamp > datetime.now(timezone.utc):
            continue
        own = name_key(row.get("name"))
        ticker = str(row.get("ticker") or "").upper()
        if not own or own not in idx["keys"] or (" " + own + " ") not in (" " + name_key(title) + " "):
            continue
        if ticker and own not in idx.get("issuer_names", {}).get(ticker, ()):
            continue
        if not ticker and not row.get("supplemental"):
            continue
        # "order from France" / "supply to London" frequently identify places.
        # Require a multiword or distinctive mixed-case name in those slots.
        hits = [m[1] for m in _ROLE.finditer(title)
                if not re.search(r"\b(from|to)\s+$", title[:m.start(1)], re.I)
                or " " in m[1] or any(c.isupper() for c in m[1][1:])]
        pair = _PAIR.search(title)
        if pair and name_key(pair[2]) == own:
            hits.append(pair[1])
        # Mixed deployment headlines can identify a company for review, not a buyer.
        if row.get("supplemental") and re.search(r"\bdeployments?\b", title, re.I):
            hits.extend(re.findall(r"\b(?:see|for) " + _PARTY + r"(?= added\b| in\b|$)", title))
        for name in hits:
            key = name_key(name)
            if (not re.fullmatch(_PARTY, name) or not key or key in _GENERIC | STOP | BAD_KEYS
                    or key in idx["roots"] or is_tracked(key, idx) or name.isupper()):
                continue
            lead = found.setdefault(key, dict(key=key, name=name, score=0.0, articles=set(), coMentioned=set(),
                                              evidence=[], tagged=False, brandOnly=True, supplemental=True))
            if not lead.get("supplemental") or url in lead["articles"]:
                continue
            lead["articles"].add(url)
            lead["score"] += 1
            if ticker:
                lead["coMentioned"].add(ticker)
            if len(lead["evidence"]) < 3:
                lead["evidence"].append(dict(headline=title[:240], url=url, published=stamp.date().isoformat(),
                                             ticker=ticker or None))


def include_review_leads(found, rows, idx, since, today):
    """Supplemental mentions never spend lookup slots or replace primary evidence."""
    # Require an actual transaction cue. Routine renames, market-making
    # notices and legal suffixes in boilerplate are poor discovery signals.
    cue = re.compile(r"\b(?:acquir(?:e|es|ed)|acquisition|mandatory bid|invests?|"
                     r"awarded|wins|signs|secures|call option|contract|agreement|"
                     r"partnership|supply|supplies|supplier|financing|customer)\b", re.I)
    extra = [r for r in rows if isinstance(r, dict) and r.get("supplemental")
             and r.get("identityTier") == "issuer_verified" and cue.search(r.get("headline") or "")]
    for key, lead in mentions(extra, idx, since, today).items():
        if key not in found and key not in {"FINANCING", "ACQUISITION", "INVESTMENT", "SUPPLY"}:
            lead["brandOnly"] = True
            lead["supplemental"] = True
            found[key] = lead


def build(items, idx, prior, net, days, max_lookups, today=None, relationships=None, official_leis=()):
    today = today or datetime.now(timezone.utc).date()
    since = (today - timedelta(days=days)).isoformat()
    cache = dict((prior or {}).get("resolutions") or {})
    cache = {k: unknown_listing(v) if v.get("status") == "unlisted" else v for k, v in cache.items()}
    first_seen = {x["key"]: x.get("firstSeen") for x in (prior or {}).get("items", [])}
    items = list(items)
    found = mentions((r for r in items if isinstance(r, dict) and not r.get("supplemental")), idx, since, today)
    for lead in counterparties(relationships or {}, idx, since):
        if found.get(lead['key'], {}).get("brandOnly"):
            del found[lead['key']]
        f = found.setdefault(lead['key'], dict(key=lead['key'],name=lead['name'],score=0.0,articles=set(),
                                               coMentioned=set(),evidence=[],tagged=False))
        f['tagged'] |= lead['tagged']
        if lead['url'] not in f['articles']:
            f['articles'].add(lead['url'])
            f['score'] += 1
            if len(f['evidence']) < 3:
                f['evidence'].append({k:lead[k] for k in ('headline','url','published')})
    include_review_leads(found, items, idx, since, today)
    named_parties(found, items, idx, since, today)
    ranked = sorted(found.values(), key=lambda f: (-f["score"], -len(f["articles"]), f["key"]))
    # Interleave new names with oldest retries. A failing top-ranked
    # lookup must not consume tomorrow's budget before untouched leads.
    pending, retries = [], []
    for f in ranked:
        if f.get("brandOnly"):
            if not f.get("supplemental"):
                cache.pop(f["key"], None)
            continue
        prior_result = cache.get(f["key"])
        if f["score"] >= 0.3 and stale(prior_result):
            (retries if prior_result else pending).append(f)
    retries.sort(key=lambda f: str(cache[f["key"]].get("checkedAt") or ""))
    lookup_after = ((prior or {}).get("cycle") or {}).get("lookupAfter", "")
    if lookup_after or len(pending) > MAX_ITEMS:
        pending = rotate_after(pending, lookup_after)
    due = []
    for pos in range(max(len(pending), len(retries))):
        for group in (pending, retries):
            if pos < len(group):
                due.append(group[pos])
    checked = set()
    lookups = 0
    for f in due[:max(0, min(MAX_LOOKUPS, max_lookups))]:
        if f["key"] not in cache:
            lookup_after = f["key"]
        checked.add(f["key"])
        cache[f["key"]] = resolve(net, f, idx)
        lookups += 1
    out = []
    for f in ranked:
        res = cache.get(f["key"]) or {"status": "pending"}
        if f.get("brandOnly"):
            reason = "Stored mention only. Check identity and role." if f.get("supplemental") else "Issuer headline only. Verify legal name and identity."
            res = {"status": "needs_human", "reason": reason}
        if res.get("status") == "tracked":
            continue
        ready = res.get("status") == "listed" or bool(res.get("lei") and res.get("registrationNumber"))
        # A dated exchange tag can justify human review even for a single
        # low-weight mention. It never supplies issuer or listing evidence.
        tagged = f["tagged"] and any(e.get("url") for e in f["evidence"])
        if not (f["score"] >= 1 or ((ready or tagged) and f["score"] >= 0.3)):
            continue
        out.append({"key": f["key"], "name": f["name"], "score": round(f["score"], 2), "articles": len(f["articles"]),
                    "tickerMentioned": bool(f["tagged"] or res.get("ambiguousSecurities")), "coMentioned": sorted(f["coMentioned"])[:5], "evidence": f["evidence"],
                    "firstSeen": first_seen.get(f["key"]) or today.isoformat(), "resolution": res})
    population = len(out)
    out, after = review_batch(out, prior, checked, official_leis, today)
    # Keep the active page and recent lookups first. Evict cold entries by
    # serialized size, not rank. Their source mentions remain eligible.
    active = {x["key"] for x in out}
    keep = {}
    remaining = 215000
    for k in sorted((k for k in cache if k in found), key=lambda k: (
            k in active, k in checked, str(cache[k].get("checkedAt") or ""), k), reverse=True):
        cost = len(json.dumps({k: cache[k]}, ensure_ascii=False, indent=1).encode("utf-8")) + 32
        if cost <= remaining or k in active:
            keep[k] = cache[k]
            remaining -= cost
    cycle = dict(date=today.isoformat(), eligible=population, deferred=population-len(out),
                 after=after, lookupAfter=lookup_after)
    return {"schema": 1, "generated": now_iso(), "windowDays": days, "lookups": lookups,
            "notice": "Suggestions from stored news and issuer disclosures, resolved through GLEIF and OpenFIGI. "
                      "HQ checks verified legal identities, independent listing status and publication rights before admission.",
            "items": out, "resolutions": keep, "cycle": cycle}


def news_items(days):
    cutoff = (datetime.now(timezone.utc).date() - timedelta(days=days + 31)).strftime("%Y-%m")
    items = []
    for p in sorted((ROOT / "data/news-store").glob("[0-9][0-9][0-9][0-9]-[0-9][0-9].json")):
        if p.stem >= cutoff:
            items += json.loads(p.read_text(encoding="utf-8")).get("items", [])
    return items + list(supplemental_items(ROOT, items, datetime.now(timezone.utc), days))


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
        item.pop("verification", None)
        if decision["status"] in ("listed", "unlisted"):
            item["verification"] = decision["verification"]
    doc["registryPayloadHash"] = result["payloadHash"]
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
                official_leis={r["lei"] for src in read("data/official-directory-evidence-v1.json", {}).get("sources", [])
                               for r in src.get("records", []) if r.get("lei")})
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
    payload = json.dumps(doc, ensure_ascii=False, indent=1) + "\n"
    if len(payload.encode("utf-8")) > 650000:
        raise ValueError("Discovery packet exceeds HQ transport budget. Previous queue retained.")
    OUT.write_text(payload, encoding="utf-8", newline="\n")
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
