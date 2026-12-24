#!/usr/bin/env python3
"""Build Stockwatch's Intelligence map from the V13 review package (run once per package).

Package: Nordl-Map-V13-Preview.zip, SHA256 43144bb77a320b8add4f7959c3f26d549cf8ba32fc6c6ee3fea7f6948c7a665e
(stockwatch#534, MC-71). The same package is on nordl.dev (nordl.dev#27); there the companies are merged
at deploy time, here they are read live from this site's own data.

Outputs in intelligence-map/:
  index.html  the full workspace, in the Stockwatch menu as "Intelligence map"
  globe.html  the globe view embedded on the Today page (index.html#sw2-map)
  live.js     loads data/signals.json (hourly scan: dated closes) and data/onboarding-registry.json
              (admitted companies), then starts the renderer. Either file failing leaves the snapshot
              for that part, and the page says which.
  map.js      the package renderer plus the documented production hooks below (nothing else changed)
  other renderer files: byte-identical to the package SHA256SUMS

Usage: python scripts/prepare_intelligence_map.py /path/to/extracted-v13 [--site .]
"""
import argparse
import hashlib
import re
import shutil
from pathlib import Path

COPY = ["globe.js", "map.css", "activity-data.js", "facility-data.js", "facility-directory.js",
        "earth.webp", "relief.webp", "globe-texture.webp", "BASEMAP-LICENSE.txt"]
SCRIPTS = ["map.js", "activity-data.js", "globe.js", "facility-data.js", "facility-directory.js"]

HOOK = r"""
// Nordl production hooks (scripts/prepare_intelligence_map.py). live.js sets these before this file runs.
// 1. Companies admitted through Stockwatch onboarding after this snapshot (data/onboarding-registry.json).
//    Placement uses the exchange only; unlisted companies stay "Unlocated". Nothing is invented.
;(()=>{const L=window.NORDL_REGISTRY_LIVE;if(!L||!Array.isArray(L.additions))return;const have=new Set(DATA.records.map(r=>r.id));for(const r of L.additions){if(!r||typeof r.id!=='string'||have.has(r.id))continue;DATA.records.push({id:r.id,name:String(r.name||r.id),venue:String(r.venue||'Unlocated'),sector:String(r.sector||''),kind:r.kind==='unlisted'?'unlisted':'listed',cohort:'onboarding registry'});have.add(r.id)}})();
// 2. Dated closes replace the snapshot quotes: the hourly scan (data/signals.json) first, then Cboe Europe
//    end-of-day closes and Marketstack closes for listings the scan does not price. src names a non-scan
//    source; change is null until that source has two closes. past marks a saved price from another day (or an
//    unfinished session): shown with its date, never with a change and never counted as the session's close.
;(()=>{const L=window.NORDL_PRICES_LIVE;if(!L||!L.prices||typeof L.prices!=='object')return;const P={};for(const [k,p] of Object.entries(L.prices)){if(p&&Number.isFinite(p.close)&&(p.change===null||Number.isFinite(p.change))&&/^\d{4}-\d{2}-\d{2}$/.test(String(p.date)))P[k]={close:p.close,change:p.change,currency:String(p.currency||''),date:p.date,src:String(p.src||''),...(p.kept?{kept:true}:{}),...(p.past?{past:true,unfinished:!!p.unfinished}:{})}}if(Object.keys(P).length>=20)DATA.prices=P})();
const NORDL_MOVE={cls:p=>p.change===null?'muted':p.change>=0?'up':'down',txt:p=>p.past?'Last saved price':p.change===null?'Change after next close':(p.change>=0?'+':'')+p.change.toFixed(2)+'%',when:p=>p.date+(p.src?' '+p.src:'')+(p.unfinished?', before the session closed':' close')};
const NORDL_CLOSES_LABEL=(()=>{const c={};for(const p of Object.values(DATA.prices))if(!p.past)c[p.date]=(c[p.date]||0)+1;const d=Object.keys(c).sort((a,b)=>c[b]-c[a])[0];if(!d)return 'Dated closes';const t=new Date(d+'T00:00:00Z');return t.getUTCDate()+' '+t.toLocaleString('en-GB',{month:'short',timeZone:'UTC'})+' closes'})();
"""

# Hard-coded snapshot dates in the package text, replaced by the date each quote carries.
LABELS = [
    ("<span class=\"muted\"> · 11 Dec 2026 close</span>", "<span class=\"muted\"> · ${esc(p.date)} close</span>"),
    ("<span>11 Dec closes</span>", "<span>${esc(NORDL_CLOSES_LABEL)}</span>"),
    # Most missing prices are a rights rule (exchange prices kept display-only) or not collected yet,
    # not a broken feed; say that instead of "unavailable".
    (":'Quote unavailable')", ":'No published price')"),
    ('<p class="subnote">No matching dated quote in this snapshot.</p>',
     '<p class="subnote">Not published here: the exchange price for this listing is display-only for us, or not collected yet.</p>'),
    # Closes without a change yet (first Cboe/Marketstack close) and the source of non-scan closes.
    ("<div class=\"mono ${p.change>=0?'up':'down'}\">${p.change>=0?'+':''}${p.change.toFixed(2)}% <span class=\"muted\"> · ${esc(p.date)} close</span>",
     "<div class=\"mono ${NORDL_MOVE.cls(p)}\">${esc(NORDL_MOVE.txt(p))} <span class=\"muted\"> · ${esc(NORDL_MOVE.when(p))}</span>"),
    ("<div class=\"${p.change>=0?'up':'down'} mono\">${p.change>=0?'+':''}${p.change.toFixed(2)}% <span class=\"muted\"> · ${esc(p.date)} close</span>",
     "<div class=\"${NORDL_MOVE.cls(p)} mono\">${esc(NORDL_MOVE.txt(p))} <span class=\"muted\"> · ${esc(NORDL_MOVE.when(p))}</span>"),
    # A saved price from another day is not one of the session's closes.
    ("const v=items.map(r=>DATA.prices[r.id]).filter(Boolean);",
     "const v=items.map(r=>DATA.prices[r.id]).filter(p=>p&&!p.past);"),
    ("DATA.prices[r.id].currency+' '+DATA.prices[r.id].close+' · '+moveLabel(DATA.prices[r.id].change)",
     "DATA.prices[r.id].currency+' '+DATA.prices[r.id].close+' · '+(DATA.prices[r.id].past?'last saved '+DATA.prices[r.id].date:moveLabel(DATA.prices[r.id].change))"),
    ("const a=v.map(p=>p.change).sort((a,b)=>a-b);", "const a=v.map(p=>p.change).filter(Number.isFinite).sort((a,b)=>a-b);"),
]

EMBED_STYLE = """<style>
/* Today page embed: Stockwatch supplies the header, menu, market summary and every lower section. */
html,body.embed{background:transparent}
body.embed .top,body.embed .stock-nav,body.embed .market-heading,body.embed .market-breadth,body.embed .market-strip{display:none}
body.embed .shell{display:block;min-height:0}
body.embed .content{margin:0;padding:0}
body.embed .market-head{display:block;margin:0}
/* The facility directory is long; it stays on the full map. Phones also leave the industry panel there. */
body.embed #facilityDirectory{display:none}
@media (max-width:760px){body.embed #industryPanel{display:none}}
</style>"""

EMBED_SIZE = """<script>
/* Tell the Today page how tall the globe view is (same origin only). */
(function(){if(window.parent===window)return;var last=0;function send(){var h=Math.ceil(document.documentElement.scrollHeight);if(h!==last){last=h;window.parent.postMessage({nordlGlobeHeight:h},location.origin)}}
if('ResizeObserver'in window)new ResizeObserver(send).observe(document.body);window.addEventListener('load',send);send()})();
</script>"""


def patch_map_js(src: str) -> str:
    assert src.count("\nconst $=id=>") == 1 and "NORDL_" not in src
    out = src.replace("\nconst $=id=>", HOOK + "const $=id=>", 1)
    for old, new in LABELS:
        assert out.count(old) == 1, old
        out = out.replace(old, new)
    return out


def loader_tag(extra=()) -> str:
    return f'<script src="live.js" data-scripts="{" ".join(SCRIPTS + list(extra))}"></script>'


def common(html: str, extra=()) -> str:
    html = re.sub(r'<meta (?:name="robots" content="noindex,nofollow"|content="noindex,nofollow" name="robots")/?>',
                  '<meta name="robots" content="noindex">', html, count=1)
    html = re.sub(r'<span class="preview-pill">.*?</span>', "", html, count=1)
    html = html.replace('data-home="index.html"', 'data-home="/"').replace('data-intel="intelligence-map.html"', 'data-intel="/intelligence-map/"')
    html = html.replace('href="index.html"', 'href="/"').replace('href="intelligence-map.html', 'href="/intelligence-map/')
    tags = "".join(f'<script src="{s}"></script>' for s in SCRIPTS)
    assert html.count(tags) == 1, "renderer script order changed"
    html = html.replace(tags, loader_tag(extra))
    assert html.count('<meta name="robots" content="noindex">') == 1 and "Private review" not in html
    return html


def full_page(src: str) -> str:
    # oil-layer.js (maintained here, like live.js): Nordl Energy's oil routes layer, full workspace only.
    html = common(src, extra=["oil-layer.js"])
    return re.sub(r"<title>.*?</title>", "<title>Intelligence map · Stockwatch</title>", html, count=1)


def globe_page(src: str) -> str:
    cut = src.index('<div id="hubLower" class="hub-lower">')
    html = src[:cut] + src[src.index("</main>", cut):]
    html = html.replace('<a href="#hubLower">Explore Nordl ↓</a>', "")
    assert "hubLower" not in html
    html = common(html)
    html = re.sub(r"<title>.*?</title>", "<title>Stockwatch globe</title><base target=\"_top\">" + EMBED_STYLE, html, count=1)
    html = html.replace('<body class="home"', '<body class="home embed"', 1)
    html = html.replace("</body>", EMBED_SIZE + "</body>", 1)
    assert '<body class="home embed"' in html
    return html


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("package")
    ap.add_argument("--site", default=".")
    a = ap.parse_args()
    pkg, out = Path(a.package), Path(a.site) / "intelligence-map"
    out.mkdir(exist_ok=True)
    sums = {}
    for line in (pkg / "SHA256SUMS").read_text(encoding="utf-8").splitlines():
        if line.strip():
            digest, name = line.split(maxsplit=1)
            sums[name.lstrip("*").strip()] = digest
    for name in COPY + ["map.js"]:
        assert hashlib.sha256((pkg / name).read_bytes()).hexdigest() == sums[name], f"{name} differs from SHA256SUMS"
    for name in COPY:
        shutil.copyfile(pkg / name, out / name)
    (out / "map.js").write_text(patch_map_js((pkg / "map.js").read_text(encoding="utf-8")), encoding="utf-8", newline="\n")
    (out / "index.html").write_text(full_page((pkg / "intelligence-map.html").read_text(encoding="utf-8")), encoding="utf-8", newline="\n")
    (out / "globe.html").write_text(globe_page((pkg / "index.html").read_text(encoding="utf-8")), encoding="utf-8", newline="\n")
    # V2 Earth patch (idempotent): real-sun day/night, night lights, premultiplied-alpha fix, backdrop.
    import subprocess, sys
    subprocess.run([sys.executable, str(Path(__file__).with_name("patch_globe_v2.py")), str(out)], check=True)
    print("wrote intelligence-map/ (map.js hooks, index.html, globe.html, renderer copies)")


if __name__ == "__main__":
    main()
