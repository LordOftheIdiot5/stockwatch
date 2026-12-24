"""Bring companies added in the onboarding admin onto the website.

The admin (stocks-admin.nordl.dev) writes to D1 and publishes the public registry at
/api/registry. The site and its jobs read watchlist.json (listed) and
data/unlisted-news-reviewed-n41.json (unlisted), so this script copies enabled registry
companies into those two files. It only ever adds, updates or removes rows it created
itself (marked with "onboarding": <registry id>); hand-curated rows are never touched,
and a company that already exists there (same ticker, ISIN or name) is linked, not copied.

Usage: python scripts/sync_onboarding_registry.py [--registry FILE] [--commit]
"""
import argparse
import json
import re
import subprocess
import sys
import unicodedata
import urllib.error
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
REGISTRY_URL = "https://stockwatch-research-api.gauchovidar.workers.dev/api/registry"
WATCHLIST = ROOT / "watchlist.json"
UNLISTED = ROOT / "data/unlisted-news-reviewed-n41.json"
SNAPSHOT = ROOT / "data/onboarding-registry.json"

# MIC -> (price-ticker suffix used by the scanner, exchange label used on the site).
# A MIC without a suffix still gets a row (identity, news, filings); its price stays
# "unavailable" until a price source for that venue is approved.
VENUES = {
    "XOSL": (".OL", "Oslo"), "XOAS": (".OL", "Oslo"), "MERK": (".OL", "Oslo"),
    "XSTO": (".ST", "Stockholm"), "FNSE": (".ST", "Stockholm"), "SSME": (".ST", "Stockholm"),
    "XCSE": (".CO", "Copenhagen"), "FNDK": (".CO", "Copenhagen"),
    "XHEL": (".HE", "Helsinki"), "FNFI": (".HE", "Helsinki"),
    "XETR": (".DE", "XETRA"), "XPAR": (".PA", "Paris"), "XMIL": (".MI", "Milan"),
    "XWBO": (".VI", "Vienna"), "XBRU": (".BR", "Brussels"), "XMAD": (".MC", "MCE"),
    "XAMS": (".AS", "Amsterdam"), "XDUB": (".IR", "Dublin"), "XHKG": (".HK", "HKSE"),
    "XSWX": (".SW", "SIX Swiss"), "XLON": (".L", "London"), "XNAS": ("", "Nasdaq US"), "XNYS": ("", "NYSE"),
    "XPRA": (".PR", "Prague"), "XKRX": (".KS", "Korea"), "XTAI": (".TW", "Taiwan"), "XNSE": (".NS", "NSE India"),
    "XSHG": (".SS", "Shanghai"),
    "NOTC": (None, "Euronext NOTC"), "XNGM": (None, "Nordic Growth Market"),
}
LEGAL = {"ASA", "AS", "AB", "PUBL", "PLC", "INC", "LTD", "LIMITED", "AG", "SE", "OYJ", "ABP", "NV", "SA",
         "SPA", "CORP", "CORPORATION", "CO", "COMPANY", "HOLDING", "HOLDINGS", "GROUP", "GMBH", "KGAA", "BV", "LLC"}
# Extra company forms stripped only when matching unlisted cards (not part of the worker's nameKey).
CARD_LEGAL = LEGAL | {"SAS", "SASU", "SARL", "SRL", "SL", "SLU", "SF", "HF", "KF", "IKS", "OY", "APS", "KG", "PTE", "PTY"}


def name_key(name, legal=LEGAL):
    """Same rule as worker/onboarding/identity.js nameKey (with the default suffix list)."""
    ascii_ = unicodedata.normalize("NFKD", str(name or "")).encode("ascii", "ignore").decode()
    words = re.sub(r"[^A-Z0-9]+", " ", ascii_.upper().replace("&", " AND ")).split()
    while len(words) > 1 and words[-1] in legal:
        words.pop()
    return " ".join(words)


def short_name(name):
    words = str(name).split()
    while len(words) > 1 and words[-1].upper().strip(".()") in CARD_LEGAL | {"(PUBL)"}:
        words.pop()
    return " ".join(words)


def card_key(name):
    """Name key for matching unlisted cards. Dots are dropped first so dotted company forms
    ("B.V.", "N.V.", "S.p.A.") are stripped like their undotted spelling. Card matching only:
    the worker's nameKey (duplicate checks) is unchanged."""
    return name_key(str(name or "").replace(".", ""), CARD_LEGAL)


def same_name(alias, key):
    """Exact name key, or a curated alias of 2+ words that appears whole inside the registry
    name ("Swedish Implant Technology" in "SIT Swedish Implant Technology AB")."""
    a = card_key(alias)
    return a == key or (len(a.split()) >= 2 and f" {a} " in f" {key} ")


def same_card(card, key):
    """A curated card matches by one of its aliases, or exactly by its id ("monumental" for
    "Monumental B.V." when every alias is a longer phrase)."""
    return card_key(card["id"].replace("-", " ")) == key or any(same_name(a, key) for a in card.get("aliases", []))


def symbol_key(s):
    return re.sub(r"[^A-Z0-9]", "", str(s or "").upper())


def slug(name):
    return re.sub(r"[^a-z0-9]+", "-", name_key(name).lower()).strip("-")[:40] or "company"


def fetch_registry(source=None):
    if source:
        doc = json.loads(Path(source).read_text(encoding="utf-8"))
    else:
        req = urllib.request.Request(REGISTRY_URL, headers={"User-Agent": "stockwatch-onboarding-sync/1"})
        with urllib.request.urlopen(req, timeout=30) as r:
            doc = json.loads(r.read().decode("utf-8"))
    payload = doc.get("payload") if isinstance(doc, dict) else None
    if not isinstance(payload, dict) or payload.get("schema") != "stockwatch-company-registry/v1":
        raise ValueError("unexpected registry shape")
    if not isinstance(payload.get("added"), list) or not isinstance(payload.get("generation"), int):
        raise ValueError("unexpected registry fields")
    return doc


def listed_row(c):
    suffix, label = VENUES.get(c["mic"], (None, c["mic"]))
    base = re.sub(r"[ _]+", "-", c["symbol"])
    return {"ticker": base + (suffix if suffix is not None else "." + c["mic"]), "name": short_name(c["name"]), "sector": c["sector"],
            "exchange": label, "mic": c["mic"], "isin": c["isin"], "onboarding": c["id"],
            **({} if suffix is not None else {"priceSource": "not yet approved for this venue"})}


def sync(doc, watch, unlisted):
    """Returns (watch, unlisted, report). Pure: no I/O."""
    added = [c for c in doc["payload"]["added"] if c.get("status") == "enabled"]
    live = {c["id"] for c in added}
    report = {"generation": doc["payload"]["generation"], "added": [], "linked": [], "removed": [], "updated": []}

    tickers = watch["tickers"]
    keep = []
    for row in tickers:
        if row.get("onboarding") and row["onboarding"] not in live:
            report["removed"].append(row["ticker"])
            continue
        keep.append(row)
    tickers = keep
    for c in (c for c in added if c["kind"] == "listed"):
        mine = next((r for r in tickers if r.get("onboarding") == c["id"]), None)
        want = listed_row(c)
        if mine:
            if any(mine.get(k) != v for k, v in want.items()):
                mine.update(want)
                report["updated"].append(want["ticker"])
            continue
        same = next((r for r in tickers if r["ticker"] == want["ticker"] or (c.get("isin") and r.get("isin") == c["isin"])
                     or (r.get("mic") == c["mic"] and symbol_key(r["ticker"].split(".")[0]) == symbol_key(c["symbol"]))
                     or name_key(r["name"]) == name_key(c["name"])), None)
        if same:
            report["linked"].append({"registry": c["id"], "existing": same["ticker"]})
            continue
        tickers.append(want)
        report["added"].append(want["ticker"])
    watch = {**watch, "tickers": tickers}

    companies = [x for x in unlisted["companies"] if not (x.get("onboarding") and x["onboarding"] not in live)]
    report["removed"] += [x["id"] for x in unlisted["companies"] if x not in companies]
    for c in (c for c in added if c["kind"] == "unlisted"):
        key = card_key(c["name"])
        same = next((x for x in companies if not x.get("onboarding") and same_card(x, key)), None)
        if same:
            # A curated card exists: link to it, and drop any card an earlier sync made for this company.
            own = [x for x in companies if x.get("onboarding") == c["id"]]
            companies = [x for x in companies if x not in own]
            report["removed"] += [x["id"] for x in own]
            report["linked"].append({"registry": c["id"], "existing": same["id"]})
            continue
        if any(x.get("onboarding") == c["id"] for x in companies):
            continue
        ident = slug(c["name"])
        while any(x["id"] == ident for x in companies):
            ident += "-x"
        row = {"id": ident, "aliases": list(dict.fromkeys([short_name(c["name"]), c["name"]])), "onboarding": c["id"],
               "name": short_name(c["name"]), "country": c.get("country"), "sector": c["sector"]}
        companies.append(row)
        report["added"].append(ident)
    unlisted = {**unlisted, "companies": companies}
    return watch, unlisted, report


def write_json(path, data, indent=2):
    path.write_text(json.dumps(data, ensure_ascii=False, indent=indent) + "\n", encoding="utf-8", newline="\n")


def check_revision(payload, watch):
    """Check the exact signed public fields, without replacing curated rows."""
    expected = {'EIOF.OL', 'ELLOS.ST'}
    actual = [{**{k:row.get(k) for k in ('name','mic','sector','isin')}, 'id':row['ticker']}
              for row in watch['tickers'] if row['ticker'] in expected]
    rows = payload.get('listingRevision', {}).get('rows', [])
    if (len(rows)!=len(expected) or {x['id'] for x in rows}!=expected
            or sorted(rows,key=lambda x:x['id'])!=sorted(actual,key=lambda x:x['id'])):
        raise ValueError('signed listing revision required')


def verify(doc, prior):
    proc = subprocess.run(['node', str(ROOT/'scripts/verify_onboarding_registry.mjs')],
                          input=json.dumps(dict(doc=doc,prior=prior)), text=True,
                          capture_output=True, check=True, timeout=30)
    return json.loads(proc.stdout)


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--registry", help="read the registry from a file instead of the live API")
    ap.add_argument("--commit", action="store_true", help="commit and push changed files (CI)")
    a = ap.parse_args(argv)
    try:
        doc = fetch_registry(a.registry)
    except (urllib.error.URLError, TimeoutError):
        # An outage can only retain a previously verified revision.
        doc = None
    except (ValueError, OSError):
        print("Invalid registry input. Keeping the previous directory.", file=sys.stderr)
        return 1
    watch = json.loads(WATCHLIST.read_text(encoding="utf-8"))
    try:
        old_snapshot = json.loads(SNAPSHOT.read_text(encoding="utf-8"))
        offline = doc is None
        if offline:
            proof = old_snapshot["proof"]
            fields = {k: old_snapshot[k] for k in ("generation","added","baseline","listingRevision")}
            doc = {"payload": {**proof["fields"], **fields}, "signature": proof["signature"]}
        receipt = verify(doc, old_snapshot)
        check_revision(doc["payload"], watch)
        if offline:
            if receipt != {k:old_snapshot[k] for k in ("generation","payloadHash","kid")}:
                raise ValueError("invalid retained proof")
            print(json.dumps({"skipped":"registry unavailable, retained verified directory"}))
            return 0
    except (KeyError, ValueError, TypeError, OSError, subprocess.SubprocessError):
        print("Registry or listing revision not verified. No directory changes.", file=sys.stderr)
        return 1
    unlisted = json.loads(UNLISTED.read_text(encoding="utf-8"))
    new_watch, new_unlisted, report = sync(doc, watch, unlisted)
    # Preserve a re-verifiable proof, including every signed payload field.
    extra = {k:v for k,v in doc["payload"].items() if k not in ("generation","added","baseline","listingRevision")}
    snapshot = {"schema": 1, "source": REGISTRY_URL, "signed": True,
                "payloadHash": receipt["payloadHash"], "kid": receipt["kid"],
                "proof": {"fields":extra,"signature":doc["signature"]},
                "listingRevision":doc["payload"]["listingRevision"],
                "generation": report["generation"], "added": doc["payload"]["added"],
                "links": report["linked"], "baseline": doc["payload"].get("baseline")}
    from company_coverage import coverage
    from company_directory import project
    from company_arrivals import read_receipts, record, RECEIPTS
    # No partial snapshot when the listing projection fails.
    try:
        snapshot["companyCoverage"] = coverage(snapshot, new_watch, new_unlisted)
        directory = project(snapshot, new_watch, new_unlisted)
        prior_dates = read_receipts()
        dates = record(prior_dates, old_snapshot, snapshot)
    except (ValueError, OSError, TypeError, KeyError) as error:
        print(f"Company coverage needs review ({type(error).__name__})", file=sys.stderr)
        return 1
    changed = []
    if dates != prior_dates:
        write_json(RECEIPTS, dates)
        changed.append("scripts/company-first-seen.json")
    output = SNAPSHOT.with_name("company-directory-v1.json")
    if not output.exists() or directory != json.loads(output.read_text(encoding="utf-8")):
        write_json(output, directory)
        changed.append("data/company-directory-v1.json")
    if new_watch != watch:
        write_json(WATCHLIST, new_watch); changed.append("watchlist.json")
    if new_unlisted != unlisted:
        write_json(UNLISTED, new_unlisted); changed.append("data/unlisted-news-reviewed-n41.json")
    if snapshot != old_snapshot:
        write_json(SNAPSHOT, snapshot); changed.append("data/onboarding-registry.json")
    print(json.dumps({**report, "changed": changed}, ensure_ascii=False))
    if a.commit and changed:
        run = lambda *c: subprocess.run(["git", *c], cwd=ROOT, check=True)
        run("config", "user.name", "stockwatch")
        run("config", "user.email", "actions@github.com")
        run("add", "--", *changed)
        run("commit", "-m", f"onboarding: sync registry generation {report['generation']}")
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
