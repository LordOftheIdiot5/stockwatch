"""Publish generated data after other workflows push, without force-pushing.

Runs only inside a GitHub Actions checkout. Replays THIS job's changed data
files onto the latest remote main, re-merging the shared dataset catalog.
No API keys, personal records or credentials are stored here.
"""
from __future__ import annotations

import argparse
import hashlib
import os
import re
import json
import subprocess
import sys
import time
from datetime import datetime, timezone, timedelta
from pathlib import Path
from last_known import valid, valid_move

ROOT = Path(__file__).resolve().parents[1]
OFFICIAL = frozenset({
    "data/open-data.json",
    "data/free-research.json",
    "data/research-index.json",
    "data/registered-source-status.json",
    "data/entsoe-open.json",
    "data/entsoe-power-v1.json",
    "data/entsoe-europe-v1.json",
    "data/entsoe-outages-v1.json",
    "data/entsoe-prices-v1.json",
    "data/economic-feeds.json",
    "data/shipping-open.json",
    "data/shipping-ports.json",
    "data/shipping-connectivity.json",
    "data/instrument-directory.json",
    "data/research-coverage.json",
    "data/history-coverage.json",
})
CATALOG = "data/dataset-catalog.json"


def git(*args, check=True):
    return subprocess.run(["git", *args], cwd=ROOT, check=check,
                          capture_output=True, text=False)


# Only generated news data can cross from a later main into a queued scan.
N41 = "data/unlisted-news-latest-n41.json"
SEED = "data/unlisted-news-reviewed-n41.json"
INDEX = "data/news-universe/index.json"
LATEST = "data/news-universe/latest.json"
STORE = "data/news-store/index.json"
ARCHIVE = "data/news-archive.json"
SEEN = "data/seen.json"
COVERAGE = "data/listing-coverage-v1.json"
IDENTITIES = ("watchlist.json", SEED, "data/onboarding-registry.json",
              "data/company-directory-v1.json", "data/grid-listing-expansion-v1.json")
STATE = (N41, INDEX, LATEST, STORE, ARCHIVE, SEEN)
SHARD = re.compile(r"data/news-(?:universe|store)/20[0-9]{2}-(?:0[1-9]|1[0-2])[.]json")


def _scan_receipt():
    """Only the disposable hosted main scan shares this handoff across steps."""
    repo = "LordOftheIdiot5/stockwatch"
    if (os.getenv("GITHUB_ACTIONS") != "true" or os.getenv("GITHUB_JOB") != "scan"
            or os.getenv("GITHUB_REPOSITORY", "").lower() != repo.lower()
            or os.getenv("GITHUB_REF") != "refs/heads/main"
            or os.getenv("GITHUB_WORKFLOW_REF", "").lower() !=
                repo.lower() + "/.github/workflows/scan.yml@refs/heads/main"):
        return None
    run = os.environ["GITHUB_RUN_ID"]
    attempt = os.environ["GITHUB_RUN_ATTEMPT"]
    if (os.getenv("RUNNER_ENVIRONMENT") != "github-hosted" or not os.getenv("RUNNER_TEMP")
            or not re.fullmatch("[0-9]+", run) or not re.fullmatch("[0-9]+", attempt)
            or git("remote", "get-url", "origin").stdout.decode().strip().removesuffix(".git").lower()
                != "https://github.com/" + repo.lower()):
        raise ValueError("Untrusted scan checkout")
    return Path(os.environ["RUNNER_TEMP"]) / f"scan-news-{run}-{attempt}.json"


def _manifest(ref):
    paths = (*IDENTITIES, COVERAGE, *STATE, "data/news-store", "data/news-universe")
    raw = git("ls-tree", "-rz", ref, "--", *paths).stdout
    result = {}
    for line in raw.split(b"\0"):
        if not line:
            continue
        meta, name = line.decode().split("\t", 1)
        mode, kind, oid = meta.split()
        if (name not in paths and not SHARD.fullmatch(name) or mode != "100644" or kind != "blob"
                or name in result or not re.fullmatch("[0-9a-f]{40}", oid)):
            raise ValueError("Invalid news blob")
        result[name] = oid
    if not set((*STATE, *IDENTITIES, COVERAGE)) <= result.keys():
        raise ValueError("Missing news state")
    return result


def _document(raw):
    def unique(pairs):
        obj = dict(pairs)
        if len(obj) != len(pairs):
            raise ValueError("Duplicate news field")
        return obj
    return json.loads(raw, object_pairs_hook=unique)


def _time(raw):
    stamp = datetime.fromisoformat(raw)
    if stamp.tzinfo is None:
        raise ValueError("Undated news receipt")
    return stamp.astimezone(timezone.utc)


def _pair(read, now, *, allow_additions=False):
    from news_universe import universe
    from unlisted_news_n41 import news_identity
    from sources import _primary_roster

    n41, index = read(N41), read(INDEX)
    primary = index["primarySearch"]
    start, attempted, stamp = map(_time, (primary["at"], n41["attemptedAt"], index["generated"]))
    if (not start <= attempted <= now or not stamp <= now
            or attempted.replace(microsecond=0) > stamp
            or index["nextSearchQueue"] not in ("primary", "rotating", "unlisted")):
        raise ValueError("Inconsistent news receipts")
    watch = read("watchlist.json")
    scope, jobs = _primary_roster(watch["tickers"], watch.get("extraLocales", []), "",
                                  read("data/onboarding-registry.json"))
    seed = read(SEED)["companies"]
    aliases = {c["id"]: news_identity(c) for c in seed}
    rotating = {c["id"]: hashlib.sha256(json.dumps([c["name"], c["venue"]]).encode()).hexdigest()
                for c in universe(ROOT)}
    if (not scope or n41["schema"] != 1 or len(aliases) != len(seed)
            or not set(n41["coverage"]) <= set(aliases) or not isinstance(n41["items"], list)
            or any(r["identity"] != aliases[k] for k, r in n41["coverage"].items())
            or any(r["identity"] != rotating[k] for k, r in index["queries"].items())
            or index["listings"] != len(index["rotation"])):
        raise ValueError("Changed queue identity")
    for doc, ids in ((n41, set(aliases)), (index, set(rotating)),
                     (primary, {k for keys in jobs.values() for k in keys})):
        order = doc["rotation"]
        if (not isinstance(order, list) or len(order) != len(set(order)) or not set(order) <= ids
                or not allow_additions and set(order) != ids):
            raise ValueError("Invalid rotation")
    if set(n41["coverage"]) != set(n41["rotation"]):
        raise ValueError("Invalid unlisted coverage")
    provider = n41["provider"]
    for summary, size in ((provider, len(n41["rotation"])), (primary, len(primary["rotation"]))):
        if (any(type(summary[k]) is not int or summary[k] < 0 for k in ("attempted","deferred","succeeded"))
                or summary["succeeded"] > summary["attempted"] or summary["attempted"]+summary["deferred"] != size):
            raise ValueError("Invalid queue progress")
    failures = provider.get("failures", 0)
    if type(failures) is not int or not 0 <= failures <= 6:
        raise ValueError("Invalid throttle count")
    pause = max((_time(v) for v in (provider.get("resumeAfter"), index.get("webResumeAfter"))
                 if v is not None), default=None)
    return start, attempted, stamp, pause


def _archives(read, names, stamp, now):
    """Tie both archives to their indexes. An ID can legitimately recur across months."""
    from news_universe import LATEST_CAP, LATEST_DAYS
    latest, rolling = read(LATEST), read(ARCHIVE)
    if not stamp == _time(latest["generated"]) <= _time(rolling["generated"]) <= _time(read(STORE)["generated"]) <= now:
        raise ValueError("Archive generation mismatch")
    expected, ids, recent, stored = set(), {}, [], set()
    cutoff = (stamp - timedelta(days=LATEST_DAYS)).strftime("%Y-%m-%dT%H:%M:%SZ")
    active_months = {stamp.strftime("%Y-%m"), cutoff[:7]}
    for path in (INDEX, STORE):
        index = read(path)
        total = 0
        for part in sorted(index["months"], key=lambda part: part["month"]):
            name = path.removesuffix("index.json") + part["month"] + ".json"
            if not SHARD.fullmatch(name) or name not in names or name in expected:
                raise ValueError("Missing or invalid news month")
            expected.add(name)
            shard = read(name)
            rows = shard["items"]
            keys = {r["id"] for r in rows}
            if (shard["month"] != part["month"] or len(keys) != len(rows) or len(rows) != part["count"]
                    or any(not r["id"] or r["published"][:7] != part["month"] for r in rows)):
                raise ValueError("Incomplete news month")
            total += len(rows)
            ids[name] = keys
            if path == INDEX:
                if part["month"] in active_months:
                    recent.extend(r for r in rows if r["published"] >= cutoff)
            else:
                stored.update(keys)
        if total != index["total"]:
            raise ValueError("News archive total mismatch")
    recent.sort(key=lambda r:r["published"], reverse=True)
    if (expected != {n for n in names if SHARD.fullmatch(n)}
            or not {r["id"] for r in rolling["items"]} <= stored
            or latest["total"] != len(recent) or latest["days"] != LATEST_DAYS
            or [r["id"] for r in latest["items"]] != [r["id"] for r in recent[:LATEST_CAP]]):
        raise ValueError("Inconsistent news archive")
    return ids


def _local(path):
    return _document((ROOT / path).read_bytes())


def _continuity(previous, incoming):
    if any(not keys <= incoming.get(name, set()) for name, keys in previous.items()):
        raise ValueError("Lost monthly news history")


def _fingerprint(manifest):
    return hashlib.sha256(json.dumps(manifest, sort_keys=True).encode()).hexdigest()


def refresh_scan_news():
    """Adopt newer data only, before any providers. Never check out another revision."""
    receipt = _scan_receipt()
    if receipt is None:
        return
    from news_universe import _runner_pause_path
    base = _manifest("HEAD")
    git("diff", "--quiet", "HEAD", "--", *base)
    git("fetch", "--no-tags", "origin", "main")
    remote = _manifest("FETCH_HEAD")
    if any(base[p] != remote[p] for p in IDENTITIES) or base.keys() - remote.keys():
        raise ValueError("Scan inputs changed on main")
    now = datetime.now(timezone.utc)
    before = _pair(_local, now, allow_additions=True)
    changed = {}
    for path, oid in remote.items():
        if oid == base.get(path):
            continue
        dest = ROOT / path
        if (dest.is_symlink() or dest.resolve() != dest or path not in base and dest.exists()
                or int(git("cat-file", "-s", oid).stdout) > 96 * 1024 * 1024):
            raise ValueError("Unsafe scan data path or size")
        changed[path] = git("cat-file", "blob", oid).stdout

    def incoming(path):
        return _document(changed[path]) if path in changed else _local(path)

    if COVERAGE in changed:
        # Price observations and health counters change independently of names.
        def subjects(doc):
            return sorted((r["id"], r.get("name"), r.get("venue"), r.get("group"),
                           r.get("mic"), r.get("isin"), r.get("figi")) for r in doc["records"])
        if subjects(incoming(COVERAGE)) != subjects(_local(COVERAGE)):
            raise ValueError("Changed listing identity")
        del changed[COVERAGE]
    current = before
    if changed:
        current = _pair(incoming, now)
        if (not {N41, INDEX, LATEST, STORE, ARCHIVE} <= changed.keys()
                or not all(a > b for a, b in zip(current[:3], before[:3]))):
            raise ValueError("Partial or older news state")
        _continuity(_archives(_local, base, before[2], now), _archives(incoming, remote, current[2], now))
        seen = incoming(SEEN)
        if (not isinstance(seen, list) or len(seen) > 4000
                or not all(isinstance(key, str) and key.strip() for key in seen)
                or len(set(seen)) != len(seen)):
            raise ValueError("Invalid news history")
        for path, content in changed.items():
            (ROOT / path).write_bytes(content)
    # An earlier snapshot may have a longer Retry-After. The three existing
    # search stages all consult this same per-job deadline.
    marker = _runner_pause_path()
    prior = _time(_document(marker.read_bytes())["until"]) if marker.exists() else None
    pause = max((p for p in (prior, before[3], current[3]) if p and p > now), default=None)
    if pause:
        marker.write_text(json.dumps({"until": pause.isoformat()}), encoding="utf-8")
    receipt.write_text(json.dumps({"base": _fingerprint(remote), "start": now.isoformat(),
                                   "pause": pause.isoformat() if pause else None}), encoding="utf-8")


def _publication_guard(mode, changed):
    """Both optional queue steps must have completed during this scan."""
    receipt = _scan_receipt() if mode == "scan" else None
    if receipt is None:
        return None
    handoff = _document(receipt.read_bytes())
    now = datetime.now(timezone.utc)
    start, attempted, stamp, pause = _pair(_local, now)
    if (start < _time(handoff["start"]) or not {N41, INDEX, LATEST, STORE, ARCHIVE} <= set(changed)
            or handoff["pause"] and _time(handoff["pause"]) > attempted
               and (pause is None or pause < _time(handoff["pause"]))):
        raise ValueError("Incomplete news handoff or lost provider deadline")
    names = {p.relative_to(ROOT).as_posix() for folder in ("news-store","news-universe")
             for p in (ROOT / "data" / folder).glob("*.json")}
    return handoff["base"], _archives(_local, names, stamp, now)


def _guard_retry(guard):
    if guard is None:
        return
    fingerprint, ids = guard
    remote = _manifest("FETCH_HEAD")
    if _fingerprint(remote) != fingerprint:
        raise ValueError("News or identity changed on main during scan")
    for name, oid in remote.items():
        if SHARD.fullmatch(name):
            rows = _document(git("cat-file", "blob", oid).stdout)["items"]
            if not {r["id"] for r in rows} <= ids.get(name, set()):
                raise ValueError("Lost remote news history")


def read_catalog(raw):
    try:
        data = json.loads(raw)
        if isinstance(data, dict) and isinstance(data.get("datasets"), list):
            return data
    except (TypeError, ValueError):
        pass
    return {"datasets": []}


def merge_catalog(remote, generated, mode):
    """Keep the other producer's catalog entries when writing our own."""
    remote = read_catalog(remote)
    generated = read_catalog(generated)
    managed = (lambda path: path in OFFICIAL) if mode == "official" else (lambda path: path not in OFFICIAL)
    incoming = [entry for entry in generated["datasets"] if
                isinstance(entry, dict) and managed(entry.get("path"))]
    index = {entry.get("path") for entry in incoming}
    # Replace only records this run explicitly updated; retain all unrelated
    # remote rows, including scanner rows omitted from a partial snapshot.
    items = [entry for entry in remote["datasets"] if
             isinstance(entry, dict) and entry.get("path") not in index]
    remote["datasets"] = items + incoming
    remote["generated"] = datetime.now(timezone.utc).isoformat(timespec="seconds").replace("+00:00", "Z")
    return (json.dumps(remote, indent=2, ensure_ascii=False) + "\n").encode("utf-8")


def guarded_signals(incoming, previous, watchlist):
    """Reject malformed or destructive replacements of the existing published snapshot.

    Never restore a removed listing, substitute across identities, invent a date,
    or publish a saved row as a fresh signal. A failed check leaves main unchanged.
    """
    data=json.loads(incoming)
    old=json.loads(previous) if previous else {"companies":[]}
    expected=json.loads(watchlist)["tickers"]
    if not isinstance(data,dict) or not isinstance(data.get("companies"),list):
        raise ValueError("invalid scanner snapshot")
    def stamp(s):
        t=datetime.fromisoformat(s.replace("Z","+00:00"))
        if t.tzinfo is None:raise ValueError("missing scanner time zone")
        return t
    generated=stamp(data["generated"])
    if old.get("generated") and generated<stamp(old["generated"]):
        raise ValueError("scanner snapshot older than published data")
    rows=data["companies"]
    ids=[r["ticker"] for r in rows]
    expected_ids=[r["ticker"] for r in expected]
    if not expected_ids or len(ids)!=len(set(ids)) or set(ids)!=set(expected_ids):
        raise ValueError("incomplete or duplicate scanner listing coverage")
    today=generated.date().isoformat()
    prior={r["ticker"]:r for r in old.get("companies",[]) if isinstance(r,dict) and r.get("ticker")}
    for row in rows:
        p=prior.get(row["ticker"])
        if not p or not valid(p,today):continue
        # Only compare the identical listing. A security migration is handled
        # by the watchlist and identity policy, not by copying old quotes.
        if p.get("name")!=row.get("name") or any(row.get(k) and p.get(k)!=row[k] for k in ("isin","mic","currency")):continue
        if not valid(row,today) or row["date"]<p["date"]:
            raise ValueError("refusing loss or regression of saved observation: "+row["ticker"])
        if row["date"]==p["date"] and valid_move(p) and not valid_move(row):
            raise ValueError("refusing incomplete same-session replacement: "+row["ticker"])
    return incoming


def merge_unlisted_news(incoming, previous, registry):
    """Replay bounded eligible news against latest main, not the job's stale checkout."""
    from unlisted_news_n41 import candidate, DAYS, LIMIT, news_identity
    from news_quality import norm
    from email.utils import format_datetime
    new=json.loads(incoming)
    old=json.loads(previous) if previous else {"schema":1,"attemptedAt":None,"items":[],"coverage":{}}
    companies={c["id"]:c for c in json.loads(registry)["companies"]}
    if new.get("schema")!=1 or old.get("schema")!=1:
        raise ValueError("invalid unlisted news schema")
    def stamp(value):
        t=datetime.fromisoformat(value.replace("Z","+00:00"))
        if t.tzinfo is None:raise ValueError("missing news time zone")
        return t.astimezone(timezone.utc)
    now=stamp(new["attemptedAt"])
    older=old.get("attemptedAt") and stamp(old["attemptedAt"])>now
    if older:
        now=stamp(old["attemptedAt"])
    latest=old if older else new
    items=[]
    coverage={}
    for ident,company in companies.items():
        identity = news_identity(company)
        c = dict(latest.get("coverage", {}).get(ident, {}))
        if c.get("identity") != identity:
            # Never carry attempts, successes or HTTP errors between owners of an ID.
            c = {"identity": identity, "status": "queued", "freshNamedReferences": 0}
        # A newer runner can start from an older checkout. Recover the most
        # recent same-identity attempt and success, never its freshness claims.
        attempts, successes = [], []
        same_identity = latest.get("coverage", {}).get(ident, {}).get("identity") == identity
        for doc in ((latest, new if older else old) if same_identity else ()):
            prev = doc.get("coverage", {}).get(ident, {})
            if prev.get("identity") != identity:
                continue
            try:
                at = stamp(prev["lastAttempt"])
                if at > stamp(doc["attemptedAt"]):
                    continue
                outcome = prev.get("lastOutcome")
                if outcome not in ("named_references_observed", "no_usable_results_or_unconfirmed",
                                   "provider_http_error", "unconfirmed"):
                    continue
                attempts.append((at, prev["lastAttempt"], outcome))
                success_at = stamp(prev["lastSuccess"])
                if success_at < at or (success_at == at and outcome in (
                        "named_references_observed", "no_usable_results_or_unconfirmed")):
                    successes.append((success_at, prev["lastSuccess"]))
            except (KeyError, AttributeError, TypeError, ValueError, OverflowError):
                continue
        if attempts:
            _, c["lastAttempt"], c["lastOutcome"] = max(attempts, key=lambda a: a[0])
        if successes:
            c["lastSuccess"] = max(successes, key=lambda a: a[0])[1]
        eligible = []
        current_ids = set()
        for doc in (latest,new if older else old):
            receipt = doc.get("coverage", {}).get(ident, {})
            if "identity" in receipt or company.get("onboarding"):
                if receipt.get("identity") != identity:
                    continue
            for item in doc.get("items",[]):
                if item.get("company")!=ident or item.get("tier")!="named reference":
                    continue
                try:
                    date=stamp(item["date"])
                    if not now-timedelta(days=DAYS)<=date<=now:continue
                    raw={"title":item["title"],"url":item["url"],"publisher":item["publisher"],
                         "published":format_datetime(date)}
                    verified=candidate(company,raw,now)
                    if verified:
                        current = doc is latest and item.get("id") == verified["id"]
                        eligible.append((verified, current))
                        if current:
                            current_ids.add(verified["id"])
                except (KeyError,ValueError,TypeError,OverflowError):
                    continue
        seen_titles=set()
        seen_ids=set()
        survivors = []
        for row, current in sorted(eligible, key=lambda pair: pair[0]["date"], reverse=True):
            k=norm(row["title"])
            if not k or k in seen_titles or row["id"] in seen_ids:continue
            seen_titles.add(k);seen_ids.add(row["id"]);items.append(row)
            if current:
                survivors.append(row["id"])
            if len(seen_ids)>=LIMIT:break
        # A retained row from another runner never proves a current match,
        # even when it has the same article URL as a displaced new version.
        success = (c.get("status") == "named_references_observed"
                   and c.get("lastSuccess") == c.get("lastAttempt") == latest["attemptedAt"])
        claimed = c.get("freshNamedReferences")
        count = 0
        if success and type(claimed) is int and 0 < claimed <= LIMIT:
            if "freshReferenceIds" in c:
                ids = c["freshReferenceIds"]
                if (isinstance(ids, list) and len(ids) == claimed and all(isinstance(x, str) for x in ids)
                        and len(set(ids)) == claimed):
                    fresh = [key for key in survivors if key in ids]
                    c["freshReferenceIds"] = fresh
                    count = len(fresh)
            elif claimed <= len(survivors) == len(current_ids) == c.get("retainedReferences"):
                # Legacy counts are usable only when every original row survived.
                count = claimed
        if not count:
            c["freshReferenceIds"] = []
        c["freshNamedReferences"] = count
        c["retainedReferences"]=len(seen_ids)
        coverage[ident]=c
    result={**latest,"items":items,"coverage":coverage}
    # A stale overlapping scan cannot shorten a provider's active Retry-After.
    provider = dict(latest.get("provider", {}))
    for doc in (old, new):
        prior = doc.get("provider", {})
        try:
            until = stamp(prior["resumeAfter"])
            if until > now and (not provider.get("resumeAfter") or until > stamp(provider["resumeAfter"])):
                provider.update(resumeAfter=prior["resumeAfter"], pauseOrigin=prior.get("pauseOrigin", "unlisted"),
                                httpStatus=prior.get("httpStatus"))
            if until > now and type(prior.get("failures")) is int:
                provider["failures"] = max(provider.get("failures", 0), prior["failures"])
        except (KeyError, AttributeError, TypeError, ValueError, OverflowError):
            continue
    if provider:
        result["provider"] = provider
    return (json.dumps(result,ensure_ascii=False,indent=2)+"\n").encode("utf-8")


def publish(mode, retries=5):
    git("config", "user.name", "stockwatch")
    git("config", "user.email", "actions@github.com")
    git("add", "-A", "--", "data/")
    staged = git("diff", "--cached", "--name-only", "-z", "--", "data/").stdout
    changed = [x.decode("utf-8") for x in staged.split(b"\0") if x]
    guard = _publication_guard(mode, changed)
    if not changed:
        print("No generated data changes to publish.")
        return
    if any(not p.startswith("data/") or ".." in Path(p).parts for p in changed):
        raise ValueError("invalid_changed_path")
    snapshots = {p: (ROOT / p).read_bytes() if (ROOT / p).is_file() else None
                 for p in changed}
    previous_catalog = snapshots.get(CATALOG)
    for attempt in range(retries):
        git("fetch", "--no-tags", "origin", "main")
        _guard_retry(guard)
        # This is an ephemeral Actions checkout; snapshots above preserve only
        # files produced by this job while remote main is updated safely.
        git("reset", "--hard", "FETCH_HEAD")
        for path, content in snapshots.items():
            if path == CATALOG:
                continue
            dest = ROOT / path
            if path=="data/signals.json":
                if content is None:raise ValueError("refusing deletion of published scanner snapshot")
                guarded_signals(content,dest.read_bytes() if dest.is_file() else None,(ROOT/"watchlist.json").read_bytes())
            if path=="data/unlisted-news-latest-n41.json":
                if content is None:raise ValueError("refusing deletion of unlisted news")
                content=merge_unlisted_news(content,dest.read_bytes() if dest.is_file() else None,
                    (ROOT/"data/unlisted-news-reviewed-n41.json").read_bytes())
            if content is None:
                dest.unlink(missing_ok=True)
            else:
                dest.parent.mkdir(parents=True, exist_ok=True)
                dest.write_bytes(content)
        if previous_catalog is not None:
            dest = ROOT / CATALOG
            current = dest.read_bytes() if dest.is_file() else b"{}"
            dest.write_bytes(merge_catalog(current, previous_catalog, mode))
        git("add", "-A", "--", "data/")
        if git("diff", "--cached", "--quiet", check=False).returncode == 0:
            print("Generated data already up to date; no commit needed.")
            return
        git("commit", "-m", f"{mode}: source refresh")
        result = git("push", "origin", "HEAD:main", check=False)
        if result.returncode == 0:
            print(f"Published generated data (attempt {attempt + 1}).")
            return
        if attempt == retries - 1:
            raise RuntimeError("Non-fast-forward publication retries exhausted; data not published")
        print(f"Another workflow updated main; reapplying generated data (attempt {attempt + 2}).")
        time.sleep(2)
    raise RuntimeError("unreachable")


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--mode", required=True, choices=("scan", "official"))
    args = parser.parse_args()
    publish(args.mode)
