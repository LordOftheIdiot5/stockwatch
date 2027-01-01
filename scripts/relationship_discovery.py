"""Discover relationship review leads from existing archived news metadata.

Never converts a headline, company co-mention or event keyword into a fact.
No external downloads, no new full-text collection, no inferred currency or value.
"""
from __future__ import annotations
import hashlib,json,re,unicodedata
from datetime import date,datetime,timezone
from pathlib import Path
from urllib.parse import urlsplit

ROOT=Path(__file__).resolve().parents[1]
REL=Path("data/company-relationships.json")
OUT=Path("data/relationship-review.json")
KINDS={"supplies","supply_contract","service_contract","equity_investment","financing","debt_repayment","arrangement","acquisition","partnership","asset_transfer"}
EVENT_WORDS=re.compile(r"\b(contract|order|supply|supplier|partner(?:ship)?|financ(?:ing|es)|loan|invest(?:s|ed|ment)?|acqui(?:res|sition)|customer|deal|agreement|leverandør|kontrakt|avtale)\b",re.I)
def textnorm(s):
    return unicodedata.normalize("NFKC",str(s or "")).casefold()

def safe_url(s):
    try:
        p=urlsplit(s)
        return p.scheme=="https" and bool(p.hostname) and not p.username and not p.password
    except (TypeError,ValueError):return False

def day(s):
    try:return date.fromisoformat(s).isoformat()==s
    except (ValueError,TypeError):return False

def validate(graph):
    if graph.get("schemaVersion")!=1 or not day(graph.get("compiledOn")):raise ValueError("Invalid graph")
    entities={}
    for e in graph["entities"]:
        if not re.fullmatch(r"[a-z0-9-]+",e["id"]) or e["id"] in entities or not e["name"] or not e["aliases"]:
            raise ValueError("Invalid entity")
        entities[e["id"]]=e
    ids=set()
    for e in graph["relationships"]:
        if e["id"] in ids or e["from"]==e["to"] or e["from"] not in entities or e["to"] not in entities or e["type"] not in KINDS:
            raise ValueError("Invalid relationship")
        if e["evidenceStatus"]!="issuer_disclosed" or e.get("actualCashFlow") is not False or not safe_url(e["sourceUrl"]) or not e["sourceLocator"]:
            raise ValueError("Unreviewed relationship")
        if not all(day(e.get(k)) for k in ("disclosedOn","reviewedOn")) or not e["disclosedOn"]<=e["reviewedOn"]<=graph["compiledOn"]:
            raise ValueError("Invalid evidence chronology")
        if e.get("eventOn") and (not day(e["eventOn"]) or e["eventOn"]>e["disclosedOn"]):raise ValueError("Invalid event date")
        a=e["amount"]
        if a is not None and (type(a.get("value")) is not int or a["value"]<=0 or not re.fullmatch(r"[A-Z]{3}",a["currency"]) or a["comparison"] not in {"exact_reported","greater_than","approximate","up_to","range"} or not a.get("basis")):
            raise ValueError("Invalid amount")
        if a is not None and a["comparison"]=="range" and (type(a.get("upperValue")) is not int or a["upperValue"]<=a["value"]):raise ValueError("Invalid contract range")
        ids.add(e["id"])
    return entities

def reviewed_references(graph, companies, today):
    """Yield only dated relationship sources for unambiguous active endpoints."""
    from collections import defaultdict
    entities = validate(graph)
    if graph["compiledOn"] > today.isoformat():
        return
    index = defaultdict(set)
    by_id = {}
    for c in companies:
        if c["id"] in by_id:
            raise ValueError("Duplicate company")
        by_id[c["id"]] = c
        for key in [c["id"], *c.get("members", []), *c["listingIds"]]:
            if isinstance(key, str) and key:
                index[key].add(c["id"])
                if key.startswith("listing:"):
                    index[key[8:]].add(c["id"])
                elif re.match(r"^(ref|grid):[A-Z0-9]{4}:", key):
                    index[key.split(":", 1)[1]].add(c["id"])

    def resolve(node):
        keys = [node.get(k) for k in ("listingId", "profileId", "memberId") if node.get(k)]
        keys += [key.split(":", 1)[1] for key in keys if isinstance(key, str)
                 and re.match(r"^(ref|grid|listing):[A-Z0-9]{4}:", key)]
        if not keys or any(not isinstance(k, str) or len(index[k]) != 1 for k in keys):
            return None
        hits = {next(iter(index[k])) for k in keys}
        if len(hits) != 1:
            return None
        key = hits.pop()
        c = by_id[key]
        if node.get("isin") and node["isin"] != c.get("isin"):
            return None
        if node.get("memberId") and node["memberId"] not in c.get("members", []):
            return None
        return key

    resolved = {eid: resolve(node) for eid, node in entities.items()}
    for edge in graph["relationships"]:
        left, right = resolved[edge["from"]], resolved[edge["to"]]
        if left == right or edge.get("reviewRequired") or edge.get("candidate"):
            continue
        if not isinstance(edge["sourceLocator"], str) or not edge["sourceLocator"].strip():
            continue
        for key in (left, right):
            if key:
                yield key, edge["sourceUrl"], edge["disclosedOn"]


def reviewable(row):
    """An offline replay cannot lift a source hold or change a claim's tier."""
    return (isinstance(row, dict) and not any(row.get(k) for k in (
        "restricted", "private", "revoked", "blocked", "ambiguous", "duplicateOf",
        "withheld", "reviewRequired", "held", "reviewOnly", "candidate"))
        and row.get("status") not in ("restricted", "blocked", "held", "revoked", "withheld")
        and "rights" not in row
        and all(row.get(k, True) is True for k in ("eligible", "permitted", "allowed")))


def supplemental_items(root, primary, now, days=90):
    """Reuse already published metadata only. Never write to the issuer archive."""
    from datetime import timedelta
    from news_quality import has_phrase, norm
    from unlisted_news_n41 import news_identity, search_alias

    def read(filename):
        path = root / "data" / filename
        if not path.exists():
            return {}
        doc = json.loads(path.read_text(encoding="utf8"))
        return doc if reviewable(doc) else {}

    def recent(row, field, window):
        if not reviewable(row) or not isinstance(row.get("id"), str) or not row["id"]:
            return False
        try:
            stamp = datetime.fromisoformat(row[field].replace("Z", "+00:00"))
            return stamp.tzinfo and now - timedelta(days=window) <= stamp <= now
        except (KeyError, TypeError, ValueError, AttributeError, OverflowError):
            return False

    def source(url):
        return url.partition("#")[0] if isinstance(url, str) else ""

    # A held copy or two conflicting attributions veto the entire
    # supplemental source, independent of month or traversal order.
    blocked = {source(s.get("url")) for s in primary if isinstance(s, dict)}
    pending, identities = {}, {}

    def possible(row, field, window):
        if not isinstance(row, dict):
            return False
        key = source(row.get("url"))
        if not key or key in blocked:
            return False
        claim = (row.get("ticker"), row.get("name"), row.get("company"),
                 row.get("headline") or row.get("title"), row.get(field), row.get("identityTier"))
        if not recent(row, field, window) or identities.setdefault(key, claim) != claim:
            blocked.add(key)
            return False
        return True

    names = {}
    for filename in ("listing-coverage-v1.json", "grid-listing-expansion-v1.json"):
        for listing in read(filename).get("records", []):
            if reviewable(listing) and listing.get("name") and listing.get("id"):
                names.setdefault(listing["id"], set()).add(norm(listing["name"]))
    first = (now - timedelta(days=days)).strftime("%Y-%m")
    for part in read("news-universe/index.json").get("months", []):
        if not reviewable(part):
            continue
        month = part.get("month", "")
        if not re.fullmatch(r"[0-9]{4}-[0-9]{2}", month) or not first <= month <= now.strftime("%Y-%m"):
            continue
        for row in read(f"news-universe/{month}.json").get("items", []):
            if not possible(row, "published", days) or row.get("routine"):
                continue
            url, title = row.get("url"), row.get("headline")
            ticker, name = row.get("ticker"), row.get("name")
            if (not isinstance(title, str) or not title.strip() or not isinstance(url, str)
                    or not safe_url(url) or re.search(r"[\s\\]", url)
                    or not isinstance(ticker, str) or not isinstance(name, str)
                    or names.get(ticker) != {norm(name)}):
                continue
            feed = row.get("sourceFeed")
            official = (row.get("identityTier") == "issuer_verified" and row.get("relevance") == "strong"
                        and row.get("type") == "disclosure" and row.get("match") == "source_issuer_name" and not row.get("sourceIssuer")
                        and ((feed == "newsweb" and re.fullmatch(r"https://newsweb\.oslobors\.no/message/[0-9]+", url))
                             or (feed == "mfn" and url.startswith("https://mfn.se/a/"))))
            named = (feed == "google_news_rss" and url.startswith("https://news.google.com/rss/articles/")
                     and row.get("match") == "headline_search" and row.get("identityTier") == "named_reference"
                     and row.get("relevance") == "mentioned" and discovery_event(title))
            if official or named:
                pending.setdefault(source(url), dict(row, english=None, supplemental=True))

    latest = read("unlisted-news-latest-n41.json")
    companies = {c["id"]: c for c in read("unlisted-news-reviewed-n41.json").get("companies", [])
                 if reviewable(c) and c.get("aliases")}
    for row in latest.get("items", []):
        if not possible(row, "date", min(days, 30)) or row.get("tier") != "named reference":
            continue
        url, title = row.get("url"), row.get("title")
        company = companies.get(row.get("company"))
        coverage = latest.get("coverage", {}).get(row.get("company"), {})
        if (not company or not reviewable(coverage) or coverage.get("identity") != news_identity(company)
                or not isinstance(title, str) or not has_phrase(title, search_alias(company))
                or not isinstance(url, str) or not re.fullmatch(r"https://news\.google\.com/rss/articles/[^\s\\]+", url)
                or not discovery_event(title)):
            continue
        pending.setdefault(source(url), dict(
            id=row["id"], headline=title, published=row["date"], url=url,
            name=company.get("name") or search_alias(company), identityTier="named_reference", supplemental=True))
    for key, row in pending.items():
        if key not in blocked:
            yield row


def discovery_event(headline):
    return EVENT_WORDS.search(headline) or re.search(
        r"\b(?:acquire|acquired|takeover|call option|awarded|cooperation|underwriting|facility|supplies|supplied|deployments?)\b",
        headline, re.I)


def discover(graph,items):
    entities=validate(graph)
    aliases={}
    for e in entities.values():
        for a in e["aliases"]:
            key=textnorm(a)
            aliases.setdefault(key,set()).add(e["id"])
    patterns=[(re.compile(r"(?<!\w)"+re.escape(a)+r"(?!\w)"),next(iter(ids))) for a,ids in aliases.items() if len(a)>=4 and len(ids)==1]
    candidates={}
    cutoff = datetime.now(timezone.utc)
    for s in items:
        if not reviewable(s) or not safe_url(s.get("url")) or not s.get("id") or not isinstance(s.get("published"),str):
            continue
        try:
            stamp=datetime.fromisoformat(s["published"].replace("Z","+00:00"))
            if stamp.tzinfo is None or stamp > cutoff:continue
        except ValueError:continue
        h=textnorm(s.get("english") or s.get("headline"))
        if not discovery_event(h):continue
        matched=sorted({eid for p,eid in patterns if p.search(h)})
        # Also queue issuer-linked event disclosures for counterparty discovery.
        # An unknown counterparty is not silently added to the graph.
        official=s.get("type")=="disclosure" and s.get("match")=="issuer_code" and s.get("relevance")=="strong" and isinstance(s.get("ticker"),str) and bool(s["ticker"])
        associated=s.get("match")=="name_mentioned" and s.get("relevance") in ("strong","mentioned") and isinstance(s.get("ticker"),str) and bool(s["ticker"])
        if len(matched)<2 and not official and not associated:continue
        mode="co_mention" if len(matched)>=2 else "issuer_event" if official else "headline_event"
        ticker=s["ticker"] if official or associated else None
        key=hashlib.sha256((s["url"]+"|"+mode+"|"+"|".join(matched)+"|"+str(ticker)).encode()).hexdigest()
        row={"id":key,"newsId":s["id"],"entityIds":matched,"issuerTicker":ticker,"candidateType":mode,"published":s["published"],"sourceUrl":s["url"],"status":"review_required","relationshipVerified":False,"amount":None}
        if key not in candidates or row["newsId"]<candidates[key]["newsId"]:candidates[key]=row
    return sorted(candidates.values(),key=lambda x:(x["published"],x["id"]))

def private_pair_review(graph, review, as_of):
    """Group unreviewed leads privately. Pairs have no direction or inferred terms.

    Caller supplies a retained, permitted review snapshot, never raw news.
    This helper is deliberately separate from run() and public output.
    """
    from collections import defaultdict

    def timestamp(value):
        if not isinstance(value, str):
            return None
        try:
            stamp = datetime.fromisoformat(value.replace("Z", "+00:00"))
            return stamp.astimezone(timezone.utc) if stamp.tzinfo else None
        except (ValueError, OverflowError):
            return None

    def held(row):
        holds = ("restricted", "private", "revoked", "blocked", "ambiguous",
                 "duplicateOf", "withheld", "reviewRequired", "held", "reviewOnly", "candidate")
        return (any(row.get(k) for k in holds) or "rights" in row or
                any(k in row and row[k] is not True for k in ("eligible", "permitted", "allowed")))

    def source_key(url):
        # Fragments and hostname case cannot create separate supporting documents.
        parts = urlsplit(url)
        return parts._replace(netloc=parts.netloc.lower().removesuffix(":443"), fragment="").geturl()

    if not isinstance(review, dict) or not isinstance(graph, dict):
        raise ValueError("Invalid review inputs")
    cutoff = timestamp(as_of)
    generated = timestamp(review.get("generated"))
    if (not cutoff or not generated or generated > cutoff or review.get("schemaVersion") != 1
            or not isinstance(review.get("candidates"), list) or held(review) or held(graph)):
        raise ValueError("Invalid review snapshot")
    entities = validate(graph)
    if graph["compiledOn"] > generated.date().isoformat():
        raise ValueError("Graph postdates review")
    known = set()
    excluded = set()
    used = set()
    for edge in graph["relationships"]:
        key = tuple(sorted((edge["from"], edge["to"])))
        (excluded if held(edge) else known).add(key)
        used.add(source_key(edge["sourceUrl"]))

    fields = {"id", "newsId", "entityIds", "issuerTicker", "candidateType", "published",
              "sourceUrl", "status", "relationshipVerified", "amount"}
    pairs = defaultdict(dict)
    by_source = defaultdict(set)
    by_item = defaultdict(set)
    blocked_sources, blocked_items = set(), set()
    for row in review["candidates"]:
        if not isinstance(row, dict):
            continue
        if held(row) or set(row) - fields or row.get("status") != "review_required":
            url, item = row.get("sourceUrl"), row.get("newsId")
            if isinstance(url, str) and safe_url(url):
                blocked_sources.add(source_key(url))
            if isinstance(item, str) and item.strip():
                blocked_items.add(item)
    for row in review["candidates"]:
        if (not isinstance(row, dict) or set(row) != fields or row["status"] != "review_required"
                or row["candidateType"] != "co_mention" or row["relationshipVerified"] is not False
                or row["amount"] is not None):
            continue
        ids, url, item = row["entityIds"], row["sourceUrl"], row["newsId"]
        if (not isinstance(ids, list) or len(ids) != 2 or ids[0] == ids[1]
                or any(not isinstance(k, str) or k not in entities or held(entities[k]) for k in ids)
                or not isinstance(item, str) or not item.strip() or not isinstance(url, str)
                or not safe_url(url) or "@" in urlsplit(url).netloc
                or not isinstance(row["id"], str)
                or (row["issuerTicker"] is not None and not isinstance(row["issuerTicker"], str))
                or re.search(r"[\s\\]", url)):
            continue
        pair = tuple(sorted(ids))
        stamp = timestamp(row["published"])
        source = source_key(url)
        if pair in excluded or not stamp or stamp > generated or source in used:
            continue
        identity = "|".join((url, "co_mention", *pair, str(row["issuerTicker"])))
        if row["id"] != hashlib.sha256(identity.encode()).hexdigest():
            continue
        by_source[source].add(pair)
        by_item[item].add((source, pair))
        pairs[pair].setdefault(source, set()).add((item, row["id"]))

    result = {"existingPairs": [], "unresolvedPairs": []}
    for pair, sources in sorted(pairs.items()):
        leads = []
        for source, items in sources.items():
            if (source in blocked_sources or len(by_source[source]) != 1 or
                    any(item in blocked_items or len(by_item[item]) != 1 for item, _ in items)):
                continue
            leads.append(min(lead for _, lead in items))
        if leads:
            target = "existingPairs" if pair in known else "unresolvedPairs"
            result[target].append({"entityIds": list(pair), "candidateIds": sorted(leads),
                                   "sourceCount": len(leads)})
    return result


def archived_items(root):
    # Month partitions are the existing archive of record. Fall back to the
    # rolling news archive only when the partition index does not exist.
    index=root/"data/news-store/index.json"
    if not index.exists():
        d=json.loads((root/"data/news-archive.json").read_text(encoding="utf8"))
        yield from d.get("items",[])
        return
    d=json.loads(index.read_text(encoding="utf8"))
    for row in d.get("months",[]):
        month=row["month"]
        if not re.fullmatch(r"\d{4}-(0[1-9]|1[0-2])",month):raise ValueError("Invalid month")
        p=root/"data/news-store"/(month+".json")
        z=json.loads(p.read_text(encoding="utf8"))
        yield from z.get("items",[])

# Private research only. Never feed these rows to run() or the public graph.
FI_NS = "http://schemas.fi.se/publika/vardepappersfonder/20200331"
STAKE = re.compile(r"\b(?:major (?:shareholdings?|holdings?|interests?)|changes? (?:in|of) (?:major )?(?:shareholdings?|ownership)|notification of (?:a )?(?:major )?holdings?|large shareholdings?|crossing of (?:the )?threshold|flagging|flaggemelding|flaggning|flaggningsmeddelande|storaktionærmeddelelse|liputusilmoitus|eierandel|ägarandel)\b")
VOTES = re.compile(r"\b(?:voting rights|rösträtter|stemmerettigheter|äänioikeudet)\b")


def _quarter(value):
    return day(value) and value[5:] in ("03-31", "06-30", "09-30", "12-31")


def _isin(value):
    if not isinstance(value, str) or not re.fullmatch("[A-Z]{2}[A-Z0-9]{9}[0-9]", value):
        return False
    digits = "".join(str(int(c, 36)) for c in value)
    return sum(sum(map(int, str(int(c)*(1+i%2)))) for i, c in enumerate(digits[::-1])) % 10 == 0


def swedish_funds(archive, period):
    """Read an already obtained FI quarterly ZIP in memory. Do not retain amounts or portfolio weights."""
    import zipfile
    import xml.etree.ElementTree as ET
    from decimal import Decimal
    if not _quarter(period):
        raise ValueError("Invalid quarter")
    seen = set()
    ns = {"": FI_NS}
    with zipfile.ZipFile(archive) as z:
        files = [f for f in z.infolist() if not f.is_dir()]
        if not files or len(files) > 5000 or sum(f.file_size for f in files) > 512*1024**2:
            raise ValueError("Invalid archive size")
        for f in files:
            if not f.filename.endswith(".xml") or f.file_size > 16*1024**2:
                raise ValueError("Unexpected report")
            xml = z.read(f).decode("utf-8-sig")
            if "<!" in xml or "\x00" in xml:
                raise ValueError("Unexpected XML declaration")
            root = ET.fromstring(xml)

            def field(node, path):
                found = node.findall(path, ns)
                if len(found) > 1:
                    raise ValueError("Conflicting fields")
                return (found[0].text or "").strip() if found else ""

            if (root.tag != "{"+FI_NS+"}VärdepappersfondInnehav" or
                    field(root, "Rapportinformation/Kvartalsslut") != period or
                    sum(bool(len(node)) for node in root.findall("Fondinformation", ns)) != 1):
                raise ValueError("Unexpected report type or date")
            manager = field(root, "Bolagsinformation/Fondbolag_institutnummer")
            fund = field(root, "Fondinformation/Fond_institutnummer")
            name = field(root, "Fondinformation/Fond_namn")
            if not name or not all(re.fullmatch("[0-9]+", v) for v in (manager, fund)) or fund in seen:
                raise ValueError("Missing or repeated fund")
            seen.add(fund)
            for item in root.iterfind("Fondinformation/FinansiellaInstrument/FinansielltInstrument", ns):
                isin = field(item, "ISIN-kod_instrument")
                amount = field(item, "Antal")
                if (field(item, "Tillgångsslag_enligt_LVF_5_kap") != "ÖverlåtbartVärdepapper" or
                        not _isin(isin) or not re.fullmatch(r"[0-9]+(?:\.[0-9]+)?", amount)
                        or Decimal(amount) <= 0):
                    continue
                yield dict(period=period, fundId=fund, managerId=manager, fundName=name, isin=isin)


def ownership_index(companies, listings=(), reviewed_classes=()):
    """Separate unique disclosure routes from unique fund security matches."""
    from collections import defaultdict
    from company_history import _excluded

    records, pairs, claims, symbols = (defaultdict(list) for _ in range(4))
    for row in reviewed_classes:
        if isinstance(row, dict) and isinstance(row.get("alias"), str):
            pairs[row["alias"]].append(row)
    for row in listings:
        if isinstance(row, dict) and isinstance(row.get("id"), str):
            records[row["id"]].append(row)

    for c in companies:
        key = c["id"]
        if c["kind"] == "unlisted":
            symbols[key].append(None if _excluded(c) else key)
            continue
        for lid in c["listingIds"]:
            if not isinstance(lid, str) or not lid:
                continue
            primary = lid == key or len(c["listingIds"]) == 1
            rows = records.get(lid, [])
            row = rows[0] if len(rows) == 1 else {}
            ok = len(rows) <= 1 and not _excluded(c) and not _excluded(row)
            if primary:
                isin = c.get("isin")
                ok = (ok and row.get("isin") in (None, isin) and (isin is None or _isin(isin))
                      and (not c.get("mic") or row.get("mic") in (None, c["mic"])))
            else:
                # The class may trade on a different venue from the anchor.
                isin, mic = row.get("isin"), row.get("mic")
                pair = pairs[lid][0] if len(pairs[lid]) == 1 else {}
                evidence = (row.get("identityStatus") == "isin_and_mic"
                            or (row.get("identityStatus") == "source_linked_listing_reference"
                                and row.get("sameIssuerAs") == key and safe_url(row.get("listingSource"))))
                ok = (ok and evidence and pair.get("anchor") == key and not _excluded(pair)
                      and _isin(isin) and isinstance(c.get("aliases"), list) and isin in c["aliases"]
                      and isinstance(mic, str) and re.fullmatch("[A-Z0-9]{4}", mic)
                      and lid.split(":")[1:2] == [mic])
            symbols[lid].append(key if ok else None)
            # Even a disputed claim blocks attribution to a different security.
            codes = [isin] + [item.get("isin") for item in rows]
            for code in {v for v in codes if _isin(v)}:
                claims[code].append((key, lid) if ok and code == isin else None)

    routes = {lid: keys[0] for lid, keys in symbols.items() if len(keys) == 1 and keys[0]}
    for hits in claims.values():
        if len(hits) > 1:
            for hit in hits:
                if hit:
                    routes.pop(hit[1], None)
    securities = {code: hits[0] for code, hits in claims.items()
                  if len(hits) == 1 and hits[0] and hits[0][1] in routes}
    return routes, securities


CAPITAL = re.compile(r"\b(?:share capital|capital shares?|equity stake|aktiekapital(?:et)?|aksjekapital(?:en)?|osakepääoma)\b")


def ownership_review(companies, notices, funds, as_of, *, listings=(), reviewed_classes=(), fund_period=None):
    """Private, dated review leads. No inferred ownership percentages or current positions."""
    from collections import defaultdict
    from company_history import _excluded
    if not day(as_of):
        raise ValueError("Invalid review date")
    out = {}
    for c in companies:
        key = c["id"]
        if not key or key in out or c["kind"] not in ("listed", "unlisted"):
            raise ValueError("Ambiguous directory")
        out[key] = []
    symbols, securities = ownership_index(companies, listings, reviewed_classes)
    by_url, rejected = defaultdict(set), set()

    def held(source):
        if "rights" in source and source["rights"] != "private_review":
            return True
        return _excluded(source) or any(source.get(flag, False) is not False
                                        for flag in ("revoked", "denied", "withheld", "held"))

    for row in notices:
        if not isinstance(row, dict):
            continue
        url = row.get("url")
        if (not isinstance(url, str) or not safe_url(url)
                or re.search(r"[\s\\\x00-\x1f]", url) or "@" in urlsplit(url).netloc):
            continue
        url = url.split("#")[0]
        if held(row):
            rejected.add(url)
            continue
        if row.get("duplicateOf") or row.get("duplicate") or row.get("routine"):
            continue
        direct = (row.get("identityTier") == "issuer_verified" and row.get("type") == "disclosure"
                  and row.get("match") in ("issuer_code", "source_issuer_name"))
        named = (row.get("identityTier") == "named_reference"
                 and row.get("match") in ("name_mentioned", "headline_search"))
        if not (direct or named):
            continue
        try:
            stamp = datetime.fromisoformat(row["published"].replace("Z", "+00:00"))
            if stamp.tzinfo is None:
                continue
            published = stamp.astimezone(timezone.utc).date().isoformat()
        except (KeyError, AttributeError, ValueError, OverflowError, TypeError):
            continue
        if published > as_of:
            continue
        title = textnorm(row.get("headline")) + " " + textnorm(row.get("english"))
        votes, capital = bool(VOTES.search(title)), bool(CAPITAL.search(title))
        if not votes and not capital and not STAKE.search(title):
            continue
        kind = "voting_notice" if votes else "capital_notice" if capital else "stake_notice"
        basis = ("votes_and_capital" if votes and capital else "voting_rights" if votes
                 else "share_capital" if capital else "unspecified")
        route = row.get("ticker")
        if not isinstance(route, str) or route not in symbols:
            rejected.add(url)
            continue
        by_url[url].add((symbols[route], route, published, kind, basis, direct))
    for url, hits in sorted(by_url.items()):
        if url not in rejected and len({h[:-1] for h in hits}) == 1:
            key, route, published, kind, basis, direct = max(hits)
            out[key].append(dict(kind=kind, sourceUrl=url, published=published, reviewRequired=True,
                                 routeId=route, basis=basis, attribution="issuer" if direct else "mention"))

    positions = defaultdict(list)
    for row in funds:
        if not isinstance(row, dict):
            continue
        period, isin, fund = row.get("period"), row.get("isin"), row.get("fundId")
        if (not _isin(isin) or isin not in securities or not _quarter(period)
                or (fund_period is not None and period != fund_period)
                or not 0 <= (date.fromisoformat(as_of) - date.fromisoformat(period)).days <= 200
                or not isinstance(fund, str) or not re.fullmatch("[0-9]+", fund)):
            continue
        positions[period, fund, isin].append(row)
    for (period, fund, isin), hits in sorted(positions.items()):
        r = hits[0]
        if (len(hits) != 1 or held(r) or not isinstance(r.get("managerId"), str)
                or not re.fullmatch("[0-9]+", r["managerId"])
                or not isinstance(r.get("fundName"), str) or not r["fundName"].strip()):
            continue
        key, lid = securities[isin]
        out[key].append(dict(kind="fund_position", source="FI", reviewRequired=True, isin=isin,
                             listingId=lid, basis="reported_position", fundId=fund, managerId=r["managerId"],
                             fundName=r["fundName"], period=period))
    return out


# Only Oslo NewsWeb has a directly comparable issuer code here. These are
# review topics, never the direction, counterparty or outcome of a transaction.
_COMMERCIAL_TOPICS = {
    "supply": re.compile(r"\b(?:suppl(?:y|ier|iers|ies)|procurement|leverandør(?:er)?)\b"),
    "customer": re.compile(r"\b(?:customers?|clients?|orders?|kunder?)\b"),
    "contract": re.compile(r"\b(?:contracts?|kontrakt(?:er)?)\b"),
}
_FINANCE = re.compile(r"\b(?:financing|refinancing|financial close|finansiering|new loans?|new credit facilit(?:y|ies))\b")
_DEBT = re.compile(r"\b(?:loans?|credit facilit(?:y|ies)|lenders?)\b")
_REPAY = re.compile(r"\b(?:repay(?:s|ing|ment|ments)?|repaid|redeem(?:s|ed|ing)?|redemption|nedbetaling)\b")


def _notice_time(value):
    if not isinstance(value, str) or "T" not in value:
        return None
    try:
        stamp = datetime.fromisoformat(value.removesuffix("Z") + ("+00:00" if value.endswith("Z") else ""))
        if stamp.tzinfo is not None:
            return stamp.astimezone(timezone.utc)
    except (ValueError, OverflowError):
        return None


def _newsweb_url(value):
    if not isinstance(value, str) or re.search(r"[\s\\\x00-\x1f\x7f]", value):
        return None
    # Only normalize a fragment, host case and the default HTTPS port.
    canonical = value.split("#", 1)[0]
    match = re.fullmatch(r"(?i:https://newsweb\.oslobors\.no)(?::443)?/message/([1-9][0-9]{0,9})", canonical)
    if match:
        return "https://newsweb.oslobors.no/message/" + match[1]


def commercial_review(companies, notices, as_of, *, listings=()):
    """Private disclosure pointers through a UTC date. Never included in discover() or run().

    Limit this pass to exact primary Oslo listings. No ticker aliases, inferred
    issuer codes, reported transactions, quoted titles or counterparty matching.
    """
    from collections import defaultdict
    from company_history import _excluded

    if not day(as_of):
        raise ValueError("Invalid review date")
    companies, listings = list(companies), list(listings)
    issuers = {}
    for company in companies:
        key = company["id"]
        if not isinstance(key, str) or not key.strip() or key in issuers:
            raise ValueError("Ambiguous directory")
        issuers[key] = company
    routes, _ = ownership_index(companies, listings)
    claims, by_id = defaultdict(set), defaultdict(set)
    rejected = set()
    for row in notices:
        if not isinstance(row, dict):
            continue
        stamp = _notice_time(row.get("published"))
        available = _notice_time(row.get("available"))
        if any(t and t.date().isoformat() > as_of for t in (stamp, available)):
            continue
        url = _newsweb_url(row.get("url"))
        notice_id = row.get("id")
        if isinstance(notice_id, str) and notice_id.strip():
            by_id[notice_id].add(url)
        if not url:
            continue
        route = row.get("ticker")
        key = routes.get(route) if isinstance(route, str) else None
        issuer = issuers.get(key, {})
        code = row.get("sourceIssuer")
        if (not stamp or ("available" in row and (not available or available < stamp))
                or not key or key != route or issuer.get("kind") != "listed" or issuer.get("mic") != "XOSL"
                or not issuer.get("name") or row.get("name") != issuer["name"]
                or not isinstance(code, str) or not re.fullmatch(r"[A-Z0-9]+", code) or code+".OL" != route
                or row.get("sourceFeed") != "newsweb" or row.get("sourceDomain") != "newsweb.oslobors.no"
                or row.get("publisher") != "Oslo NewsWeb" or row.get("type") != "disclosure"
                or row.get("match") != "issuer_code" or row.get("identityTier") != "issuer_verified"
                or row.get("relevance") != "strong" or _excluded(row)
                or row.get("routine") or row.get("duplicate") or row.get("duplicateOf")
                or row.get("listingId", route) != route or row.get("issuerId", key) != key
                or row.get("mic", "XOSL") != "XOSL"
                or ("isin" in row and (not _isin(row["isin"]) or row["isin"] != issuer.get("isin")))):
            rejected.add(url)
            continue
        # A conflicting title can have identical keywords. Compare both
        # normalized titles in memory, discarding them before returning.
        titles = tuple(textnorm(row[k]).strip() if isinstance(row.get(k), str) else ""
                       for k in ("headline", "english"))
        claims[url].add((key, code, stamp, available, titles))
    for urls in by_id.values():
        if len(urls) > 1:
            rejected.update(urls)

    out = {key: [] for key in issuers}
    for url, hits in sorted(claims.items()):
        if url in rejected or len(hits) != 1:
            continue
        key, code, stamp, available, titles = next(iter(hits))
        text = " ".join(titles)
        topics = [topic for topic, pattern in _COMMERCIAL_TOPICS.items() if pattern.search(text)]
        repayment = _REPAY.search(text)
        debt = _DEBT.search(text) or _FINANCE.search(text) or re.search(r"\b(?:bonds?|debt|notes?)\b", text)
        # Repaying existing financing is not new borrowing. A mixed notice
        # needs separate affirmative wording to keep both review topics.
        new_funding = re.search(r"\bnew (?:bank )?(?:financing|loans?|credit facilit(?:y|ies))\b", text)
        if repayment and debt:
            if new_funding:
                topics.append("financing")
            topics.append("repayment")
        elif _FINANCE.search(text) or _DEBT.search(text):
            topics.append("financing")
        if topics:
            out[key].append(dict(routeId=key, sourceIssuer=code, sourceUrl=url,
                                 published=stamp.isoformat(), available=available.isoformat() if available else None,
                                 topics=topics, reviewRequired=True, relationshipVerified=False))
    return out

_COMMERCIAL_ROLES = {
    "supplies": ("supplier", "customer", {"reported_supplier"}),
    "supply_contract": ("supplier", "customer", {"reported_order", "reported_contract", "signed_at_announcement"}),
    "service_contract": ("provider", "customer", {"reported_order", "reported_contract", "signed_at_announcement"}),
    "financing": ("lender", "borrower", {"reported_financing", "reported_signed_facility", "signed_syndicate"}),
    "debt_repayment": ("payer", "creditor", {"reported_repayment"}),
}


def commercial_evidence(companies, notices, graph, as_of, *, listings=()):
    """Private counts only. Two reviewed issuer disclosures must describe one event.

    The optional eventId is a reviewer-supplied join, never a title or date
    heuristic. Count a bilateral event once, without changing either lead.
    """
    from collections import defaultdict
    companies, notices, listings = list(companies), list(notices), list(listings)
    leads = commercial_review(companies, notices, as_of, listings=listings)
    # Missing locators cannot corroborate another notice. Keep graph validation
    # strict for the remaining evidence without modifying the original graph.
    eligible = [edge for edge in graph["relationships"]
                if isinstance(edge.get("sourceLocator"), str) and edge["sourceLocator"].strip()]
    entities = validate(dict(graph, relationships=eligible))
    routes, _ = ownership_index(companies, listings)
    directory = {c["id"]: c for c in companies}
    pointer = {x["sourceUrl"]: x for rows in leads.values() for x in rows}
    counts = dict.fromkeys(("missing","conflicting","ambiguous","duplicate","future","supported","corroborating"), 0)
    counts.update(issuers=len(leads), notices=len(pointer))
    if graph["compiledOn"] > as_of:
        counts["future"] = len(pointer)
        return counts

    def resolve(node):
        lid = node.get("listingId")
        if not isinstance(lid, str) or lid not in routes:
            return None
        key = routes[lid]
        c = directory.get(key)
        if (not c or key != lid or node.get("profileId", key) != key
                or node.get("memberId") and node["memberId"] not in c.get("members", [])
                or node.get("isin") and node["isin"] != c.get("isin")
                or node.get("mic", c.get("mic")) != c.get("mic")
                or node.get("name") not in [c["name"], *c.get("aliases", [])]):
            return None
        return key

    edges, material = defaultdict(list), defaultdict(set)
    for row in notices:
        if isinstance(row, dict) and (url := _newsweb_url(row.get("url"))) in pointer:
            dates = (_notice_time(row.get(k)) for k in ("published","available"))
            if any(t and t.date().isoformat() > as_of for t in dates):
                continue
            for field in ("headline", "english"):
                if isinstance(row.get(field), str) and (s := textnorm(row[field]).strip()):
                    material[url].add(s)
    for edge in eligible:
        url = _newsweb_url(edge["sourceUrl"])
        if url in pointer:
            edges[url].append(edge)

    def signature(edge):
        return edge["from"], edge["to"], edge["type"], edge.get("eventId"), edge.get("status"), edge.get("eventOn"), edge.get("amount")

    events = defaultdict(list)
    for url, lead in sorted(pointer.items()):
        hits = edges[url]
        if not hits:
            counts["missing"] += 1
            continue
        edge = hits[0]
        if len(hits) != 1:
            same = all(signature(e) == signature(edge) for e in hits)
            counts["duplicate" if same else "conflicting"] += 1
            continue
        left, right = (resolve(entities[edge[k]]) for k in ("from","to"))
        if not left or not right or left == right:
            counts["ambiguous"] += 1
            continue
        issuer = lead["routeId"]
        kind = edge["type"]
        event = edge.get("eventId")
        when = (lead["available"] or lead["published"])[:10]
        if (issuer not in (left, right) or edge["disclosedOn"] != lead["published"][:10]
                or edge["reviewedOn"] < when or kind not in _COMMERCIAL_ROLES):
            counts["conflicting"] += 1
            continue
        sender, receiver, states = _COMMERCIAL_ROLES[kind]
        topics = set(lead["topics"])
        expected = ({"financing"} if kind == "financing" else {"repayment"} if kind == "debt_repayment"
                    else {"supply","customer","contract"})
        if (not topics & expected or edge.get("fromRole", sender) != sender
                or edge.get("toRole", receiver) != receiver):
            counts["conflicting"] += 1
            continue
        if (not isinstance(event,str) or not event.strip() or edge.get("status") not in states
                or edge.get("independentDisclosure") is not True
                or any(edge.get(flag) for flag in ("candidate","reviewRequired","indirect","conditional","withdrawn"))):
            counts["missing"] += 1
            continue
        events[event].append((url, issuer, left, right, kind))

    for group in events.values():
        n = len(group)
        evidence = [edges[row[0]][0] for row in group]
        disagreement = any(len({json.dumps(e[k],sort_keys=True) for e in evidence if e.get(k) is not None}) > 1
                           for k in ("eventOn", "amount", "subject"))
        if disagreement or len({r[2:] for r in group}) > 1:
            counts["conflicting"] += n
        elif n == 1:
            counts["missing"] += 1
        elif (n != 2 or group[0][1] == group[1][1]
              or material[group[0][0]] & material[group[1][0]]):
            counts["duplicate"] += n
        else:
            counts["supported"] += 1
            counts["corroborating"] += 1
    return counts


def _register_lei(value):
    if not isinstance(value, str) or not re.fullmatch(r"[A-Z0-9]{18}[0-9]{2}", value):
        return False
    digits = "".join(str(int(c, 36)) for c in value)
    return 2 <= int(value[-2:]) <= 98 and int(digits) % 97 == 1


def _registry_key(value):
    """Keep authority and leading zeros. Only normalize documented Norwegian grouping."""
    if not isinstance(value, str):
        return None
    authority, _, number = value.partition(":")
    if authority == "RA000472":
        if not re.fullmatch(r"[0-9]{9}|[0-9]{3} [0-9]{3} [0-9]{3}", number):
            return None
        number = number.replace(" ", "")
    if re.fullmatch(r"RA[0-9]{6}", authority) and authority != "RA999999" and re.fullmatch(
            r"[A-Z0-9][A-Z0-9.-]{0,63}", number):
        return authority, number


def register_review(entities, matches, relationships, events, *, as_of):
    """Offline, normalized public evidence only. Never updates the published graph.

    matches are reviewed issuer-to-legal-entity bindings, not listing names.
    checkedOn is the verification date, not the date of a historical event.
    Sources must supply an exclusive validity bound and stable record IDs.
    Untracked endpoints may appear in accounting pairs, never as inferred issuers.
    """
    from collections import defaultdict
    from graphlib import CycleError, TopologicalSorter

    if not day(as_of):
        raise ValueError("Expected ISO review date")
    today = date.fromisoformat(as_of)
    common = {"public", "checkedOn", "validUntil"}

    def current(row, fields):
        return (isinstance(row, dict) and row.keys() <= common | fields
                and row.get("public") is True and day(row.get("checkedOn"))
                and day(row.get("validUntil")) and as_of < row["validUntil"]
                and 0 <= (today - date.fromisoformat(row["checkedOn"])).days <= 30)

    def token(value):
        return isinstance(value, str) and bool(re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_:.-]{0,127}", value))

    def unique(rows, key):
        # Conflicting versions of the same source identifier invalidate one another.
        index = {}
        for row in rows:
            if not isinstance(row, dict) or not token(row.get(key)):
                continue
            k = row[key]
            if k not in index:
                index[k] = row
            elif index[k] != row or any(type(v) is not type(index[k][f]) for f, v in row.items()):
                index[k] = None
        return [row for row in index.values() if row is not None]

    register = defaultdict(set)
    # Index raw claims before filtering. Rejecting one bad version must not
    # silently turn a disputed registry key into a unique binding.
    entities = list(entities)
    for row in entities:
        if isinstance(row, dict):
            key = _registry_key(row.get("registry"))
            if key:
                register[key].add(row["lei"] if _register_lei(row.get("lei")) else None)
    valid = set()
    for row in unique(entities, "lei"):
        lei = row["lei"]
        key = _registry_key(row.get("registry"))
        if (current(row, {"lei", "registry", "active", "status"})
                and _register_lei(lei) and row.get("active") is True
                and row.get("status") == "ISSUED" and ("registry" not in row or (key and register[key] == {lei}))):
            valid.add(lei)

    by_lei = defaultdict(set)
    blocked = set()
    by_issuer = defaultdict(set)
    approved = set()
    for row in matches:
        if not isinstance(row, dict) or not token(row.get("issuer")):
            continue
        issuer = row["issuer"]
        candidates = set()
        if "lei" in row and _register_lei(row["lei"]):
            candidates.add(row["lei"])
        if "registry" in row:
            candidates.update(register.get(_registry_key(row["registry"]), ()))
        for lei in candidates:
            by_lei[lei].add(issuer)
            by_issuer[issuer].add(lei)
        if (not current(row, {"issuer", "lei", "registry", "reviewed"})
                or row.get("reviewed") is not True or len(candidates) != 1
                or not candidates <= valid
                or ("lei" in row and not _register_lei(row["lei"]))
                or ("registry" in row and not register.get(_registry_key(row["registry"])))):
            blocked.update(candidates)
        else:
            approved.add((issuer, next(iter(candidates))))
    blocked.update(lei for issuer, lei in approved
                   if len(by_issuer[issuer]) != 1 or len(by_lei[lei]) != 1)
    issuers = {lei: issuer for issuer, lei in approved if lei not in blocked}

    pairs = defaultdict(list)
    parents = defaultdict(set)
    graph = TopologicalSorter()
    for row in unique(relationships, "record"):
        if not current(row, {"record", "child", "parent", "kind", "status", "active"}):
            continue
        child, parent, kind = row.get("child"), row.get("parent"), row.get("kind")
        if (row.get("active") is not True or row.get("status") != "PUBLISHED"
                or kind not in ("IS_DIRECTLY_CONSOLIDATED_BY", "IS_ULTIMATELY_CONSOLIDATED_BY")
                or not _register_lei(child) or not _register_lei(parent) or child == parent
                or child not in valid or parent not in valid or child in blocked or parent in blocked):
            continue
        graph.add(child, parent)
        parents[child, kind].add(parent)
        pairs[child, parent].append({k: row[k] for k in ("kind", "record", "checkedOn", "validUntil")})

    conflicts = {child for (child, _), group in parents.items() if len(group) > 1}
    try:
        graph.prepare()
    except CycleError:
        # A cycle cannot support a hierarchy. Keep independent components.
        pass
    resolved = set()
    while graph.is_active():
        ready = graph.get_ready()
        resolved.update(ready)
        graph.done(*ready)
    accounting = []
    for (child, parent), refs in sorted(pairs.items()):
        if (child in conflicts or child not in resolved
                or (child not in issuers and parent not in issuers)):
            continue
        accounting.append(dict(child=child, parent=parent, childIssuer=issuers.get(child),
                               parentIssuer=issuers.get(parent),
                               references=sorted(refs, key=lambda r: r["record"])))

    cases = []
    for row in unique(events, "record"):
        if (current(row, {"record", "subject", "eventOn", "reviewed", "role"})
                and row.get("reviewed") is True and row.get("role") == "subject"
                and _register_lei(row.get("subject")) and row["subject"] in issuers
                and day(row.get("eventOn")) and row["eventOn"] <= row["checkedOn"]):
            cases.append(dict(issuer=issuers[row["subject"]], subject=row["subject"],
                              record=row["record"], eventOn=row["eventOn"],
                              checkedOn=row["checkedOn"], validUntil=row["validUntil"]))
    return dict(status="review_only", accounting=accounting,
                events=sorted(cases, key=lambda r: r["record"]))


def corroborate_holdings(companies, notices, funds, evidence, as_of, *, listings=(), reviewed_classes=()):
    """Compatibility projection: a manager must never appear as a holder."""
    review = holding_review_report(companies, notices, funds, evidence, as_of, listings=listings,
                                   reviewed_classes=reviewed_classes)
    return [{k:v for k,v in row.items() if k != "managerId"} for row in review["records"]]


def holding_review_report(companies, notices, funds, evidence, as_of, *, listings=(), reviewed_classes=()):
    """Reconcile independently reviewed, normalized extracts with private discovery leads.

    The caller supplies the review and rights decisions. A matching notice anchors
    identity and date only. These are dated review records, never a current cap table.
    No beneficial ownership, nominee look-through or residual share is inferred.
    """
    from collections import defaultdict

    companies, listings, reviewed_classes = list(companies), list(listings), list(reviewed_classes)
    leads = ownership_review(companies, notices, funds, as_of, listings=listings,
                             reviewed_classes=reviewed_classes)
    _, securities = ownership_index(companies, listings, reviewed_classes)
    disclosures, positions = {}, set()
    for issuer, rows in leads.items():
        for row in rows:
            if row["kind"] == "fund_position":
                positions.add((issuer, row["listingId"], row["isin"], row["period"],
                               row["fundId"], row["managerId"]))
            elif row["attribution"] == "issuer":
                disclosures[issuer, row["routeId"], row["sourceUrl"], row["published"]] = row["basis"]

    shared = {"issuerId", "listingId", "isin", "holderId", "role", "observedOn", "published",
              "basis", "rights", "reviewed"}
    notice_fields = shared | {"sourceUrl", "percent", "denominator"}
    fund_fields = shared | {"source", "managerId"}
    denominators = {"share_capital": "class_outstanding_shares", "voting_rights": "class_voting_rights"}
    roles, amounts, records = defaultdict(set), defaultdict(set), {}
    contested, fund_dates = set(), defaultdict(set)
    managers = defaultdict(set)
    gaps = {key:set() for key in leads}
    unassigned = 0
    for row in evidence:
        if not isinstance(row, dict) or not isinstance(row.get("issuerId"), str) or row["issuerId"] not in gaps:
            unassigned += 1
            continue
        issues = gaps[row["issuerId"]]
        fields = ("issuerId", "listingId", "isin", "holderId", "observedOn", "basis")
        if not all(isinstance(row.get(k), str) for k in fields):
            issues.add("identity")
            continue
        issuer, lid, isin, holder, on, basis = (row[k] for k in fields)
        identity = issuer, lid, isin, holder, on
        claim = identity, basis
        # Veto contested claims across all copies, even if a denial arrived last.
        if (set(row) not in (notice_fields, fund_fields) or row["reviewed"] is not True
                or row["rights"] != "private_review"
                or any(not isinstance(row[k], str) for k in row if k not in ("reviewed", "percent"))):
            contested.add(claim)
            issues.add("review_or_rights")
            continue
        published, role = row["published"], row["role"]
        if securities.get(isin) != (issuer, lid):
            issues.add("security")
            continue
        if (not day(on) or not day(published)
                or not on <= published <= as_of or not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9:._-]{0,127}", holder)):
            issues.add("date_or_holder")
            continue
        result = dict(issuerId=issuer, listingId=lid, isin=isin, holderId=holder, role=role,
                      observedOn=on, published=published, basis=basis, reviewRequired=True)
        if "managerId" in row:
            manager = row["managerId"]
            managers[claim].add(manager)
            if (date.fromisoformat(as_of) - date.fromisoformat(on)).days > 200:
                issues.add("stale_position")
                continue
            if (row["source"] != "FI" or basis != "reported_position" or role != "fund"
                    or holder == manager or (issuer, lid, isin, on, holder, manager) not in positions):
                issues.add("fund_or_manager")
                contested.add(claim)
                continue
            fund_dates[claim].add(published)
            result.update(source="FI", managerId=manager)
        else:
            url = row["sourceUrl"]
            scope = disclosures.get((issuer, lid, url, published))
            if basis not in denominators or scope not in (basis, "votes_and_capital"):
                issues.add("notice_or_basis")
                continue
            # Conflicting capacity for the same dated holder must not promote a nominee.
            roles[identity].add(role)
            percent = row["percent"]
            if (role not in ("registered", "nominee") or row["denominator"] != denominators[basis]
                    or type(percent) not in (int, float) or not 0 <= percent <= 100):
                issues.add("role_or_amount")
                contested.add(claim)
                continue
            amounts[claim].add(percent)
            result.update(sourceUrl=url, percent=percent, denominator=row["denominator"])
        key = claim, published, result.get("sourceUrl", "")
        records[key] = result

    accepted = []
    counts = dict.fromkeys(leads, 0)
    covered = defaultdict(set)
    for (claim, _, _), row in sorted(records.items()):
        key = row["issuerId"]
        conflicts = set()
        if len(managers[claim]) > 1:
            conflicts.add("manager_conflict")
        if len(fund_dates[claim]) > 1:
            conflicts.add("publication_conflict")
        if len(amounts[claim]) > 1:
            conflicts.add("amount_conflict")
        if row["role"] != "fund" and len(roles[claim[0]]) > 1:
            conflicts.add("role_conflict")
        if conflicts or claim in contested:
            gaps[key].update(conflicts)
            continue
        accepted.append(row)
        counts[key] += 1
        if row["role"] == "fund":
            covered[key].add((key, row["listingId"], row["isin"], row["observedOn"],
                              row["holderId"], row["managerId"]))
        else:
            covered[key].add((key, row["listingId"], row["sourceUrl"], row["published"]))
    summary = {}
    for key in sorted(leads):
        mentions = sum(r.get("attribution") == "mention" for r in leads[key])
        outstanding = len(leads[key]) - mentions - len(covered[key])
        if not leads[key]:
            gaps[key].add("no_leads")
        if mentions:
            gaps[key].add("mention_only")
        if outstanding:
            gaps[key].add("no_reviewed_extract")
        summary[key] = dict(leads=len(leads[key]), matched=counts[key], reviewedLeads=len(covered[key]),
                            outstanding=outstanding, mentions=mentions, gaps=sorted(gaps[key]))
    return dict(asOf=as_of, publicPublication=False, records=accepted, issuers=summary, unassigned=unassigned)


_CHANGE_IDENTITY = (
    "investorId", "holderId", "holderName", "role", "memberIds", "managerId",
    "issuerId", "listingId", "shareClass", "isin", "mic", "basis", "denominator",
)
_CHANGE_PROOF = {"filedOn", "asOf", "reviewedOn", "reviewed", "rights", "source", "locator",
                 "sha256", "withdrawn", "amendment", "corporateAction", "ambiguous"}


_CHANGE_UNKNOWN = {
    "unknown", "na", "none", "null", "missing", "unverified", "pending", "tba", "tbd", "tbc",
    "unavailable", "notavailable", "notapplicable", "notreported", "placeholder", "unresolved",
    "unspecified", "undisclosed", "undefined", "ambiguous", "unconfirmed", "todo",
}


def _change_key(value):
    return "".join(c for c in value.casefold() if c.isalnum())


def _change_token(value):
    return (isinstance(value, str) and len(value) <= 120
            and all(re.fullmatch(r"[A-Za-z0-9]+(?:[_.-][A-Za-z0-9]+)*", part)
                    and _change_key(part) not in _CHANGE_UNKNOWN for part in value.split(":")))


def _entity_token(value):
    # A tracked group ID cannot identify a legal holder, issuer or manager.
    return (_change_token(value)
            and not any(re.fullmatch(r"inv[0-9]+", _change_key(part)) for part in value.split(":")))


def _change_class(value):
    if not _entity_token(value):
        return False
    key = _change_key(value)
    if key.startswith("class"):
        key = key.removeprefix("classes").removeprefix("class")
    if (":" in value or not key or key in _CHANGE_UNKNOWN
            or key in ("unclassified", "consolidated", "various", "aandb")
            or re.fullmatch(r"[A-Za-z][_.-][A-Za-z]", value)):
        return False
    return not re.fullmatch(
        r"(all|combined|aggregate|aggregated|total|mixed|multiple)(shares|classes|shareclasses)?", key)


def _change_listing(listing, mic):
    # Keep the paired-evidence token grammar. No ticker repairs or inferred MIC.
    if (not _entity_token(listing) or not isinstance(mic, str)
            or not re.fullmatch("[A-Z0-9]{4}", mic) or mic in ("XXXX", "0000")):
        return False
    parts = listing.split(":")
    if parts[0].casefold() in ("ref", "registry"):
        return len(parts) == 3 and parts[1] == mic
    return len(parts) == 1


def _change_text(value):
    if not isinstance(value, str) or not value.isprintable() or value.strip() != value or len(value) > 240:
        return False
    token = _change_key(value)
    return len(token) >= 2 and token not in _CHANGE_UNKNOWN


def _change_source(source):
    from urllib.parse import unquote
    if (not isinstance(source, str) or len(source) > 2048 or not safe_url(source)
            or not unquote(source).isprintable() or "\\" in unquote(source)
            or re.search(r"\s|%(?![a-fA-F0-9]{2})", source)):
        return None
    p = urlsplit(source)
    try:
        if (p.username is not None or p.port not in (443, None) or not p.path.strip("/")
                or not re.fullmatch(r"(?:[a-z0-9][a-z0-9-]*\.)+[a-z]{2,63}", p.hostname)
                or (p.query and not re.fullmatch(r"(?i:versionid)=[a-zA-Z0-9_.~%+=/-]{1,256}", p.query))
                or (p.fragment and not re.fullmatch(r"page=[1-9][0-9]{0,5}", p.fragment))):
            return None
    except ValueError:
        return None
    # Two different pages or query parameters cannot establish two reports.
    return p.hostname.rstrip("."), unquote(p.path).rstrip("/")


def _position_issue(row, cutoff):
    if not isinstance(row, dict):
        return "record"
    shares = row.get("basis") == "shares"
    measure = "shares" if shares else "percent"
    if row.keys() != set(_CHANGE_IDENTITY) | _CHANGE_PROOF | {measure}:
        return "fields"
    if row["reviewed"] is not True or row["rights"] != "private_review":
        return "review_or_rights"
    if (row["withdrawn"] is not False or row["ambiguous"] is not False
            or row["amendment"] != "original" or row["corporateAction"] != "none"):
        return "review_interrupted"
    if (not all(day(row[k]) for k in ("asOf", "filedOn", "reviewedOn"))
            or not row["asOf"] <= row["filedOn"] <= row["reviewedOn"] <= cutoff):
        return "chronology"
    if (not _change_source(row["source"]) or not _change_text(row["locator"])
            or not isinstance(row["sha256"], str) or not re.fullmatch("[a-f0-9]{64}", row["sha256"])):
        return "citation"
    if (not _change_token(row["investorId"]) or not _entity_token(row["issuerId"])
            or not re.fullmatch("INV(?!0+$)[0-9]{3,7}", row["investorId"])
            or not _entity_token(row["holderId"]) or not _change_text(row["holderName"])
            or re.fullmatch(r"inv[0-9]+", _change_key(row["holderName"]))
            or row["holderId"] in (row["issuerId"], row["investorId"])
            or row["role"] not in ("registered", "family_group", "managed")):
        return "identity"
    members, manager = row["memberIds"], row["managerId"]
    if row["role"] == "family_group":
        if (not isinstance(members, list) or not 2 <= len(members) <= 100
                or not all(_entity_token(k) for k in members)
                or len(set(members)) != len(members) or row["holderId"] in members):
            return "group_scope"
    elif members != []:
        return "group_scope"
    if row["role"] == "managed":
        if not _entity_token(manager) or manager == row["holderId"]:
            return "manager"
    elif manager is not None:
        return "manager"

    if shares:
        if (row["denominator"] != "class_shares" or not _change_class(row["shareClass"])
                or not _isin(row["isin"]) or not _change_listing(row["listingId"], row["mic"])):
            return "share_class"
        if not isinstance(row["shares"], str) or not re.fullmatch(r"0|[1-9][0-9]{0,19}", row["shares"]):
            return "quantity"
    else:
        # Issuer-wide percentages do not belong to an individual class.
        if (row["shareClass"] != "all" or any(row[k] is not None for k in ("listingId", "isin", "mic"))
                or (row["basis"], row["denominator"]) not in (
                    ("share_capital", "total_issued_shares"), ("voting_rights", "votes_excluding_treasury"))):
            return "denominator"
        from decimal import Decimal
        value = row["percent"]
        if (not isinstance(value, str) or not re.fullmatch(r"(?:0|[1-9][0-9]{0,2})(?:\.[0-9]{1,12})?", value)
                or Decimal(value) > 100):
            return "percentage"
    return None


def review_position_change(first, second, *, as_of):
    """Privately compare two separately reviewed original disclosures on one basis.

    Supply explicit review decisions including group membership, competing
    filings and intervening corporate actions. Never infer missing quantities,
    transactions, personal ownership or the cause of a reported difference.
    """
    from decimal import Decimal, localcontext

    def hold(reason):
        return dict(status="held", reason=reason, publicPublication=False)

    if not day(as_of):
        return hold("cutoff")
    for row in (first, second):
        issue = _position_issue(row, as_of)
        if issue:
            return hold(issue)
    if any(first[k] != second[k] for k in _CHANGE_IDENTITY):
        return hold("scope_or_basis_changed")
    if first["asOf"] >= second["asOf"] or first["filedOn"] >= second["filedOn"]:
        return hold("conflicting_periods")
    if (first["sha256"] == second["sha256"]
            or _change_source(first["source"]) == _change_source(second["source"])):
        return hold("duplicate_document")
    shares = first["basis"] == "shares"
    key = "shares" if shares else "percent"
    with localcontext() as ctx:
        ctx.prec = 32
        delta = Decimal(second[key]) - Decimal(first[key])
    receipts = [{k:r[k] for k in ("asOf", "filedOn", "source", "locator", "sha256", key)}
                for r in (first, second)]
    return dict(status="compared", publicPublication=False, reviewRequired=True,
                identity={k:first[k] for k in _CHANGE_IDENTITY}, disclosures=receipts,
                delta=format(delta, "f"), unit="shares" if shares else "percentage_points")


def reconcile_reports(graph, candidates, items):
    """Keep provenance on each report. Only collapse exact syndication of a dated announcement."""
    by_id, conflicts = {}, set()
    for item in items:
        if not isinstance(item, dict) or not isinstance(item.get("id"), str):
            continue
        key = item["id"]
        claim = (item.get("url"), item.get("published"), item.get("headline"))
        if not reviewable(item) or by_id.setdefault(key, claim) != claim:
            conflicts.add(key)
    reviewed = {}
    for edge in graph["relationships"]:
        if reviewable(edge) and edge.get("discoveryNewsId"):
            reviewed.setdefault(edge["discoveryNewsId"], []).append(edge["id"])
    groups = {}
    for row in candidates:
        key = row["newsId"]
        if key in conflicts or key not in by_id:
            continue
        url, published, title = by_id[key]
        if (url, published) != (row["sourceUrl"], row["published"]):
            continue
        if key in reviewed:
            row.update(status="related_evidence_recorded", relatedRelationshipIds=sorted(reviewed[key]))
        if (row["candidateType"] != "co_mention" or not isinstance(title, str) or len(title.strip()) < 24
                or not re.search(r"T\d\d:\d\d:\d\d", published)):
            continue
        signature = (published, tuple(row["entityIds"]), row["issuerTicker"], " ".join(title.split()))
        groups.setdefault(signature, []).append(row)
    for group in groups.values():
        originals = [r for r in group if re.fullmatch(r"https://newsweb\.oslobors\.no/message/\d+", r["sourceUrl"])]
        if len(originals) != 1:
            continue
        original, = originals
        for row in group:
            if row["status"] == "review_required" and row["sourceUrl"].startswith("https://news.google.com/rss/articles/"):
                row.update(status="repeat_report", duplicateOf=original["id"])


def run(root=ROOT):
    graph=json.loads((root/REL).read_text(encoding="utf8"))
    items=list(archived_items(root))
    extra = list(supplemental_items(root, items, datetime.now(timezone.utc)))
    candidates=discover(graph,items + extra)
    reconcile_reports(graph, candidates, items + extra)
    out={"schemaVersion":1,"generated":datetime.now(timezone.utc).isoformat(),"newsRecordsScanned":len(items),"notice":"Metadata-only leads, not evidence-backed relationships. Source review required; no headlines or article text copied.","candidates":candidates,"relatedEvidenceLeadCount":sum(r["status"]=="related_evidence_recorded" for r in candidates)}
    out["supplementalRecordsScanned"] = len(extra)
    p=root/OUT;tmp=p.with_suffix(".tmp");tmp.write_text(json.dumps(out,ensure_ascii=False,indent=2)+"\n",encoding="utf8");tmp.replace(p)
    print(json.dumps({"newsRecordsScanned":len(items),"verifiedSeedRelationships":len(graph["relationships"]),"reviewCandidates":len(candidates)}))
    return out

if __name__=="__main__":run()
