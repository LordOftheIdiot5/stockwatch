"""Measure how many of the remaining unpriced listings Marketstack can price.

One OpenFIGI mapping request and one Marketstack request (v2 eod/latest, <=100 symbols):
well inside both free plans. Prints counts and per-listing status only; no price values
are printed or stored. Used to decide whether a daily Marketstack source is worth wiring
into the coverage Worker.
"""
import html
import json
import os
import re
import sys
from collections import Counter
from urllib.parse import urlencode
from urllib.request import Request, urlopen

COVERAGE = "https://stockwatch-nasdaq-display.gauchovidar.workers.dev/coverage-expanded"
OPENFIGI = "https://api.openfigi.com/v3/mapping"
MARKETSTACK = "https://api.marketstack.com/v2/eod/latest"
# Yahoo-style suffixes Marketstack v2 accepts (see PR #56); None = US listing without suffix.
SUFFIX = {"XOSL": "OL", "MERK": "OL", "XOAS": "OL", "XSTO": "ST", "XCSE": "CO", "XHEL": "HE",
          "XSWX": "SW", "XNYS": None, "XNAS": None, "XTKS": "T", "XKRX": "KS", "XIST": "IS",
          "XNSE": "NS", "XSHG": "SS", "XTSE": "TO", "XZAG": "ZA"}


def get(url, data=None, headers=None):
    req = Request(url, data=data, headers={"User-Agent": "StockwatchResearch/1.0", **(headers or {})})
    with urlopen(req, timeout=40) as r:
        return r.read(3_000_001).decode("utf-8")


def remaining():
    page = get(COVERAGE).split("Remaining listing research queue", 1)[1]
    out = []
    for row in re.findall(r"<tr>(.*?)</tr>", page, flags=re.S):
        c = [html.unescape(re.sub(r"<[^>]+>", "", x)).strip() for x in re.findall(r"<t[dh][^>]*>(.*?)</t[dh]>", row, flags=re.S)]
        if len(c) >= 3 and re.match(r"^(registry|grid|ref):[A-Z]{4}:", c[2]):
            out.append({"name": c[0], "mic": c[1], "id": c[2]})
    return out


def figi_tickers(figis, key):
    if not figis:
        return {}
    body = json.dumps([{"idType": "ID_BB_GLOBAL", "idValue": f} for f in figis[:100]]).encode()
    res = json.loads(get(OPENFIGI, body, {"Content-Type": "application/json", "X-OPENFIGI-APIKEY": key}))
    out = {}
    for f, r in zip(figis, res):
        data = (r or {}).get("data") or []
        if data and data[0].get("ticker"):
            out[f] = data[0]["ticker"].replace(" ", "-").replace("/", "-")
    return out


def symbol_for(item, figi_map):
    kind, _mic, ident = item["id"].split(":", 2)
    ticker = figi_map.get(ident) if kind == "registry" else ident
    if not ticker or item["mic"] not in SUFFIX:
        return None
    sfx = SUFFIX[item["mic"]]
    return ticker if sfx is None else f"{ticker}.{sfx}"


def main():
    ms_key = os.environ.get("STOCKWATCH_MARKETSTACK_API_KEY", "").strip()
    figi_key = os.environ.get("STOCKWATCH_OPENFIGI_KEY", "").strip()
    if not ms_key:
        print("MARKETSTACK_PROBE skipped: no key"); return 0
    items = remaining()
    figis = [i["id"].split(":", 2)[2] for i in items if i["id"].startswith("registry:")]
    figi_map = figi_tickers(figis, figi_key) if figi_key else {}
    for i in items:
        i["symbol"] = symbol_for(i, figi_map)
    symbols = [i["symbol"] for i in items if i["symbol"]][:100]
    returned = {}
    if symbols:
        raw = get(MARKETSTACK + "?" + urlencode({"access_key": ms_key, "symbols": ",".join(symbols), "limit": 100}))
        payload = json.loads(raw)
        if "error" in payload:
            print("MARKETSTACK_PROBE provider_error " + json.dumps({"code": payload["error"].get("code")})); return 0
        for r in payload.get("data") or []:
            if isinstance(r, dict) and r.get("symbol") and isinstance(r.get("close"), (int, float)):
                returned[r["symbol"]] = (r.get("date") or "")[:10]
    by_mic = Counter()
    for i in items:
        i["status"] = "no_symbol" if not i["symbol"] else ("priced" if i["symbol"] in returned else "not_returned")
        i["date"] = returned.get(i["symbol"], "")
        if i["status"] == "priced":
            by_mic[i["mic"]] += 1
        print("MARKETSTACK_PROBE_ROW " + json.dumps({k: i[k] for k in ("mic", "id", "symbol", "status", "date")}))
    summary = {"remaining": len(items), "figiMapped": len(figi_map), "symbols": len(symbols),
               "priced": sum(1 for i in items if i["status"] == "priced"), "pricedByMic": dict(by_mic),
               "requests": {"openfigi": 1 if figis and figi_key else 0, "marketstack": 1 if symbols else 0}}
    print("MARKETSTACK_PROBE_SUMMARY " + json.dumps(summary))
    return 0


if __name__ == "__main__":
    sys.exit(main())
