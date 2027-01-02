"""Private, offline investor research queue. No network, holdings, exports or scheduling.

Citations are operator-supplied research leads. A candidate names a research
subject. Its role is not evidence of a financial position or of reuse rights.
"""
from collections import Counter, defaultdict
from datetime import date, datetime
import re
import unicodedata
from urllib.parse import urlsplit, unquote


_IDENTITY = {"id", "name", "country"}
_PRIVATE = _IDENTITY | {"vehicle_candidates", "status", "collection_enabled"}
_CITATION = {"id", "candidate", "role", "date", "title", "url", "hold", "next"}
_ROLES = {"vehicle", "manager", "family", "fund", "owner", "ownership", "foundation",
          "management", "governance", "family_group", "historical", "unresolved"}


def _text(value, limit):
    return (isinstance(value, str) and 0 < len(value) <= limit
            and value.isprintable() and value == value.strip())


def _day(value):
    if not isinstance(value, str) or not re.fullmatch(r"[0-9]{4}-[0-9]{2}-[0-9]{2}", value):
        raise ValueError("Expected ISO calendar date")
    return date.fromisoformat(value)


def _document(value):
    """Require a plain HTTPS citation. Page fragments identify lines, not new documents."""
    if (not _text(value, 2048) or re.search(r"[\s\\]|%(?![0-9a-fA-F]{2})", value)
            or not unquote(value).isprintable() or "\\" in unquote(value)):
        raise ValueError("Unsafe citation")
    parsed = urlsplit(value)
    if (parsed.scheme != "https" or parsed.username is not None or parsed.port not in (443, None)
            or not parsed.hostname or not re.fullmatch(r"(?:[a-z0-9][a-z0-9-]*\.)+[a-z]{2,63}", parsed.hostname)
            or parsed.hostname.endswith((".internal", ".local", ".localhost"))
            or (parsed.query and not re.fullmatch(r"(?i:versionid)=[a-zA-Z0-9_.~%+=/-]{1,256}", parsed.query))
            or (parsed.fragment and not re.fullmatch(r"page=[1-9][0-9]{0,5}", parsed.fragment))):
        raise ValueError("Expected a public HTTPS research reference without credentials")
    return parsed.hostname, unquote(parsed.path or "/"), parsed.query


def _index(rows, private):
    if not isinstance(rows, list):
        raise ValueError("Expected a roster")
    result = {}
    for row in rows:
        if (not isinstance(row, dict) or row.keys() != (_PRIVATE if private else _IDENTITY)
                or not _text(row["id"], 10) or not re.fullmatch(r"INV[0-9]{3,7}", row["id"])
                or row["id"] in result or not _text(row["name"], 150)
                or not _text(row["country"], 2) or not re.fullmatch("[A-Z]{2}", row["country"])):
            raise ValueError("Invalid or duplicate investor identity")
        if private:
            candidates = row["vehicle_candidates"]
            if (row["status"] != "unverified" or row["collection_enabled"] is not False
                    or not isinstance(candidates, list) or not all(_text(v, 150) for v in candidates)
                    or len({unicodedata.normalize("NFKC", v).casefold() for v in candidates}) != len(candidates)):
                raise ValueError("Expected a disabled, unverified intake and distinct candidates")
        result[row["id"]] = row
    return result


def review(*, registry, roster, sidecar, as_of):
    """Return all private groups, including those with no candidates or evidence.

    Use the published roster solely to detect identity drift. A new private
    group may precede public listing. Neither input is modified.
    """
    cutoff = _day(as_of)
    for doc, key in ((registry, "version"), (roster, "schemaVersion"), (sidecar, "version")):
        if not isinstance(doc, dict) or type(doc.get(key)) is not int or doc[key] != 1:
            raise ValueError("Expected version 1")
    if (registry.keys() != {"version", "investors"} or sidecar.keys() != {"version", "evidence"}
            or not isinstance(sidecar["evidence"], list)):
        raise ValueError("Unexpected private input fields")
    rows = _index(registry["investors"], True)
    public = _index(roster.get("investors"), False)
    if any(k not in rows or any(rows[k][f] != p[f] for f in _IDENTITY) for k, p in public.items()):
        raise ValueError("Investor roster mismatch")

    grouped, seen = defaultdict(list), set()
    for item in sidecar["evidence"]:
        if (not isinstance(item, dict) or item.keys() != _CITATION
                or not _text(item["id"], 10) or item["id"] not in rows
                or not _text(item["role"], 24) or item["role"] not in _ROLES
                or not _text(item["title"], 100) or not _text(item["next"], 250)
                or (item["hold"] is not None and not _text(item["hold"], 250))):
            raise ValueError("Invalid research citation")
        key, candidate = item["id"], item["candidate"]
        if candidate is not None and candidate not in rows[key]["vehicle_candidates"]:
            raise ValueError("Candidate mismatch")
        if item["date"] is not None and _day(item["date"]) > cutoff:
            raise ValueError("Future evidence")
        source = key, candidate, _document(item["url"])
        if source in seen:
            raise ValueError("Duplicate research source")
        seen.add(source)
        grouped[key].append(dict(item))

    cases = []
    for key, row in sorted(rows.items()):
        evidence = grouped[key]
        candidates = list(row["vehicle_candidates"])
        holds, next_steps = [], []
        if key not in public:
            holds.append("not_in_public_roster")
            next_steps.append("Reconcile the new identity privately.")
        if not candidates:
            holds.append("no_vehicle")
            next_steps.append("Identify the exact legal entity in an official source.")
        if not evidence:
            holds.append("missing_source")
            next_steps.append("Locate a dated official disclosure.")
        if any(item["date"] is None for item in evidence):
            holds.append("undated")
            next_steps.append("Verify the disclosure date.")
        if any(item["candidate"] is None or item["role"] == "unresolved" for item in evidence):
            holds.append("unresolved_role")
            next_steps.append("Confirm the legal entity and role separately.")
        if any(item["hold"] for item in evidence):
            holds.append("source_hold")
        if evidence:
            holds.append("unknown_rights")
            next_steps.extend(item["next"] for item in evidence)
            next_steps.append("Check reuse permissions independently.")
        cases.append(dict(id=key, name=row["name"], country=row["country"], candidates=candidates,
                          evidence=evidence, holds=holds, next=list(dict.fromkeys(next_steps)),
                          rights="unknown", collectionEnabled=False, publicationEligible=False))
    counts = dict(groups=len(cases), withSources=sum(bool(c["evidence"]) for c in cases),
                  citations=len(seen), withoutVehicle=sum(not c["candidates"] for c in cases),
                  dated=sum(i["date"] is not None for i in sidecar["evidence"]))
    return dict(asOf=as_of, counts=counts, cases=cases, privateReviewOnly=True, publicationEligible=False)


# Normalized, private inputs only. The SEC reader omits owner identities and
# publication times, so its rows can never satisfy this contract on their own.
_TRADE_KEYS = {"transactionId", "holderId", "issuerId", "securityId", "securityTitle",
               "role", "form", "table", "code", "direction", "amendment", "status",
               "transactionDate", "publishedAt", "reportedShares", "filingUrl", "sourceRowKey"}
_RECEIPT_KEYS = {"transactionId", "filingUrl", "sourceRowKey"}
_PROOF_KEYS = {"record", "reviewed", "privateReviewAllowed", "validFrom", "validUntil"}
_SIDES = {("P", "A"): "buy", ("S", "D"): "sale"}


_PLACEHOLDER = re.compile(
    r"(?:^|[\W_])(?:n[./ -]?a|none|null|unknown|pending|tbd|missing|unspecified|unverified|"
    r"not[ _-]+(?:known|available|applicable|reported)|placeholder|dummy|unresolved)(?:$|[\W_])", re.I)


def _reference(value):
    return (_text(value, 120) and re.fullmatch(r"[A-Za-z0-9]+(?:[._:-][A-Za-z0-9]+)*", value)
            and not _PLACEHOLDER.search(value)
            and all(piece.strip("0") for piece in re.split(r"[._:-]", value)))


def _instant(value):
    if not _text(value, 20) or not re.fullmatch(r"[0-9]{4}-[0-9]{2}-[0-9]{2}T[0-9]{2}:[0-9]{2}:[0-9]{2}Z", value):
        raise ValueError("Expected a UTC timestamp")
    return datetime.fromisoformat(value)


def _locator(row):
    if not _reference(row.get("sourceRowKey")):
        raise ValueError("Missing row identifier")
    document = _document(row.get("filingUrl"))
    if document[1] == "/":
        raise ValueError("Missing filing path")
    return document, row["sourceRowKey"]


def _trade_hold(row, proofs, start, now):
    if row.keys() != _TRADE_KEYS or not all(_reference(row[k]) for k in
                                            ("holderId", "issuerId", "securityId")):
        return "identity"
    if (row["role"] != "direct_holder" or row["holderId"].casefold() == row["issuerId"].casefold()
            or any(re.search(r"(?:^|[._:-])INV[0-9]+(?:$|[._:-])", row[k], re.I)
                   for k in ("holderId", "issuerId"))
            or not _text(row["securityTitle"], 150) or _PLACEHOLDER.search(row["securityTitle"])
            or not any(ch.isalpha() for ch in row["securityTitle"])):
        return "holder_or_security"
    if (row["form"] != "4" or row["amendment"] is not False or row["status"] != "original"
            or row["table"] != "NONDERIV_TRANS"):
        return "not_original_nonderivative"
    if (not _text(row["code"], 1) or not _text(row["direction"], 1)
            or (row["code"], row["direction"]) not in _SIDES):
        return "not_explicit_buy_or_sale"
    quantity = row["reportedShares"]
    if (not _text(quantity, 40) or not re.fullmatch(r"(?:0|[1-9][0-9]*)(?:\.[0-9]+)?", quantity)
            or not any(c in "123456789" for c in quantity)):
        return "quantity"
    traded = _day(row["transactionDate"])
    published = _instant(row["publishedAt"])
    if traded > published.date() or published > now:
        return "chronology"
    if published <= start or (now - published).total_seconds() > 86400 or (now.date() - traded).days > 7:
        return "backfill_or_stale"
    if len(proofs) != 1:
        return "missing_or_ambiguous_proof"
    proof, = proofs
    if (proof.keys() != _PROOF_KEYS or proof["record"] != row
            or proof["record"]["amendment"] is not False or proof["reviewed"] is not True
            or proof["privateReviewAllowed"] is not True
            or not _instant(proof["validFrom"]) <= published <= now < _instant(proof["validUntil"])):
        return "proof_or_rights"
    return None


def review_disclosures(*, records, proofs, seen, since, as_of):
    """Classify offline, normalized Form 4 rows for private review only.

    Each independent review binds the complete original record and permission
    interval [validFrom, validUntil). The reviewer supplies one stable economic
    transactionId across mirrors, corrections and amendments. Only a direct
    legal holder qualifies. No inference from issuer matches or positions.
    Publication must be in (since, as_of], within 24 hours, and the trade
    within seven UTC calendar days. Pass the returned seen receipts back on
    replay. They include suppression keys for corrections, never holdings.
    A new disclosure never establishes a holder's first purchase.
    """
    start, now = _instant(since), _instant(as_of)
    if start >= now or not all(isinstance(items, list) for items in (records, proofs, seen)):
        raise ValueError("Invalid replay window or inputs")
    previous, locations, history = set(), set(), []
    for item in seen:
        if not isinstance(item, dict) or item.keys() != _RECEIPT_KEYS or not _reference(item["transactionId"]):
            raise ValueError("Invalid replay receipt")
        previous.add(item["transactionId"])
        locations.add(_locator(item))
        history.append(dict(item))

    bindings = defaultdict(list)
    for proof in proofs:
        record = proof.get("record") if isinstance(proof, dict) else None
        if not isinstance(record, dict) or not _reference(record.get("transactionId")):
            raise ValueError("Unbound review")
        bindings[record["transactionId"]].append(proof)

    # Preflight the full batch. A later correction or crossed locator must
    # suppress the original regardless of input order.
    grouped, owners, held = defaultdict(list), defaultdict(set), Counter()
    for row in records:
        correction = isinstance(row, dict) and (
            row.get("amendment") is True or row.get("form") == "4/A"
            or row.get("status") in ("correction", "withdrawn", "superseded"))
        if not isinstance(row, dict) or not _reference(row.get("transactionId")):
            if correction:
                raise ValueError("Correction without a valid transaction ID")
            held["transaction_id"] += 1
            continue
        key = row["transactionId"]
        grouped[key].append(row)
        try:
            location = _locator(row)
        except ValueError:
            if correction:
                raise ValueError("Correction without a valid replay locator")
            continue  # A malformed conflicting row must still block this key.
        owners[location].add(key)
        if correction:
            # Fence a later replay even if the amendment arrived first.
            if key not in previous or location not in locations:
                history.append({field: row[field] for field in sorted(_RECEIPT_KEYS)})
            previous.add(key)
            locations.add(location)

    candidates = []
    for key, group in sorted(grouped.items()):
        row = group[0]
        try:
            location = _locator(row)
            if (len(owners[location]) != 1 or any(other != row or other.get("amendment") is not False
                                                  for other in group[1:])):
                held["conflict"] += len(group)
                continue
            if key in previous or location in locations:
                held["replay_or_correction"] += len(group)
                continue
            reason = _trade_hold(row, bindings[key], start, now)
        except ValueError:
            reason = "invalid_date_or_reference"
        if reason:
            held[reason] += len(group)
            continue
        if len(group) > 1:
            held["duplicate"] += len(group) - 1
        history.append({field: row[field] for field in sorted(_RECEIPT_KEYS)})
        published = _instant(row["publishedAt"])
        candidates.append(dict(transactionId=key, holderId=row["holderId"], issuerId=row["issuerId"],
                               securityId=row["securityId"], side=_SIDES[row["code"], row["direction"]],
                               reportedShares=row["reportedShares"], transactionDate=row["transactionDate"],
                               publishedAt=row["publishedAt"], detectedAt=as_of,
                               detectionDelaySeconds=int((now - published).total_seconds()),
                               disclosureLagDays=(published.date() - _day(row["transactionDate"])).days))
    return dict(privateReviewOnly=True, publicationEligible=False, candidates=candidates,
                suppressed=dict(held), seen=history)


def position_timeline(*, observations, as_of):
    """Reconcile a complete, privately reviewed observation set, never infer executions.

    Shares are whole units. Votes use millionths of the total voting rights.
    Each source row has a stable observation id and consecutive revisions.
    A gap or change of basis breaks comparisons until the next usable pair.
    """
    today = _day(as_of)
    identity = ("investorId", "holderId", "role", "issuerId", "securityId", "shareClass")
    expected = set(identity) | {"observationId", "revision", "asOf", "published", "citation",
                                "shares", "votesPpm", "basis", "status", "reviewed", "expires"}
    revisions = defaultdict(dict)
    for row in observations:
        if not isinstance(row, dict) or row.keys() != expected:
            raise ValueError("Unexpected position fields")
        if (row["reviewed"] is not True or _day(row["expires"]) <= today
                or not _day(row["asOf"]) <= _day(row["published"]) <= today
                or row["role"] not in ("direct_holder", "reporting_entity", "fund")
                or not all(_reference(row[k]) for k in (*identity, "observationId"))
                or not re.fullmatch(r"INV[0-9]{3,}", row["investorId"])
                or not row["investorId"][3:].strip("0")
                or row["holderId"].casefold() == row["issuerId"].casefold()
                or any(re.search(r"(?:^|[._:-])INV[0-9]+(?:$|[._:-])", row[k], re.I)
                       for k in ("holderId", "issuerId", "securityId"))
                or row["status"] not in ("reported", "withdrawn")
                or row["basis"] not in ("ordinary", "split", "option_exercise", "unknown")
                or type(row["revision"]) is not int or not 1 <= row["revision"] <= 1000):
            raise ValueError("Invalid position evidence")
        for key, cap in (("shares", 10**18), ("votesPpm", 10**6)):
            value = row[key]
            if value is not None and (type(value) is not int or not 0 <= value <= cap):
                raise ValueError("Invalid position unit")
        if _document(row["citation"])[1] == "/":
            raise ValueError("Missing source document")
        versions = revisions[row["observationId"]]
        if versions.setdefault(row["revision"], row) != row:
            raise ValueError("Conflicting revision")

    groups = defaultdict(dict)
    for key, versions in sorted(revisions.items()):
        chain = [versions[n] for n in sorted(versions)]
        latest = chain[-1]
        if (len(chain) != latest["revision"]
                or any(r[k] != latest[k] for r in chain for k in (*identity, "asOf"))
                or any(a["published"] > b["published"] or a["status"] == "withdrawn"
                       for a, b in zip(chain, chain[1:]))):
            raise ValueError("Broken correction chain")
        by_day = groups[tuple(latest[k] for k in identity)]
        day = latest["asOf"]
        if day in by_day:
            raise ValueError("Ambiguous same-day observations")
        by_day[day] = dict(latest, lineage=[(r["revision"], r["published"], r["citation"]) for r in chain])

    timeline = []
    for _, days in sorted(groups.items()):
        prior = None
        for day, row in sorted(days.items()):
            comparable = (prior is not None and row["status"] == prior["status"] == "reported"
                          and row["basis"] == prior["basis"] == "ordinary")
            entry = dict(row, kind="position", previousObservation=None)
            if comparable:
                entry["previousObservation"] = prior["observationId"]
            for field in ("shares", "votesPpm"):
                if row["status"] == "withdrawn":
                    entry[field] = None
                entry[field+"Delta"] = (row[field] - prior[field] if comparable and
                                        None not in (row[field], prior[field]) else None)
            timeline.append(entry)
            prior = row
    return dict(privateReviewOnly=True, publicationEligible=False, positions=timeline)



def private_filing_history(*, rows, reviewed, as_of):
    """Offline comparison of original rows with independently verified evidence.

    reviewed is keyed by (accession, one-based source row). Each proof covers
    the entire normalized row, including the other managers and classification.
    Results are private, have no alert side effects and never aggregate filers.
    """
    import json

    def same_record(left, right):
        return (left == right and json.dumps(left, sort_keys=True, allow_nan=False)
                == json.dumps(right, sort_keys=True, allow_nan=False))

    def valid_subject(row):
        labels = (row["issuer"], row["security"], row["shareClass"])
        if not all(_reference(label) for label in labels):
            return False
        for label in labels:
            if re.search(r"(?:^|[._:-])(?:INV[0-9]+|other|all|aggregate|unclassified|mixed|combined|total)(?:$|[._:-])", label, re.I):
                return False
        return (labels[0].casefold() != labels[1].casefold()
                and re.fullmatch(r"[A-Za-z0-9]+(?:[.-][A-Za-z0-9]+)*", labels[2]))

    now = _instant(as_of)
    evidence, held, contexts = {}, set(), {}
    common = {"accession", "row", "form", "issuer", "security", "shareClass", "filers",
              "date", "filed", "quantity", "instrument", "amends"}
    kinds = {"4": {"code", "direction", "ownership"},
             "13F-HR": {"managers", "scope", "discretion", "units", "complete", "confidential"}}

    def accession(value):
        return (isinstance(value, str) and re.fullmatch(r"[0-9]{10}-[0-9]{2}-[0-9]{6}", value)
                and value[:10].strip("0") and value[-6:].strip("0"))

    def parties(values):
        if (not isinstance(values, list) or len(values) > 100
                or not all(isinstance(v, str) and re.fullmatch(r"[0-9]{10}", v)
                           and v.strip("0") for v in values) or len(set(values)) != len(values)):
            raise ValueError("Invalid reporting party set")
        return tuple(sorted(values))

    for row in rows:
        acc, n, form = row["accession"], row["row"], row["form"]
        if not accession(acc) or type(n) is not int or not 1 <= n <= 10**6:
            raise ValueError("Invalid filing locator")
        key = (acc, n)
        if row.get("amends") is not None:
            if not accession(row["amends"]):
                raise ValueError("Unresolved amendment")
            held.add(row["amends"])
            held.add(acc)
            continue
        if form.endswith("/A"):
            raise ValueError("Missing original accession")
        if form not in kinds:
            held.add(acc)
            continue
        if row.keys() != common | kinds[form]:
            raise ValueError("Incomplete filing row")
        filers = parties(row["filers"])
        moment, day = _instant(row["filed"]), _day(row["date"])
        proof = reviewed.get(key)
        if (not isinstance(proof, dict) or proof.keys() != {"reviewed", "retention", "privateReview", "record", "expires"}
                or proof.get("reviewed") is not True or proof.get("retention") is not True
                or proof.get("privateReview") is not True or not same_record(proof.get("record"), row)
                or not moment <= now < _instant(proof["expires"]) or day > moment.date()
                or not filers or not valid_subject(row)
                or type(row["quantity"]) is not int or not 0 < row["quantity"] <= 10**18):
            held.add(acc)
            continue
        context = (form, filers, moment, row["issuer"] if form == "4" else day)
        if contexts.setdefault(acc, context) != context or evidence.setdefault(key, row) != row:
            held.add(acc)
            continue
        if form == "4":
            if (row["instrument"] != "common_stock" or len(filers) < 2 or row["ownership"] not in ("D", "I")
                    or (row["code"], row["direction"]) not in (("P", "A"), ("S", "D"))):
                held.add(acc)
        else:
            others = parties(row["managers"])
            if (set(filers).intersection(others) or row["complete"] is not True
                    or row["confidential"] is not False or row["units"] != "SH"
                    or row["instrument"] not in ("common_stock", "put", "call")
                    or row["discretion"] not in ("SOLE", "DFND", "OTR")
                    or not _reference(row["scope"]) or day.strftime("%m-%d") not in ("03-31", "06-30", "09-30", "12-31")):
                held.add(acc)

    # Overlaps are ambiguous across accessions. One Form 4 can legitimately
    # contain multiple equal same-day executions distinguished only by row.
    by_subject = defaultdict(list)
    for key, row in sorted(evidence.items()):
        if row["instrument"] != "common_stock":
            continue
        subject = (row["form"], row["date"], row["issuer"], row["security"])
        group = set(row["filers"]).union(row.get("managers", []))
        for prior, reporters in by_subject[subject]:
            if (prior[0] != key[0] or row["form"] != "4") and group & reporters:
                held.update((prior[0], key[0]))
        by_subject[subject].append((key, group))

    joint, positions = [], defaultdict(dict)
    for (acc, n), row in sorted(evidence.items()):
        if acc in held or row["instrument"] != "common_stock":
            continue
        entry = {k: row[k] for k in ("accession", "row", "date", "filed", "issuer",
                                     "security", "shareClass", "quantity")}
        entry["filers"] = parties(row["filers"])
        if row["form"] == "4":
            entry.update(kind="joint_report", code=row["code"], ownership=row["ownership"])
            joint.append(entry)
            continue
        entry.update(managers=parties(row["managers"]), scope=row["scope"],
                     discretion=row["discretion"], units=row["units"])
        identity = tuple(entry[k] for k in ("filers", "managers", "issuer", "security",
                                            "shareClass", "scope", "discretion", "units"))
        period = _day(row["date"])
        positions[identity][period.year * 4 + period.month // 3] = entry

    changes = []
    for history in positions.values():
        for quarter, current in sorted(history.items()):
            previous = history.get(quarter - 1)
            if previous and current["filed"] > previous["filed"]:
                changes.append(dict(kind="reported_share_change", earlier=previous, later=current,
                                    difference=current["quantity"] - previous["quantity"]))
    return dict(joint=joint, comparisons=changes, held=sorted(held), alerts=[])



def monitoring_coverage(*, roster, mandates, receipts, rows, reviewed, as_of):
    """Reconcile reviewed routes with exact successful checks and filing evidence.

    Current means current for that reviewed channel alone. Every group is
    partial at best. No evidence here grants permission or triggers an alert.
    """
    now = _instant(as_of)
    rows = list(rows)
    history = private_filing_history(rows=rows, reviewed=reviewed, as_of=as_of)
    groups = _index(roster["investors"], False)
    if (type(roster.get("schemaVersion")) is not int or roster["schemaVersion"] != 1
            or not groups or any(not key[3:].strip("0") for key in groups)):
        raise ValueError("Invalid coverage roster")
    expected = {"id", "group", "role", "reporter", "issuer", "security", "shareClass",
                "source", "validFrom", "expires", "state", "reviewed"}
    lookup, channels, covered = {}, set(), defaultdict(list)
    for m in mandates:
        if (m.keys() != expected or m["group"] not in groups
                or not all(_reference(m[k]) for k in ("id","reporter","issuer","security","shareClass","source"))
                or any(re.search(r"(?:^|[._:-])(?:INV[0-9]+|aggregate|total|combined|all|mixed|other|unclassified)(?:$|[._:-])", m[k], re.I)
                       for k in ("reporter","issuer","security","shareClass","source"))
                or not re.fullmatch(r"[A-Za-z0-9]+(?:[.-][A-Za-z0-9]+)*", m["shareClass"])
                or m["role"] not in ("company", "holder", "manager")
                or m["state"] not in ("enabled", "held", "revoked", "paused")
                or len({m[k].casefold() for k in ("reporter","issuer","security")}) != 3 or m["id"] in lookup
                or _instant(m["validFrom"]) >= _instant(m["expires"])):
            raise ValueError("Invalid or duplicated monitoring scope")
        channel = tuple(m[k].casefold() for k in ("reporter","issuer","security","shareClass","source"))
        if channel in channels:
            raise ValueError("Overlapping reporting identity")
        channels.add(channel)
        lookup[m["id"]] = m

    latest, corrections, observed = {}, set(), {}
    for r in receipts:
        if (r.keys() != {"route","checkedAt","status","scope"} or r["route"] not in lookup
                or not isinstance(r["scope"], dict) or r["status"] not in ("checked","failed","paused","correction","incomplete")
                or _instant(r["checkedAt"]) > now):
            raise ValueError("Unexpected check")
        if r["scope"].get("reviewed") is not True and r["scope"].get("reviewed") is not False:
            raise ValueError("Unverified receipt type")
        if observed.setdefault((r["route"],r["checkedAt"]), r) != r:
            raise ValueError("Conflicting receipt")
        if r["status"] == "correction":
            corrections.add(r["route"])
        prior = latest.get(r["route"])
        if not prior or r["checkedAt"] > prior["checkedAt"]:
            latest[r["route"]] = r

    for key, m in sorted(lookup.items()):
        check = latest.get(key)
        status, action = "held", "verify_permission"
        if m["reviewed"] is True and m["validFrom"] <= as_of < m["expires"]:
            if m["state"] != "enabled":
                action = "resolve_" + m["state"]
            elif key in corrections:
                action = "review_correction"
            elif not check:
                status, action = "unverified", "verify_baseline"
            elif check["scope"] != m or check["scope"].get("reviewed") is not True or check["checkedAt"] < m["validFrom"]:
                action = "reconcile_scope"
            elif check["status"] != "checked":
                action = "review_" + check["status"]
            elif (now - _instant(check["checkedAt"])).total_seconds() >= 86400:
                action = "review_stale"
            else:
                status, action = "current", "monitor"
        elif as_of >= m["expires"]:
            action = "expired"

        # A match locates evidence for review, never assigns a joint row to an individual.
        references = set()
        if status == "current" and m["role"] in ("company", "manager"):
            portfolio = m["role"] == "manager"
            records = ([c["later"] for c in history["comparisons"] if c["earlier"]["filed"] >= m["validFrom"]]
                       if portfolio else history["joint"])
            for row in records:
                if (row["accession"] in history["held"] or row["filed"] > check["checkedAt"]
                        or row["filed"] < m["validFrom"] or m["source"] != "SEC"
                        or not all(m[k] == row[k] for k in ("issuer", "security", "shareClass"))):
                    continue
                if m["reporter"] in row["filers"] or (portfolio and m["reporter"] in row["managers"]):
                    references.add((row["accession"],row["row"]))
        # A working feed and valid evidence are independent. Surface a
        # filing hold even if the latest transport check succeeded.
        if status == "current" and m["source"] == "SEC":
            for row in rows:
                if row["accession"] not in history["held"]:
                    continue
                if not all(m[k] == row.get(k) for k in ("issuer", "security", "shareClass")):
                    continue
                if any(isinstance(row.get(k), list) and m["reporter"] in row[k]
                       for k in ("filers","managers")):
                    action = "review_held_filing"
                    break
        covered[m["group"]].append(dict(route=key, role=m["role"], status=status, action=action,
            expires=m["expires"], evidenceKind="portfolio" if m["role"]=="manager" else "joint" if m["role"]=="company" else "direct",
            reviewReferences=sorted(references)))

    result = []
    for group in sorted(groups):
        routes = covered[group]
        current = sum(item["status"] == "current" for item in routes)
        state = "partial" if current else "held" if any(r["status"] == "held" for r in routes) else "unverified"
        result.append(dict(group=group, status=state, current=current, configured=len(routes), routes=routes,
                           nextActions=sorted({r["action"] for r in routes}) or ["identify_source"]))
    result.sort(key=lambda row: (row["current"] > 0, row["group"]))
    return dict(asOf=as_of, groups=result, privateReviewOnly=True, alerts=[], publicationEligible=False)
