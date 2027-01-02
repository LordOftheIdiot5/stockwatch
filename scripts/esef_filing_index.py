"""European financial filing index validation using independently agreed issuer LEIs."""
import json,re,hashlib
from collections import Counter,defaultdict
from datetime import date
from pathlib import Path
from urllib.request import Request,urlopen
from gleif_isin_lei import valid_lei
ROOT=Path(__file__).resolve().parents[1]
URL="https://filings.xbrl.org/indexes/filings-2025.json"
SOURCE="https://filings.xbrl.org/docs/api"
TERMS="https://filings.xbrl.org/docs/about"
def targets(root, *, evidence=None):
    idx=json.loads((root/"data/esma-equity-history/index.json").read_text())
    p=idx["snapshot"]
    if not re.fullmatch(r"data/esma-equity-history/[0-9]{4}-[0-9]{2}-[0-9]{2}-[a-f0-9]{64}[.]json",p):raise ValueError("invalid snapshot pointer")
    raw=(root/p).read_bytes()
    if hashlib.sha256(raw).hexdigest()!=idx["snapshotSha256"]:raise ValueError("snapshot checksum mismatch")
    d=json.loads(raw);out=defaultdict(set)
    for r in d["records"]:
        if r["status"]!="matched" or r["gleifComparison"]!="agree" or len(r["esmaObservations"])!=1:continue
        lei=r["esmaObservations"][0]["lei"]
        if not valid_lei(lei) or r["gleifLEIs"]!=[lei]:raise ValueError("invalid independently agreed LEI")
        out[lei].update(r["listingIds"])
        if evidence is not None:
            evidence.append(dict(lei=lei, listingIds=r["listingIds"], isin=r["isin"],
                                 mic=r["mic"], sourceDate=d["sourceDate"]))
    if not out:raise ValueError("empty target set")
    return out
def inspect(d,wanted,year=2025):
    if not isinstance(d.get("data"),list) or len(d["data"])!=d.get("meta",{}).get("count") or not 1<=len(d["data"])<=30000:raise ValueError("incomplete filing index")
    entities={}
    for e in d.get("included",[]):
        if e.get("type")!="entity":continue
        if e["id"] in entities:raise ValueError("duplicate entity ID")
        entities[e["id"]]=e["attributes"]["identifier"]
    matches=defaultdict(list);countries=Counter();seen=set();orphans=0
    for f in d["data"]:
        if f["type"]!="filing" or f["id"] in seen:raise ValueError("duplicate or invalid filing")
        seen.add(f["id"])
        a=f["attributes"];period=date.fromisoformat(a["period_end"])
        if period.year!=year:raise ValueError("unexpected period year")
        countries[a["country"]]+=1
        entity=f["relationships"]["entity"]["data"]["id"];lei=entities.get(entity)
        if lei is None:orphans+=1;continue
        if lei not in wanted:continue
        # A missing JSON output or validation errors are counted separately, not discarded silently.
        has_json=isinstance(a.get("json_url"),str) and a["json_url"].startswith("/") and not a["json_url"].startswith("//")
        matches[lei].append({"country":a["country"],"period":period.isoformat(),"hasJSON":has_json,"errors":a.get("error_count")})
    if orphans:raise ValueError("unresolved filing/entity join")
    return {"source":SOURCE,"terms":TERMS,"periodEndYear":year,"indexedFilings":len(seen),"referenceCountries":dict(countries),"targetLEIs":len(wanted),"matchedLEIs":len(matches),"matchedFilings":sum(map(len,matches.values())),"matchedFilingsWithJSON":sum(x["hasJSON"] for arr in matches.values() for x in arr),"matchedFilingsWithNoReportedErrors":sum(x["errors"]==0 for arr in matches.values() for x in arr),"financialFactsPublished":0,"notice":"Exact issuer identity candidates from a dated ESMA/GLEIF agreement; repository is incomplete. Multiple filings/languages are separate observations. No financial values, copies of reports, or current-issuer claims published."}
def review_index(index, wanted, year, as_of):
    """Private, dated filing references. A clean validation result does not verify financial facts."""
    from datetime import datetime
    inspect(index, wanted, year)
    cutoff = date.fromisoformat(as_of)
    entities = {e["id"]: e["attributes"]["identifier"] for e in index["included"] if e["type"]=="entity"}
    seen, out = set(), defaultdict(list)
    for filing in index["data"]:
        link = filing["relationships"]["entity"]["data"]
        lei = entities[link["id"]]
        if lei not in wanted or not valid_lei(lei) or link.get("type","entity") != "entity":
            continue
        a = filing["attributes"]
        period = date.fromisoformat(a["period_end"])
        country, fx = a["country"], a.get("fxo_id")
        if not isinstance(country,str) or not re.fullmatch("[A-Z]{2}",country):
            continue
        prefix = f"{lei}-{period.isoformat()}-ESEF-{country}-"
        if not isinstance(fx,str) or not re.fullmatch(prefix+"[0-9]+",fx):
            continue
        if fx in seen:
            raise ValueError("Duplicate filing reference")
        seen.add(fx)
        try:
            added = datetime.fromisoformat(a["date_added"]).date()
        except (KeyError, TypeError, ValueError):
            continue
        if not period <= added <= cutoff:
            continue
        path = a.get("json_url")
        root = f"/{lei}/{period.isoformat()}/ESEF/{country}/{fx.rsplit('-',1)[1]}/"
        if (not isinstance(path, str) or not path.startswith(root) or not path.endswith(".json")
                or re.search(r"[\s\\?#\x00-\x1f]|%(?:2f|5c|2e|25)",path,re.I)
                or set(path.split("/")) & {"..","."}
                or not isinstance(a.get("sha256"),str) or not re.fullmatch("[a-f0-9]{64}",a["sha256"])
                or any(type(a.get(k)) is not int or a[k]!=0 for k in ("error_count","inconsistency_count"))):
            continue
        out[lei].append(dict(period=period.isoformat(), indexed=added.isoformat(),
                             url="https://filings.xbrl.org/filing/"+fx, sha256=a["sha256"],
                             reviewRequired=True, consolidationVerified=False))
    return {k:sorted(rows,key=lambda x:(x["period"],x["url"])) for k,rows in out.items()}


def _annual_references(index, wanted, year, as_of):
    from company_history import _annual_blocked
    refs = review_index(index, wanted, year, as_of)
    # A newer invalid version must not leave its older sibling eligible.
    entities = {e["id"]: e["attributes"]["identifier"] for e in index["included"] if e["type"] == "entity"}
    counts = Counter(entities[f["relationships"]["entity"]["data"]["id"]] for f in index["data"])
    for filing in index["data"]:
        lei = entities[filing["relationships"]["entity"]["data"]["id"]]
        if counts[lei] != 1 or _annual_blocked(filing) or _annual_blocked(filing["attributes"]):
            refs.pop(lei, None)
    return refs


def annual_preflight(root, as_of, *, retained=None, index=None, year=None):
    """Private offline review of stored annual sets. No downloads or writes."""
    from datetime import datetime, timezone
    from company_history import _directory, annual_recovery
    from financial_history import _annual_facts

    cutoff = date.fromisoformat(as_of)
    directory, registry = _directory(root / "data")
    if registry.get("signed") is not True:
        raise ValueError("Unsigned directory")
    published = []
    undated = 0
    for kind, key in (("sec", "issuerCik"), ("esef", "issuerLei")):
        doc = json.loads((root / "data" / f"fundamentals-{kind}-v1.json").read_text(encoding="utf8"))
        generated = datetime.fromisoformat(doc["generated"])
        rows = doc["companies"]
        if (doc.get("schemaVersion") != 1 or doc["dataset"] != kind+"-annual-fundamentals"
                or generated.tzinfo is None or generated.astimezone(timezone.utc).date() > cutoff
                or not isinstance(rows, list) or not rows or doc["coverage"]["companies"] != len(rows)
                or len({r[key] for r in rows}) != len(rows)
                or doc["coverage"]["listings"] != sum(len(r["listingIds"]) for r in rows)):
            raise ValueError("Incomplete published annual set")
        limit = generated.astimezone(timezone.utc).date()
        if kind == "esef":
            if date.fromisoformat(doc["asOf"]) > limit:
                raise ValueError("Invalid annual set date")
            limit = date.fromisoformat(doc["asOf"])
        for row in rows:
            end = date.fromisoformat(row["periodEnd"])
            if (not row["filings"] or not 350 <= (end - date.fromisoformat(row["periodStart"])).days + 1 <= 380
                    or len({r["url"] for r in row["filings"]}) != len(row["filings"])):
                raise ValueError("Invalid published receipts")
            if kind == "esef":
                if (row["identityMatch"] != "exact_isin_mic_figi_to_lei_unreviewed"
                        or not valid_lei(row[key]) or not _annual_facts(row)):
                    raise ValueError("Invalid published ESEF period")
                # Some published annual sets have repository availability only.
                # Count their presence separately from eligibility for dated analysis.
                prefix = f"https://filings.xbrl.org/filing/{row[key]}-{end}-ESEF-"
                for receipt in row["filings"]:
                    available = date.fromisoformat(receipt["available"])
                    if (not re.fullmatch(re.escape(prefix) + r"[A-Z]{2}-[0-9]+", receipt["url"])
                            or not end <= available <= limit or (receipt["published"] is not None
                                and not end <= date.fromisoformat(receipt["published"]) <= available)):
                        raise ValueError("Invalid published ESEF receipt")
                undated += any(f["published"] is None for f in row["filings"])
            else:
                if (row["identityMatch"] != "sec_issuer_listing" or not re.fullmatch("[0-9]{10}", row[key])
                        or not row["metrics"]):
                    raise ValueError("Invalid published SEC period")
                for receipt in row["filings"]:
                    acc = receipt["accession"]
                    prefix = f"https://www.sec.gov/Archives/edgar/data/{int(row[key])}/{acc.replace('-', '')}/"
                    if (not re.fullmatch("[0-9]{10}-[0-9]{2}-[0-9]{6}", acc)
                            or receipt["url"] != prefix + acc + "-index.htm"
                            or not end <= date.fromisoformat(receipt["published"]) <= limit):
                        raise ValueError("Invalid published SEC receipt")
        published.extend(rows)

    links = []
    wanted = targets(root, evidence=links)
    if any(date.fromisoformat(r["sourceDate"]) > cutoff for r in links):
        raise ValueError("Future identity evidence")
    refs = None
    if index is not None:
        refs = _annual_references(index, wanted, year, as_of)
    result = annual_recovery(directory, published, links, as_of, retained=retained, references=refs)
    result["publishedWithMissingPublicationDate"] = undated
    return result


def _review_json(raw, limit):
    """Do not silently select one of two JSON facts with the same key."""
    def unique(pairs):
        obj = dict(pairs)
        if len(obj) != len(pairs):
            raise ValueError("Duplicate JSON key")
        return obj

    def invalid(_):
        raise ValueError("Non-finite JSON value")

    if not isinstance(raw, bytes) or not 0 < len(raw) <= limit:
        raise ValueError("Missing or oversized review input")
    return json.loads(raw, object_pairs_hook=unique, parse_float=str, parse_constant=invalid)


def annual_gap_plan(root, as_of, index_bytes):
    """Match DATA25 gaps only. A locator proves neither facts nor publication."""
    from esef_bulk_fundamentals import BASE, LIMIT, known_date
    from company_history import _annual_blocked

    gaps = annual_preflight(root, as_of)
    exact = {row["lei"]: row for row in gaps["queue"] if "lei" in row}
    if len(exact) != gaps["exactIdentity"]:
        raise ValueError("Ambiguous gap identity")
    index = _review_json(index_bytes, LIMIT)
    refs = _annual_references(index, exact, 2025, as_of)
    entities = {e["id"]: e["attributes"]["identifier"] for e in index["included"]
                if e["type"] == "entity"}
    counts = Counter(entities[e["relationships"]["entity"]["data"]["id"]] for e in index["data"])
    routes = {lei: "no_index_match" for lei in exact}
    candidates = []
    for entry in index["data"]:
        link = entry["relationships"]["entity"]["data"]
        lei = entities[link["id"]]
        if lei not in exact:
            continue
        attrs = entry["attributes"]
        if counts[lei] != 1:
            routes[lei] = "multiple_filings"
            continue
        if any(_annual_blocked(item) for item in (entry, attrs, link)):
            routes[lei] = "amended_or_held"
            continue
        if not known_date(attrs.get("date_added")) or not known_date(attrs.get("published")):
            routes[lei] = "missing_date"
            continue
        routes[lei] = "index_hold"
        if len(refs.get(lei, ())) != 1:
            continue
        ref = refs[lei][0]
        published = known_date(attrs.get("published"))
        indexed = known_date(attrs.get("date_added"))
        if not published or not indexed or not ref["period"] <= published.isoformat() <= indexed.isoformat() <= as_of:
            routes[lei] = "publication_hold"
            continue
        # The validated issuer/period/country/version directory must be followed
        # by one plain filename. Never accept external URLs or encoded paths.
        path = attrs["json_url"]
        if not re.fullmatch(r"/[A-Z0-9]{20}/[0-9-]{10}/ESEF/[A-Z]{2}/[0-9]+/[A-Za-z0-9_.-]+\.json", path):
            continue
        routes[lei] = "eligible"
        candidates.append(dict(lei=lei, listing=exact[lei]["id"], evidenceDate=exact[lei]["evidenceDate"],
                               periodEnd=ref["period"], sourceUrl=ref["url"], jsonUrl=BASE + path[1:],
                               published=published.isoformat(), indexed=ref["indexed"],
                               filingSha256=ref["sha256"]))
    return dict(asOf=as_of, indexUrl=URL, indexSha256=hashlib.sha256(index_bytes).hexdigest(),
                exactIdentity=len(exact), routes=dict(Counter(routes.values())),
                candidates=sorted(candidates, key=lambda c: c["listing"]))


def annual_gap_facts(candidate, raw, as_of):
    """Extract only directly reported IFRS facts. Keep review status and provenance."""
    from company_history import _annual_blocked
    from esef_bulk_fundamentals import REPORT_LIMIT, FIELDS, extract
    from financial_history import _annual_receipts, _annual_facts
    report = _review_json(raw, REPORT_LIMIT)
    if (_annual_blocked(report) or _annual_blocked(report["documentInfo"])
            or not isinstance(report["facts"], dict)):
        raise ValueError("Report hold")
    for fact in report["facts"].values():
        if _annual_blocked(fact):
            raise ValueError("Fact hold")
        dimensions = fact.get("dimensions", {})
        if (set(dimensions) == {"concept", "entity", "period", "unit"}
                and dimensions["concept"].split(":")[-1] in FIELDS
                and dimensions["entity"].split(":")[-1] == candidate["lei"]):
            # xBRL-JSON monetary amounts are already absolute. Never infer
            # a multiplier or convert an unknown scale to base currency.
            amount = fact.get("value")
            if (type(fact.get("scale", 0)) is not int or fact.get("scale", 0) != 0
                    or (amount is not None and not re.fullmatch(
                        r"-?[0-9]+(?:\.[0-9]+)?(?:[eE][+-]?[0-9]{1,2})?", str(amount)))):
                raise ValueError("Unsupported monetary scale or value")
    values = extract(report, candidate)
    if values["conflictingFacts"]:
        raise ValueError("Conflicting annual facts")
    receipt = dict(url=candidate["sourceUrl"], published=candidate["published"],
                   available=candidate["indexed"])
    result = dict(issuerLei=candidate["lei"], listingIds=[candidate["listing"]],
                  evidenceDate=candidate["evidenceDate"], periodEnd=candidate["periodEnd"],
                  periodStart=values["periodStart"], currency=values["currency"],
                  unit=values["currency"], scale=0, metrics=values["metrics"], filings=[receipt],
                  reportUrl=candidate["jsonUrl"], reportSha256=hashlib.sha256(raw).hexdigest(),
                  filingSha256=candidate["filingSha256"], identityMatch="esma_gleif_agreement",
                  reviewRequired=True, consolidationVerified=False, publicPublication=False)
    if not _annual_receipts(result, as_of) or not _annual_facts(result):
        raise ValueError("Invalid annual evidence")
    return result


def private_review(root, directory, history, index, year, as_of, *, retained=()):
    """Offline replay using the preflight checksum and ESMA/GLEIF agreement."""
    from company_history import filing_backlog, retained_filings
    links = []
    wanted = targets(root, evidence=links)
    if any(date.fromisoformat(row["sourceDate"]) > date.fromisoformat(as_of) for row in links):
        raise ValueError("Future issuer evidence")
    plan = filing_backlog(directory, history, links, review_index(index, wanted, year, as_of))
    return retained_filings(plan, directory, retained, as_of)


def main():
    with urlopen(Request(URL,headers={"User-Agent":"Nordl Stockwatch (+https://stocks.nordl.dev/)","Accept":"*/*"}),timeout=60) as r:
        if r.geturl()!=URL:raise ValueError("unexpected redirect")
        raw=r.read(64*1024**2+1)
    if len(raw)>64*1024**2:raise ValueError("index bound")
    out=inspect(json.loads(raw),targets(ROOT))
    print("ESEF_FILING_PREFLIGHT "+json.dumps({**out,"indexUrl":URL,"sha256":hashlib.sha256(raw).hexdigest()},sort_keys=True))
if __name__=="__main__":main()
