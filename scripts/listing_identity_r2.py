"""Private, content-addressed retention of scoped weekly identity candidates."""
import hashlib,json,os,re
from datetime import date,datetime,timezone
from private_r2_archive import BUCKET,configuration,immutable_put
from exchange_identity import valid_isin
from gleif_isin_lei import valid_lei
from research_coverage import valid_figi, SOURCE
from esma_firds_preflight import DOCS,NAME
def encode(obj):
    return json.dumps(obj,sort_keys=True,ensure_ascii=False,separators=(",",":"),allow_nan=False).encode()
def sha(raw):return hashlib.sha256(raw).hexdigest()
def prepare(summary,candidates,targets):
    from esma_identity_history import RIGHTS
    from listing_identity_batch import VENUES
    group=summary["group"];day=summary["sourceDate"]
    if group not in VENUES or date.fromisoformat(day).isoformat()!=day:raise ValueError("invalid source scope")
    if summary["currentStateEstablished"] is not False or summary["publishedPrices"]!=0 or len(candidates)!=summary["candidateMatches"] or not 0<len(candidates)<=len(targets)<=4000:raise ValueError("invalid counts or claims")
    parts=summary["sourceParts"];numbers=set();totals=set();rows=0
    for part in parts:
        m=NAME.fullmatch(part["name"])
        if not m or m[1]!="FULINS_E" or m[2]!=day.replace("-","") or not re.fullmatch("[a-f0-9]{64}",part["sha256"]) or type(part["rows"]) is not int or part["rows"]<=0:raise ValueError("invalid source part")
        n=int(m[3]);total=int(m[4])
        if n in numbers:raise ValueError("duplicate source part")
        numbers.add(n);totals.add(total);rows+=part["rows"]
    if totals!={len(parts)} or numbers!=set(range(1,len(parts)+1)) or rows!=summary["sourceRows"]:raise ValueError("incomplete source parts")
    ids=set();pairs=set();out=[]
    for r in candidates:
        id_=r["listingId"];pair=(r["isin"],r["mic"])
        if id_ in ids or pair in pairs or targets.get(id_)!=(r["figi"],r["mic"]) or r["mic"] not in VENUES[group] or not valid_isin(r["isin"]) or not valid_figi(r["figi"]) or not valid_lei(r["lei"]) or not re.fullmatch("ES[A-Z]{4}",r["cfi"]) or not re.fullmatch("[A-Z]{3}",r["currency"]):raise ValueError("invalid or ambiguous identity")
        if r.get("status")!="exact_candidate_join" or r.get("reviewRequired") is not True or r.get("pricePublicationAllowed") is not False:raise ValueError("invalid review state")
        ids.add(id_);pairs.add(pair)
        out.append({k:r[k] for k in ("listingId","isin","mic","figi","lei","cfi","currency","status","reviewRequired","pricePublicationAllowed")})
    return {"schemaVersion":1,"group":group,"sourceDate":day,"source":"ESMA FIRDS","sourceUrl":DOCS,"sourceRights":RIGHTS,"mappingSource":SOURCE,"sourceParts":parts,"sourceRows":rows,"candidateMatches":len(out),"currentStateEstablished":False,"publicPublication":False,"records":sorted(out,key=lambda x:x["listingId"])}
def write_verified(client,key,raw):
    state=immutable_put(client,raw,key,{"dataset":"listing-identity-candidates","publicpublication":"false"},"application/json")
    s=client.get_object(Bucket=BUCKET,Key=key)["Body"]
    try:actual=s.read(len(raw)+1)
    finally:s.close()
    if actual!=raw:raise ValueError("readback mismatch")
    return state
def archive(client,summary,candidates,targets,observed_at=None):
    data=prepare(summary,candidates,targets);body=encode(data);digest=sha(body)
    key=f"listing-identity/v1/{data['group']}/{data['sourceDate']}/{digest}.json"
    state=write_verified(client,key,body)
    # Receipt distinguishes the dated regulatory baseline from a later
    # mapping observation. Identical candidate bodies deduplicate across runs.
    stamp=observed_at or datetime.now(timezone.utc).isoformat()
    t=datetime.fromisoformat(stamp)
    if t.tzinfo is None or t.date()<date.fromisoformat(data["sourceDate"]):raise ValueError("invalid mapping observation time")
    receipt=encode({"schemaVersion":1,"objectKey":key,"objectSha256":digest,"sourceDate":data["sourceDate"],"mappingObservedAt":stamp,"candidateMatches":data["candidateMatches"],"currentStateEstablished":False,"publicPublication":False,"readbackVerified":True})
    receipt_key=f"listing-identity/v1/receipts/{sha(receipt)}.json"
    write_verified(client,receipt_key,receipt)
    return {"storageStatus":state,"retainedCandidateRecords":len(candidates),"receiptKey":receipt_key,"readbackVerified":True}
def archive_live(summary,candidates,targets):
    if os.environ.get("STOCKWATCH_IDENTITY_PRIVATE_RETENTION")!="true":raise ValueError("explicit private retention required")
    import boto3
    from botocore.config import Config
    account=configuration(os.environ,smoke_only=True)
    client=boto3.client("s3",endpoint_url=f"https://{account}.r2.cloudflarestorage.com",region_name="auto",aws_access_key_id=os.environ["STOCKWATCH_R2_ACCESS_KEY_ID"],aws_secret_access_key=os.environ["STOCKWATCH_R2_SECRET_ACCESS_KEY"],config=Config(signature_version="s3v4",connect_timeout=15,read_timeout=60,retries={"max_attempts":3}))
    return archive(client,summary,candidates,targets)


# Independent of the weekly exchange archive. Only the private daily runner
# can advance this checkpoint. No raw HTML, API payloads or public artifacts.
REVIEW_PREFIX = "listing-identity/global-review/v1/"
CHECKPOINT = REVIEW_PREFIX + "progress.json"
MAX_PRIVATE = 8 * 1024 * 1024
# Approved legal notices. Neither a directory URL nor a redirect can extend this list.
ISSUER_PAGES = {
    "unlisted:alice-bob": ("Alice & Bob", "FR", "https://les-houches-ftqc-workshop.alice-bob.com/legal-notice"),
    "unlisted:mistral": ("Mistral AI", "FR", "https://mistral.ai/fr/legal/"),
    "unlisted:reetec": ("REEtec", "NO", "https://www.reetec.no/contact"),
}


def _directory_check(directory, registry):
    coverage = directory["coverage"]
    kinds = [c["kind"] for c in directory["companies"]]
    if (registry.get("signed") is not True
            or not re.fullmatch("[0-9a-f]{64}", directory.get("payloadHash") or "")
            or type(directory["generation"]) is not int
            or any(directory[k] != registry[k] for k in ("generation", "payloadHash"))
            or not kinds or coverage != registry["companyCoverage"]
            or coverage["generation"] != directory["generation"]
            or coverage["total"] != len(kinds)
            or set(kinds) - {"listed", "unlisted"}
            or any(kinds.count(k) != coverage[k] for k in ("listed", "unlisted"))):
        raise ValueError("directory generation mismatch")


def issuer_candidates(directory, registry, documents, pins, as_of):
    """Private review, never admission. Use a verified directory and independent
    SHA256 pins for each canonical JSON input, not the original provider ZIP.
    """
    from collections import Counter, defaultdict
    from company_history import _excluded
    from relationship_discovery import ownership_index, _register_lei, day
    _directory_check(directory, registry)
    companies = directory["companies"]
    ids = [c["id"] for c in companies]
    if (not day(as_of) or not all(isinstance(k, str) and k for k in ids)
            or len(set(ids)) != len(ids)):
        raise ValueError("Invalid company roster or cutoff")
    expected = {"classes", "listings", "gleif", "esef"}
    if not documents.keys() <= expected or documents.keys() != pins.keys():
        raise ValueError("Invalid source manifest")
    for name, doc in documents.items():
        if pins[name] != sha(encode(doc)):
            raise ValueError("Candidate input digest mismatch")
    for name, field in (("gleif", "sourceDate"), ("esef", "asOf")):
        if name in documents:
            stamp = documents[name].get(field)
            if not day(stamp) or not 0 <= (date.fromisoformat(as_of) - date.fromisoformat(stamp)).days <= 30:
                raise ValueError("Candidate snapshot outside review window")
    if any(_excluded(documents[k]) for k in ("esef", "gleif") if k in documents):
        raise ValueError("Restricted source")
    if "esef" in documents and (documents["esef"].get("dataset") != "esef-annual-fundamentals"
                                or documents["esef"].get("source") != "https://filings.xbrl.org/"):
        raise ValueError("Unknown filing source")
    routes, securities = ownership_index(companies, documents.get("listings", []),
                                         documents.get("classes", []))
    claims, used = defaultdict(set), defaultdict(set)
    sources, registry_keys = defaultdict(set), defaultdict(set)
    blocked = set()

    def claim(key, lei, source):
        if not _register_lei(lei):
            blocked.add(key)
            return
        claims[key].add(lei)
        used[lei].add(key)
        sources[key].add(source)

    gleif = documents.get("gleif", {})
    if "gleif" in documents and gleif.get("source") != "ANNA/GLEIF":
        raise ValueError("Unknown identity source")
    records = gleif["records"] if "gleif" in documents else []
    frequencies = Counter(r["isin"] for r in records)
    for row in records:
        code = row["isin"]
        if code not in securities:
            continue
        key, lid = securities[code]
        classes, leis = row.get("listingIds"), row.get("leis")
        if (frequencies[code] == 1 and row.get("status") == "unmatched"
                and leis == [] and classes == [lid]):
            continue
        if (frequencies[code] != 1 or row.get("status") != "matched"
                or _excluded({k:v for k,v in row.items() if k != "status"})
                or classes != [lid] or routes.get(lid) != key
                or not isinstance(leis, list) or len(leis) != 1):
            blocked.add(key)
            continue
        claim(key, leis[0], "isin")

    listed = {c["id"] for c in companies if c["kind"] == "listed"}
    for row in documents["esef"]["companies"] if "esef" in documents else []:
        members = row.get("listingIds")
        if not isinstance(members, list) or not all(isinstance(k, str) for k in members):
            raise ValueError("Malformed filing listing IDs")
        owners = {routes.get(k) for k in members}
        if (len(owners) != 1 or not owners <= listed or len(set(members)) != len(members)
                or row.get("identityMatch") != "exact_isin_mic_figi_to_lei_unreviewed"
                or _excluded(row)):
            blocked.update(owners & listed)
            continue
        claim(next(iter(owners)), row.get("issuerLei"), "filing")

    # Authority-specific, never infer a legal identity from a display name.
    for c in companies:
        if c["kind"] != "unlisted" or c.get("country") != "NO" or _excluded(c):
            continue
        members = c.get("members")
        if isinstance(members, list) and len(members) == 1 and isinstance(members[0], str):
            m = re.fullmatch(r"entity:NO:([0-9]{9})", members[0])
            if m:
                number = m[1]
                if number != "000000000" and sum(int(n)*w for n,w in zip(number, (3,2,7,6,5,4,3,2,1))) % 11 == 0:
                    registry_keys["RA000472:" + number].add(c["id"])
    by_id = {}
    for scoped, owners in registry_keys.items():
        if len(owners) == 1:
            by_id[next(iter(owners))] = scoped
        else:
            blocked.update(owners)
    rows = {}
    for key in sorted(ids):
        hits = claims[key]
        row = dict(status="unresolved", reviewRequired=True, sources=sorted(sources[key]))
        if key in blocked or len(hits) > 1 or any(len(used[h]) > 1 for h in hits):
            row["status"] = "conflict"
        elif hits:
            row.update(status="candidate", candidateLei=next(iter(hits)))
        elif key in by_id:
            row.update(status="registry_only", registryKey=by_id[key])
        rows[key] = row
    return dict(generation=directory["generation"], payloadHash=directory["payloadHash"],
                asOf=as_of, digests=dict(pins), missing=sorted(expected - documents.keys()),
                rows=rows, publicPublication=False)


def private_inputs(root):
    def read(name):
        return json.loads((root / "data" / (name + ".json")).read_bytes())
    directory = read("company-directory-v1")
    registry = read("onboarding-registry")
    _directory_check(directory, registry)
    owners = {}
    for issuer in read("fundamentals-esef-v1")["companies"]:
        lei = issuer["issuerLei"]
        for lid in issuer["listingIds"]:
            if not valid_lei(lei) or owners.setdefault(lid, lei) != lei:
                raise ValueError("ambiguous filing identity")
    return directory, read("listing-coverage-v1")["records"], owners


def _read_progress(client):
    try:
        obj = client.get_object(Bucket=BUCKET, Key=CHECKPOINT)
    except Exception as error:
        if getattr(error, "response", {}).get("Error", {}).get("Code") == "NoSuchKey":
            return {}, None
        raise
    stream = obj["Body"]
    try:
        raw = stream.read(MAX_PRIVATE+1)
    finally:
        stream.close()
    if (len(raw) > MAX_PRIVATE or not obj.get("ETag")
            or obj["Metadata"].get("sha256") != sha(raw)):
        raise ValueError("invalid review progress")
    data = json.loads(raw)
    if data["schema"] != 1 or data["publicPublication"] is not False:
        raise ValueError("unknown review format")
    return data, obj["ETag"]


def _save_progress(client, previous, snapshot):
    raw = encode(snapshot)
    if len(raw) > MAX_PRIVATE:
        raise ValueError("review size")
    # Keep dated review evidence even when the daily fingerprint rolls over.
    write_verified(client, REVIEW_PREFIX+"evidence/"+sha(raw)+".json", raw)
    condition = {"IfMatch":previous} if previous else {"IfNoneMatch":"*"}
    client.put_object(Bucket=BUCKET, Key=CHECKPOINT, Body=raw, ContentType="application/json",
                      Metadata={"sha256":sha(raw),"publicpublication":"false"}, **condition)
    current, etag = _read_progress(client)
    if encode(current) != raw:
        raise ValueError("concurrent update or readback mismatch")
    return etag


def _provider(url, jobs=None):
    """Fixed HTTPS endpoints only, no redirects or personal data in diagnostics."""
    import time
    from urllib.request import build_opener, HTTPRedirectHandler, Request
    from registry_isin import FIRDS, OPENFIGI, AGENT

    class Direct(HTTPRedirectHandler):
        def redirect_request(self, *args):
            return None

    page = url in {item[2] for item in ISSUER_PAGES.values()}
    if jobs is not None:
        if url != OPENFIGI or not 1 <= len(jobs) <= 10:
            raise ValueError("mapping scope")
    elif not (page or url.startswith((FIRDS+"?", "https://api.gleif.org/api/v1/lei-records?",
              "https://recherche-entreprises.api.gouv.fr/search?q="))
              or re.fullmatch(r"https://data\.brreg\.no/enhetsregisteret/api/enheter/[0-9]{9}",url)):
        raise ValueError("review endpoint")
    time.sleep(3 if jobs is not None else 1.5)
    request = Request(url, data=encode(jobs) if jobs is not None else None,
                      headers={"User-Agent":AGENT,"Accept":"text/html" if page else "application/json"})
    if jobs is not None:
        request.add_header("Content-Type","application/json")
    with build_opener(Direct()).open(request,timeout=20) as response:
        if response.status != 200 or response.geturl() != url:
            raise ValueError("unexpected response")
        raw = response.read(1500001)
    if len(raw) > 1500000:
        raise ValueError("oversized response")
    if page:
        import html
        visible = re.sub(r"(?is)<(script|style).*?</\1>", " ", raw.decode("utf8"))
        return " ".join(html.unescape(re.sub("<[^>]+>", " ",visible)).split())
    return json.loads(raw)


def _review_turn(pool, state, now):
    """Plan one group. Priority attempts must yield to the oldest queue position."""
    from news_universe import pending_until, rotate_ids
    history = state.get("visits", {})
    fifo = rotate_ids(pool, state.get("rotation", []))
    ready = [key for key in fifo if key not in state.get("records", {})
             and not pending_until(state.get("lookupAfter", {}).get(key), now)]
    if not ready or not state.get("priorityNext"):
        return fifo
    def rank(key):
        visit = history.get(key, {})
        stamp = visit.get("day")
        if not stamp:
            return (0 if key not in history else 1, "")
        # A week without a check outranks a recent incomplete result.
        stale = (now.date() - date.fromisoformat(stamp)).days >= 7
        return (2 if stale else 3 if visit["gap"] else 4, stamp)
    first = min(ready, key=rank)
    return [first] + [k for k in fifo if k != first]


def _checkpoint_turn(pool, state, following, now):
    # Carry scheduling hints only, never evidence, across input generations.
    visits = {key: state.get("visits", {}).get(key, {}) for key in pool}
    previous = state.get("records", {}) if state.get("fingerprint") == following["fingerprint"] else {}
    finished = following["records"].keys() - previous.keys()
    for key in finished:
        visits[key] = {"day": now.date().isoformat(),
                       "gap": following["records"][key].get("status") not in (
                           "review_registration", "review_exact_listing")}
    following["visits"] = visits
    # A failed priority attempt moves to the back. Do not promote the same
    # unvisited group again after the global provider cooldown.
    following["priorityNext"] = (False if following.get("issue") else
                                 bool(state.get("priorityNext")) ^ bool(finished))


def daily_review(client, root, now, fetch=_provider, batches=5):
    from datetime import timedelta
    from urllib.error import HTTPError
    from news_universe import official_target, private_research, pending_until, retry_time
    from registry_isin import OPENFIGI
    directory, listings, owners = private_inputs(root)
    prior, etag = _read_progress(client)
    if prior and (prior["generation"] > directory["generation"] or (
            prior["generation"] == directory["generation"] and prior["hash"] != directory["payloadHash"])):
        raise ValueError("review generation rollback")
    state = prior.get("state", {})
    if prior and prior["generation"] != directory["generation"]:
        # Carry queue order and service pauses, never re-label previous evidence.
        state = {k:v for k,v in state.items() if k in ("rotation","resumeAfter","lookupAfter","retrySizes","visits","priorityNext")}
    if pending_until(state.get("resumeAfter"), now):
        return "paused"
    day = now.date().isoformat()
    # Fetch only independently approved pages, in memory. An unavailable page
    # never becomes a negative listing decision.
    notices = {}
    issuer_pauses = {key:until for key,until in prior.get('issuerPauses',{}).items()
                     if key in ISSUER_PAGES and pending_until(until,now)}
    for company in directory["companies"]:
        spec = ISSUER_PAGES.get(company["id"])
        if (not spec or company['id'] in issuer_pauses or company["kind"] != "unlisted" or official_target(company)
                or company["name"] != spec[0] or company.get("country") not in (None,spec[1])):
            continue
        try:
            text = fetch(spec[2])
        except HTTPError as exc:
            if exc.code in (429, 503) or (exc.headers or {}).get("Retry-After"):
                issuer_pauses[company["id"]] = retry_time(exc, now, timedelta(hours=1)).isoformat()
                prior = {"schema":1,"publicPublication":False,"reviewRequired":True,
                         "generation":directory["generation"],"hash":directory["payloadHash"],
                         "checked":now.isoformat(),"state":state,"issuerPauses":dict(issuer_pauses)}
                etag = _save_progress(client,etag,prior)
            continue
        except (OSError,ValueError):
            continue
        notices[company["id"]] = dict(companyId=company["id"],url=spec[2],country=spec[1],
                                      checked=day,text=text)
    if not state:
        # Start with one private-company group, then alternate with listings.
        from itertools import zip_longest
        ids = [[c["id"] for c in directory["companies"] if c["kind"] == kind and not official_target(c)]
               for kind in ("unlisted","listed")]
        state = {"rotation":[key for pair in zip_longest(*ids) for key in pair if key]}
    pool = [c["id"] for c in directory["companies"] if not official_target(c)]
    result = "idle"
    for _ in range(batches):
        turn = dict(state, rotation=_review_turn(pool, state, now))
        following = private_research(directory,listings,turn,now,fetch,
                                     lambda jobs:fetch(OPENFIGI,jobs),
                                     notices=notices,filing_leis=owners)
        _checkpoint_turn(pool, state, following, now)
        if following == state and prior.get("issuerPauses", {}) == issuer_pauses:
            break
        snapshot = {"schema":1,"publicPublication":False,"reviewRequired":True,
                    "generation":directory["generation"],"hash":directory["payloadHash"],
                    "checked":now.isoformat(),"state":following,"issuerPauses":issuer_pauses}
        etag = _save_progress(client,etag,snapshot)
        state = following
        prior = snapshot
        result = "checkpoint verified" if not (issuer_pauses or state.get("lookupAfter")) else "partially deferred"
        if state.get("resumeAfter") or state.get("waitingUntil") or not state["rotation"]:
            if state.get("issue") or state.get("waitingUntil"):
                result = "deferred"
            break
    return result
