"""Build public Pages artifact only from reviewed paths. No network or source collection."""
import argparse
import hashlib
import json
import re
import shutil
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
MANIFEST = Path(__file__).with_name("public-pages-manifest-v122.json")

# Only an explicitly requested local build may add either of these files.
REVIEW_ROUTES = [
    ["company-equinor.html", "ref:XOSL:EQNR"],
    ["company-1x.html", "unlisted:1x"],
]


def unique_keys(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise ValueError("Duplicate JSON field")
        result[key] = value
    return result


def reviewed(rows, **expected):
    """Select by identity first so a conflicting duplicate also fails review."""
    matches = [row for row in rows if row["id"] == expected["id"]]
    if len(matches) != 1 or any(matches[0].get(k) != v for k, v in expected.items()):
        raise ValueError("Missing or conflicting company evidence")
    return matches[0]


def company_candidates(out):
    # This two-page editorial review is bound to the exact public source snapshots.
    # Recheck the copy and permissions before accepting any new input revision.
    def snapshot(filename, digest):
        text = (out / "data" / filename).read_text(encoding="utf-8")
        if hashlib.sha256(text.encode("utf-8")).hexdigest() != digest:
            raise ValueError("Unreviewed company input: " + filename)
        return json.loads(text, object_pairs_hook=unique_keys)

    directory = snapshot("company-directory-v1.json",
                         "ec45852584b4208d673fddb81d2f756992aebc8eb5a130a6e22a3e2fba15b49b")
    graph = snapshot("company-relationships.json",
                     "3a845d92c592be642bbd7528c424f94f7c16217c9b8dc2815ac42365b7f30f67")
    cards = snapshot("unlisted-news-reviewed-n41.json",
                     "73ac43b9278d8219ef9251cb9a4da48cfe224214045b437724be5fed4f5b3c18")
    (eq_path, eq_id), (robot_path, robot_id) = REVIEW_ROUTES
    eq = reviewed(directory["companies"], id=eq_id, name="Equinor", kind="listed",
                  listingIds=[eq_id], mic="XOSL", isin="NO0010096985")
    robot = reviewed(directory["companies"], id=robot_id, name="1X Technologies",
                     kind="unlisted", listingIds=[])
    reviewed(graph["entities"], id="equinor", name=eq["name"], listingId=eq_id)
    reviewed(graph["entities"], id="orsted", name="Ørsted")
    stake = reviewed(graph["relationships"], id="equinor-to-orsted-2024-12-23",
                     **{"from": "equinor", "to": "orsted"}, status="historical_holding",
                     ownershipPercent=10, eventOn="2024-12-23", disclosedOn="2024-12-23",
                     evidenceStatus="issuer_disclosed")
    activity = reviewed(cards["companies"], id="1x")["activityEvidence"]
    if activity["name"] != robot["name"] or activity["date"] != "2024-08-30":
        raise ValueError("Conflicting 1X evidence")

    return {
        eq_path: review_html(eq_path, eq, "Listed · Oslo (XOSL) · ISIN NO0010096985",
                             stake["disclosedOn"], stake["sourceUrl"], "Equinor completed its Ørsted investment",
                             "Equinor reported holding 10% of Ørsted’s share capital on that date.",
                             "This historical disclosure does not establish present ownership or voting rights."),
        robot_path: review_html(robot_path, robot, "Unlisted · Humanoid robotics",
                                activity["date"], activity["url"], "1X introduced NEO Beta",
                                "1X Technologies announced a prototype humanoid robot designed for use in the home.",
                                "The announcement does not establish current availability, pricing or deliveries."),
    }


def review_html(path, company, identity, date, source, headline, fact, limit):
    from html import escape
    from urllib.parse import quote

    name = escape(company["name"])
    profile = "company-preview.html?id=" + quote(company["id"], safe="")
    if company["profile"] != profile:
        raise ValueError("Conflicting profile destination")
    return f"""<!doctype html>
<html lang="en"><head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<meta name="robots" content="noindex, nofollow">
<title>{name} | Stockwatch</title>
<link rel="canonical" href="https://stocks.nordl.dev/{path}">
<style>
* {{box-sizing:border-box}}
body {{margin:0;background:#f3f6f7;color:#152e38;font:1rem/1.6 system-ui,sans-serif}}
main {{max-width:48rem;margin:auto;padding:clamp(1.25rem,5vw,3rem)}}
header {{display:flex;flex-wrap:wrap;justify-content:space-between;gap:.5rem;border-bottom:1px solid #b9cdcf;padding-bottom:1rem}}
h1,h2 {{line-height:1.15;text-wrap:balance}}
h1 {{font-size:clamp(2rem,7vw,3.8rem);letter-spacing:-.04em;margin:2.5rem 0 .4rem}}
article {{margin:2rem 0 1rem;background:white;border-top:4px solid #08786d;padding:clamp(1rem,4vw,2rem)}}
time,header {{font-weight:650;color:#38565e}}
a {{display:inline-block;color:#075e57;text-underline-offset:.2em;padding:.6rem 0;min-height:44px}}
a:focus-visible {{outline:3px solid #075e57;outline-offset:3px}}
</style></head>
<body><main>
<header><strong>Nordl Stockwatch</strong><span>Offline review</span></header>
<h1>{name}</h1>
<p>{identity}</p>
<article>
<time datetime="{date}">{date}</time>
<h2>{headline}</h2>
<p>{fact}</p>
<p>{limit}</p>
<a href="{escape(source)}">Read the {name} announcement</a>
</article>
<a href="{profile}">Explore the {name} profile</a>
</main></body></html>
"""


def build(root, out, manifest, *, review_companies=False):
    root, out = Path(root).resolve(), Path(out).resolve()
    if out == root or root in out.parents or out in root.parents:
        raise ValueError("Output must be an isolated directory outside checkout")
    if out.exists():
        raise ValueError("Output must not already exist")
    paths = set(manifest["files"])
    derived = manifest.get("derived", [])
    daily = "data/company-issuer-daily-v1.json"
    feed = "data/company-intelligence-v1.json"
    if (any(path.casefold() == daily for path in paths) or
            (daily in derived and (feed not in derived or derived.index(feed) > derived.index(daily)))):
        raise ValueError("Issuer companion requires a generated intelligence feed")
    if any(p.casefold() in {r[0] for r in REVIEW_ROUTES} for p in paths):
        raise ValueError("Review pages cannot enter the public file list")
    if review_companies and manifest.get("offline_company_review") != REVIEW_ROUTES:
        raise ValueError("Unexpected offline review routes")
    patterns = [re.compile(p) for p in manifest["patterns"]]
    for folder in ("data/news-store", "data/sec-companyfacts", "data/news-universe"):
        d = root / folder
        if d.is_symlink():
            raise ValueError("Symlinked source directory")
        if d.is_dir():
            for p in d.iterdir():
                rel = p.relative_to(root).as_posix()
                if any(pattern.fullmatch(rel) for pattern in patterns):
                    paths.add(rel)
    # Fail closed on missing required paths, traversal, symlinks and private prefixes.
    for rel in sorted(paths):
        p = root / rel
        if Path(rel).is_absolute() or ".." in Path(rel).parts or any(part.startswith(".") for part in Path(rel).parts):
            raise ValueError("Unsafe manifest path")
        if rel.startswith(("tests/","docs/","database/","deploy/","worker/")) or (rel.startswith("scripts/") and rel != "scripts/maritime-pulse-v121.mjs"):
            raise ValueError("Private manifest path")
        if not p.is_file() or any(q.is_symlink() for q in [p,*p.parents] if q != root and root in q.parents):
            raise ValueError("Missing or unsafe required file: " + rel)
    out.mkdir(parents=True)
    for rel in sorted(paths):
        dest = out / rel
        dest.parent.mkdir(parents=True,exist_ok=True)
        shutil.copyfile(root / rel,dest)
    for rel in derived:
        if rel == daily and feed in paths and rel not in paths:
            paths.add(rel)
            continue
        if rel not in ("data/company-history-v1.json", "data/company-intelligence-v1.json") or rel in paths:
            raise ValueError("Unexpected generated artifact")
        # runpy callers need the builder's own sibling modules, independent of
        # the caller's working directory and the directory being published.
        original_path = sys.path[:]
        sys.path.insert(0, str(Path(__file__).resolve().parent))
        try:
            from company_history import publish, publish_intelligence
            if rel == "data/company-history-v1.json":
                publish(out)
            else:
                publish_intelligence(out, daily=daily in derived)
        finally:
            sys.path[:] = original_path
        paths.add(rel)
    if review_companies:
        pages = company_candidates(out)
        if set(pages) != {path for path, _ in REVIEW_ROUTES}:
            raise ValueError("Unexpected company output")
        for path, html in pages.items():
            with (out / path).open("x", encoding="utf-8", newline="\n") as dest:
                dest.write(html)
            paths.add(path)
    (out / ".nojekyll").touch()
    actual = {p.relative_to(out).as_posix() for p in out.rglob("*") if p.is_file()}
    if actual != paths | {".nojekyll"}:
        raise ValueError("Unexpected artifact contents")
    return {"files":len(paths),"bytes":sum((out / p).stat().st_size for p in paths)}

if __name__ == "__main__":
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--out",type=Path,required=True)
    p.add_argument("--review-companies", action="store_true",
                   help="Add exactly two company candidates for offline review only")
    a=p.parse_args()
    manifest = json.loads(MANIFEST.read_text(encoding="utf-8"), object_pairs_hook=unique_keys)
    print(json.dumps(build(ROOT, a.out, manifest, review_companies=a.review_companies), sort_keys=True))
