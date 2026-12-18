"""Project Stockwatch's reviewed company coverage without changing price or map identities."""
import json
from pathlib import Path
from corporate_action_identity import selection_aliases

ROOT = Path(__file__).resolve().parents[1]


def read(path):
    return (ROOT / path).read_text(encoding="utf-8")


def configured_transitions(watch):
    """Activate only reviewed transitions whose successor is already in the watchlist."""
    config = json.loads(read("scripts/reviewed-corporate-actions.json"))
    if config["schema"] != 1:
        raise ValueError("unknown transition configuration")
    ids = {r["ticker"] for r in watch["tickers"]}
    return tuple(r for r in config["transitions"] if r["ticker"] in ids)


def coverage(snapshot, watch, profiles, *, reviewed_transitions=None):
    if reviewed_transitions is None:
        reviewed_transitions = configured_transitions(watch)
    records = [r for file in ("listing-coverage-v1", "grid-listing-expansion-v1")
               for r in json.loads(read(f"data/{file}.json"))["records"]]
    groups = json.loads(read("scripts/reviewed-share-classes.json"))
    return reconcile(snapshot, watch["tickers"], profiles["companies"], records, groups, reviewed_transitions=reviewed_transitions)


def reconcile(snapshot, tickers, profiles, records, groups, *, reviewed_transitions=()):
    """Use exact, reviewed links only. Count active companies once across listing classes."""
    names = {r["id"]: r["name"] for r in records}
    if len(names) != len(records) or len(names) != snapshot["baseline"]["count"]:
        raise ValueError("baseline inventory mismatch")
    aliases = {}
    anchors = set()
    for group in groups:
        anchor, alias = group["anchor"], group["alias"]
        if (anchor == alias or anchor in aliases or alias in aliases or alias in anchors
                or [names[anchor], names[alias]] != group["names"]):
            raise ValueError("review share class links")
        aliases[alias] = anchor
        anchors.add(anchor)

    # Explicit review input only; never infer a transition from ticker similarity.
    reviewed_transitions = tuple(reviewed_transitions)
    transitions = selection_aliases(reviewed_transitions, [r["ticker"] for r in tickers])
    successors = {new: old for old, new in transitions.items()}
    if (len(successors) != len(transitions)
            or any(old not in names or old in aliases or old in anchors
                   or new in names for old, new in transitions.items())):
        raise ValueError("invalid baseline transition")
    watch_by_id = {r["ticker"]: r for r in tickers}
    for row in reviewed_transitions:
        current = watch_by_id[row["ticker"]]
        if current.get("onboarding") or any(current.get(k) != row[k] for k in
                ("isin", "previousTicker", "previousIsin", "effectiveDate",
                 "historyPolicy", "corporateActionSource")):
            raise ValueError("transition evidence mismatch")

    active = {a["id"]: a["kind"] for a in snapshot["added"] if a["status"] == "enabled"}
    if len(active) != sum(a["status"] == "enabled" for a in snapshot["added"]):
        raise ValueError("duplicate admission")
    links = {r["registry"]: r["existing"] for r in snapshot["links"]}
    if len(links) != len(snapshot["links"]) or not links.keys() <= active.keys():
        raise ValueError("ambiguous admission link")
    listed = set(names) - aliases.keys()
    unlisted = set()
    resolved = set()
    for kind, rows, field, pool in (("listed", tickers, "ticker", listed),
                                    ("unlisted", profiles, "id", unlisted)):
        seen = set()
        for item in rows:
            key, admission = item[field], item.get("onboarding")
            if not key or key in seen:
                raise ValueError("duplicate directory key")
            seen.add(key)
            if admission:
                if active.get(admission) != kind or admission in resolved or admission in links:
                    raise ValueError("unresolved directory member")
                resolved.add(admission)
                if kind == "listed" and key in names:
                    raise ValueError("listing already in baseline")
                pool.add(admission)
            elif kind == "unlisted":
                pool.add(key)
            elif key not in names and key not in successors:
                raise ValueError("unknown baseline ticker")
        for admission, existing in links.items():
            if active[admission] == kind:
                if existing not in seen:
                    raise ValueError("missing linked company")
                resolved.add(admission)
    if resolved != active.keys():
        raise ValueError("incomplete admission coverage")
    return {"schema": 1, "generation": snapshot["generation"], "listed": len(listed),
            "unlisted": len(unlisted), "total": len(listed) + len(unlisted)}
