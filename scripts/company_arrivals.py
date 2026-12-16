"""When a company first entered the Stockwatch sync. Never date a historical
baseline or a link to an existing profile from the latest build time.
Initial receipts use the earliest retained registry commit with that admission.
"""
from datetime import datetime, timezone
from pathlib import Path
import json

RECEIPTS = Path(__file__).with_name("company-first-seen.json")


def read_receipts():
    return json.loads(RECEIPTS.read_text(encoding="utf-8"))


def record(receipts, previous, current, now=None):
    seen = dict(receipts)
    linked = {x["registry"] for x in current["links"]}
    prior = {x["id"] for x in previous["added"]}
    stamp = (now or datetime.now(timezone.utc)).astimezone(timezone.utc)
    for row in current["added"]:
        key = row["id"]
        if row["status"] != "enabled" or key in prior or key in linked:
            continue
        seen.setdefault(key, {"generation": row["admittedGeneration"],
                              "at": stamp.strftime("%Y-%m-%dT%H:%M:%SZ")})
    return seen


def published(receipts, snapshot, directory):
    linked = {x["registry"] for x in snapshot["links"]}
    admitted = {x["id"]: x["admittedGeneration"] for x in snapshot["added"]
                if x["status"] == "enabled" and x["id"] not in linked}
    dates = {}
    for company in directory["companies"]:
        members = company["members"]
        if len(members) != 1:
            continue
        key = members[0]
        receipt = receipts.get(key)
        if not receipt or key not in admitted or receipt["generation"] != admitted[key]:
            continue
        at = receipt["at"]
        if datetime.strptime(at, "%Y-%m-%dT%H:%M:%SZ").strftime("%Y-%m-%dT%H:%M:%SZ") != at:
            raise ValueError("invalid company sync date")
        dates[company["id"]] = at
    return dates
