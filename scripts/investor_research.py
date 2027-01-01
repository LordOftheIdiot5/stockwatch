"""Private, offline investor research queue. No network, holdings, exports or scheduling.

Citations are operator-supplied research leads. A candidate names a research
subject. Its role is not evidence of a financial position or of reuse rights.
"""
from collections import defaultdict
from datetime import date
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
