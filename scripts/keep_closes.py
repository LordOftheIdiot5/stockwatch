"""Keep every published end-of-day close.

The files data/*-closes-v1.json hold the latest session only, so each day's closes disappeared from the
site when the next day's came. This step copies them, once per listing and day, into
data/close-history/<source>/<month>.json. It is append-only: a kept close is never changed or removed.
If a source later sends another value for the same day, the first one stays and the new one is written
down under "changed". Closes are kept as published, not adjusted for splits or dividends. No Yahoo data.

    python scripts/keep_closes.py                 the current files in data/
    python scripts/keep_closes.py FOLDER          every closes file found below FOLDER, in name order
"""
from __future__ import annotations

import json
import sys
from datetime import date
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "data" / "close-history"
SOURCES = ("cboe-eod", "nordic", "euronext", "croatia", "us", "canada", "asia", "india", "marketstack")
COLUMNS = ["listingId", "open", "high", "low", "close"]


def number(value) -> bool:
    return type(value) in (int, float) and 0 < value <= 1e12


def valid(row) -> bool:
    try:
        ok = date.fromisoformat(row["date"]).isoformat() == row["date"]
    except (KeyError, TypeError, ValueError):
        return False
    return (ok and isinstance(row.get("listingId"), str) and isinstance(row.get("currency"), str) and number(row.get("close"))
            and all(row.get(k) is None or number(row[k]) for k in ("open", "high", "low")))


def dump(doc: dict) -> str:
    """One line per listing and per day of closes, so that a new day is a small change."""
    line = lambda value: json.dumps(value, ensure_ascii=False, separators=(",", ":"))  # noqa: E731
    head = [f' {line(k)}: {line(v)}' for k, v in doc.items() if k not in ("listings", "days")]
    table = lambda name: f' "{name}": {{\n' + ",\n".join(f"  {line(k)}: {line(v)}" for k, v in sorted(doc[name].items())) + "\n }"  # noqa: E731
    return "{\n" + ",\n".join([*head, table("listings"), table("days")]) + "\n}\n"


def keep(snapshot: dict, folder: Path) -> dict:
    """Add the closes of one published file to its monthly files."""
    count = {"added": 0, "changed": 0, "refused": 0}
    months: dict[str, list] = {}
    for row in [*snapshot.get("rows", []), *snapshot.get("retained", [])]:
        if valid(row):
            months.setdefault(row["date"][:7], []).append(row)
        else:
            count["refused"] += 1
    for month, rows in months.items():
        path = folder / f"{month}.json"
        if path.exists():
            doc = json.loads(path.read_text(encoding="utf-8"))  # unreadable: stop, never start over
        else:
            doc = {"schemaVersion": 1, "source": snapshot["source"], "sourceUrl": snapshot.get("sourceUrl"), "notice": "Every end-of-day close "
                   "as published for its date, not adjusted for splits or dividends. " + str(snapshot.get("notice", "")),
                   "month": month, "columns": COLUMNS, "changed": [], "listings": {}, "days": {}}
        before = dump(doc)
        kept = {(day, r[0]): r for day, values in doc["days"].items() for r in values}
        for row in rows:
            listing, day = row["listingId"], row["date"]
            identity = [row.get("mic"), row["currency"]]
            if doc["listings"].get(listing, identity) != identity:
                count["refused"] += 1  # same name, other market or currency: a person must look
                continue
            values = [listing, *(row.get(k) for k in COLUMNS[1:])]
            old = kept.get((day, listing))
            if old is None:
                doc["listings"][listing] = identity
                doc["days"].setdefault(day, []).append(values)
                doc["days"][day].sort(key=lambda r: r[0])
                kept[(day, listing)] = values
                count["added"] += 1
            elif old != values and [day, *values] not in doc["changed"]:
                doc["changed"].append([day, *values])
                count["changed"] += 1
        after = dump(doc)
        if after != before and doc["days"]:
            folder.mkdir(parents=True, exist_ok=True)
            path.write_text(after, encoding="utf-8", newline="\n")
    return count


def run(files, out: Path = OUT) -> tuple[dict, list]:
    total, failed = {}, []
    for path in files:
        source = path.name.removesuffix("-closes-v1.json")
        try:
            count = keep(json.loads(path.read_text(encoding="utf-8")), out / source)
        except (OSError, ValueError, KeyError, TypeError, AttributeError) as error:  # one file must not stop the others
            failed.append(f"{source}: {type(error).__name__}")
            continue
        for k, v in count.items():
            total.setdefault(source, dict.fromkeys(count, 0))[k] += v
    return total, failed


def main(argv) -> int:
    names = {f"{s}-closes-v1.json" for s in SOURCES}
    if argv:
        files = sorted(p for p in Path(argv[0]).rglob("*-closes-v1.json") if p.name in names)
    else:
        files = [ROOT / "data" / f"{s}-closes-v1.json" for s in SOURCES]
    total, failed = run(files)
    print("KEEP_CLOSES " + json.dumps({"sources": total, "failed": failed}), flush=True)
    return 1 if failed or any(c["refused"] for c in total.values()) else 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
