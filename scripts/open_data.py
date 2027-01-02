"""Official no-key open-data integrations for Stockwatch.

All displayed data is attributed, dated and source-linked. The importer never
generates synthetic observations or treats fuzzy company names as verified IDs.
Run: python scripts/open_data.py --mode daily|weekly|auto
"""
from __future__ import annotations

import argparse
import csv
import io
import json
import math
import re
import time
import urllib.error
import urllib.parse
import urllib.request
import unicodedata
from datetime import datetime, timedelta, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DEST = ROOT / "data/open-data.json"
UA = "StockwatchResearch/1.0 (+https://stocks.nordl.dev; public official data)"
COUNTRIES = ("NO", "SE", "DK", "FI", "DE", "FR", "GB", "US", "CN")
META = {
 "norges_bank": ("Norges Bank", "NLOD 2.0", "https://www.norges-bank.no/en/topics/Statistics/open-data/"),
 "ssb": ("Statistics Norway (SSB)", "CC BY 4.0", "https://www.ssb.no/en/api"),
 "ecb": ("European Central Bank", "ECB statistics free reuse, attribution; third-party exceptions", "https://data.ecb.europa.eu/help/api/data-examples"),
 "world_bank": ("World Bank WDI", "CC BY 4.0, subject to indicator-level third-party exceptions", "https://data.worldbank.org/summary-terms-of-use"),
 "eurostat": ("Eurostat", "Eurostat reuse policy; dataset exceptions apply", "https://ec.europa.eu/eurostat/en/web/user-guides/data-browser/api-data-access/api-introduction"),
 "finanstilsynet": ("Finanstilsynet SSR", "NLOD 2.0; only publicly disclosed positions", "https://ssr.finanstilsynet.no/api/v2/"),
 "gleif": ("GLEIF LEI", "CC0 public reference data", "https://www.gleif.org/en/lei-data/gleif-api"),
 "brreg": ("Brønnøysundregistrene", "NLOD 2.0; no personal/role data collected", "https://data.brreg.no/enhetsregisteret/api/dokumentasjon/en/index.html")
}

def utcnow():
    return datetime.now(timezone.utc).isoformat(timespec="seconds").replace("+00:00", "Z")

def get_bytes(url, max_bytes=4000000, timeout=20):
    request = urllib.request.Request(url, headers={
        "User-Agent": UA, "Accept": "application/json, text/csv, */*"})
    # Public statistical APIs may intermittently return 429/502/503/504.
    # Retry only temporary HTTP failures, never persistent 4xx/format errors.
    for attempt in range(3):
        try:
            with urllib.request.urlopen(request, timeout=timeout) as response:
                data = response.read(max_bytes + 1)
                if len(data) > max_bytes:
                    raise ValueError("response_exceeds_size_cap")
                return data
        except urllib.error.HTTPError as error:
            if error.code not in (429, 502, 503, 504) or attempt == 2:
                raise
            time.sleep((attempt + 1) * 1.5)


def fetch_json(url, max_bytes=4000000):
    return json.loads(get_bytes(url, max_bytes=max_bytes).decode("utf-8-sig"))

def parse_csv_series(raw, limit=130, allow_zero=False):
    """Return only explicitly dated, numeric SDMX observations.

    UNIT_MULT (Norges Bank quotes SEK, DKK and JPY per 100) is applied, so every
    value is per one unit of the base currency."""
    text = raw.decode("utf-8-sig")
    lines = [line for line in text.splitlines() if line.strip() and not line.lstrip().startswith("#")]
    if not lines:
        return []
    sample = lines[0]
    dialect = csv.excel
    if sample.count(";") > sample.count(","):
        dialect = csv.excel
        dialect = type("Semi", (csv.excel,), {"delimiter": ";"})
    rows = csv.DictReader(io.StringIO("\n".join(lines)), dialect=dialect)
    out = {}
    for row in rows:
        row = {str(k).strip().upper(): v for k, v in row.items() if k is not None}
        period = (row.get("TIME_PERIOD") or row.get("TIME PERIOD") or row.get("TIME") or "").strip()
        value = row.get("OBS_VALUE") or row.get("OBS VALUE")
        if re.fullmatch(r"\d{1,3}(,\d{3})+(\.\d+)?", str(value or "").strip()):
            value = str(value).strip().replace(",", "")  # locale=en thousands separator, e.g. CHF per 100
        mult = (row.get("UNIT_MULT") or "0").strip() or "0"
        if not re.fullmatch(r"\d", mult):
            continue
        if not re.fullmatch(r"20\d\d-\d\d-\d\d", period or ""):
            continue
        try:
            number = float(str(value).strip())
            if not math.isfinite(number) or number < 0 or (number == 0 and not allow_zero):
                continue
            number = number / (10 ** int(mult))
        except (TypeError, ValueError):
            continue
        out[period] = round(number, 7)
    return [{"date": d, "value": v} for d, v in sorted(out.items())[-limit:]]

def parse_world_bank(payload, indicator, limit=7):
    if not isinstance(payload, list) or len(payload) < 2 or not isinstance(payload[1], list):
        raise ValueError("invalid_world_bank_payload")
    by_country = {}
    for rec in payload[1]:
        if not isinstance(rec, dict) or rec.get("value") is None:
            continue
        c = (rec.get("countryiso3code") or "").strip().upper()
        # World Bank may omit ISO-2; prefer the two-letter response field.
        code2 = str((rec.get("country") or {}).get("id") or "").upper()
        if code2 not in COUNTRIES:
            continue
        year = str(rec.get("date") or "")
        if not re.fullmatch(r"20\d\d", year):
            continue
        try:
            val = float(rec["value"])
            if not math.isfinite(val):
                continue
        except (ValueError, TypeError):
            continue
        by_country.setdefault(code2, {})[year] = round(val, 4)
    return {country: [{"date": k + "-01-01", "value": v}
                      for k, v in sorted(years.items())[-limit:]]
            for country, years in by_country.items() if years}

def parse_eurostat(payload, expected_geo="NO"):
    """Decode JSON-stat indices; do not assume a flat array position."""
    if not isinstance(payload, dict) or not isinstance(payload.get("value"), (dict, list)):
        raise ValueError("invalid_eurostat_payload")
    ids, sizes = payload.get("id") or [], payload.get("size") or []
    if len(ids) != len(sizes) or not ids:
        raise ValueError("invalid_eurostat_dimensions")
    dim = payload.get("dimension") or {}
    values = payload["value"]
    result = {}
    for offset_str, val in (enumerate(values) if isinstance(values, list) else values.items()):
        try:
            ix = int(offset_str)
            v = float(val)
            if not math.isfinite(v):
                continue
        except (TypeError, ValueError):
            continue
        coord = {}
        n = ix
        for label, size in reversed(list(zip(ids, sizes))):
            if not isinstance(size, int) or size <= 0:
                raise ValueError("invalid_eurostat_size")
            coord[label] = n % size
            n //= size
        if n:
            continue
        labels = {}
        for label, i in coord.items():
            cat = ((dim.get(label) or {}).get("category") or {}).get("index") or {}
            if isinstance(cat, dict):
                match = next((key for key, order in cat.items() if order == i), None)
            elif isinstance(cat, list):
                match = cat[i] if i < len(cat) else None
            else:
                match = None
            labels[label] = match
        if labels.get("geo") not in (expected_geo, None):
            continue
        period = str(labels.get("time") or "")
        if not re.fullmatch(r"20\d\d-\d\d", period):
            continue
        if labels.get("coicop") not in ("CP00", None) or labels.get("coicop18") not in ("TOTAL", None):
            continue
        if labels.get("unit") not in ("RCH_A", None):
            continue
        result[period] = round(v, 4)
    return [{"date": x + "-01", "value": v} for x, v in sorted(result.items())[-30:]]

def clean_name(s):
    s = unicodedata.normalize("NFKD", str(s or "").casefold())
    s = "".join(c for c in s if not unicodedata.combining(c))
    s = re.sub(r"\b(asa|as|ab|a/s|oyj|se|ag|sa|plc|nv|holding|holdings)\b", " ", s)
    return " ".join(re.findall(r"[a-z0-9]+", s))

def exact_candidate(requested, records, name_key):
    """Only unique normalized exact legal names qualify even as candidates."""
    norm = clean_name(requested)
    if len(norm) < 4:
        return None
    exact = [r for r in records if isinstance(r, dict) and clean_name(name_key(r)) == norm]
    return exact[0] if len(exact) == 1 else None

def obs(provider, key, label, country, unit, history, source_url, frequency):
    if not history:
        return None
    return {"key": key, "provider": provider, "label": label, "country": country,
            "unit": unit, "frequency": frequency, "period": history[-1]["date"],
            "value": history[-1]["value"], "history": history, "sourceUrl": source_url,
            "observedAt": utcnow(), "license": META[provider][1]}

def fx_norges(currency):
    url = ("https://data.norges-bank.no/api/data/EXR/B." + currency
           + ".NOK.SP?format=csvfile&locale=en&startPeriod="
           + (datetime.now(timezone.utc)-timedelta(days=120)).strftime("%Y-%m-%d"))
    points = parse_csv_series(get_bytes(url))
    return obs("norges_bank", "fx:" + currency + "/NOK", currency + "/NOK reference rate",
               "NO", "NOK per " + currency, points, url, "business_day")

NOK_FX = ("USD", "EUR", "SEK", "DKK", "GBP", "CHF", "JPY")

def policy_rate_norges():
    """Norges Bank key policy rate (sight deposit rate), business daily."""
    url = ("https://data.norges-bank.no/api/data/IR/B.KPRA.SD.R?format=csvfile&locale=en&startPeriod="
           + (datetime.now(timezone.utc)-timedelta(days=400)).strftime("%Y-%m-%d"))
    points = parse_csv_series(get_bytes(url), limit=400, allow_zero=True)
    return obs("norges_bank", "policy_rate:NO", "Norges Bank policy rate", "NO", "percent",
               points, url, "business_day")

SSB_CPI = "https://data.ssb.no/api/pxwebapi/v2/tables/14700/data"
SSB_CPI_CONTENTS = {"KpiIndMnd": ("cpi:NO", "Norway consumer price index (CPI)", "index 2025=100"),
                    "Tolvmanedersendring": ("cpi_yoy:NO", "Norway CPI 12-month rate", "percent")}

def parse_ssb_cpi(payload, limit=37):
    """Decode SSB JSON-stat2 for table 14700, total CPI (group 00), by month."""
    if not isinstance(payload, dict) or payload.get("class") != "dataset":
        raise ValueError("invalid_ssb_payload")
    ids, sizes, values = payload.get("id"), payload.get("size"), payload.get("value")
    if ids != ["VareTjenesteGrp", "ContentsCode", "Tid"] or not isinstance(sizes, list) \
            or len(sizes) != 3 or not isinstance(values, list):
        raise ValueError("invalid_ssb_dimensions")
    dims = payload.get("dimension") or {}
    def order(name):
        index = ((dims.get(name) or {}).get("category") or {}).get("index")
        if not isinstance(index, dict):
            raise ValueError("invalid_ssb_index")
        return {i: code for code, i in index.items()}
    groups, contents, months = order("VareTjenesteGrp"), order("ContentsCode"), order("Tid")
    if list(groups.values()) != ["00"] or len(values) != sizes[0] * sizes[1] * sizes[2] \
            or (sizes[1], sizes[2]) != (len(contents), len(months)):
        raise ValueError("invalid_ssb_shape")
    out = {code: {} for code in SSB_CPI_CONTENTS}
    for c, code in contents.items():
        if code not in SSB_CPI_CONTENTS:
            raise ValueError("unexpected_ssb_content")
        for t, month in months.items():
            m = re.fullmatch(r"(20\d\d)M(0[1-9]|1[0-2])", str(month))
            value = values[c * sizes[2] + t]
            if not m or value is None:
                continue
            try:
                number = float(value)
            except (TypeError, ValueError):
                continue
            if not math.isfinite(number) or abs(number) > 1000 or (code == "KpiIndMnd" and number <= 0):
                continue
            out[code][m.group(1) + "-" + m.group(2) + "-01"] = round(number, 4)
    return {code: [{"date": d, "value": v} for d, v in sorted(rows.items())[-limit:]] for code, rows in out.items()}

def cpi_ssb():
    url = (SSB_CPI + "?lang=en&outputFormat=json-stat2&valueCodes[VareTjenesteGrp]=00"
           "&valueCodes[ContentsCode]=KpiIndMnd,Tolvmanedersendring&valueCodes[Tid]=top(37)")
    rows = parse_ssb_cpi(fetch_json(url))
    source = "https://www.ssb.no/en/statbank/table/14700"
    return [obs("ssb", key, label, "NO", unit, rows[code], source, "monthly")
            for code, (key, label, unit) in SSB_CPI_CONTENTS.items()]

def fx_ecb():
    url = ("https://data-api.ecb.europa.eu/service/data/EXR/D.USD.EUR.SP00.A"
           "?format=csvdata&lastNObservations=90")
    points = parse_csv_series(get_bytes(url))
    return obs("ecb", "fx:EUR/USD", "EUR/USD reference rate",
               "EU", "USD per EUR", points, url, "business_day")

def world_bank():
    result = []
    ids = [("NY.GDP.MKTP.KD.ZG", "GDP annual growth", "% annual"),
           ("NE.EXP.GNFS.ZS", "Exports of goods and services", "% of GDP")]
    for indicator, label, unit in ids:
        url = ("https://api.worldbank.org/v2/country/" + ";".join(COUNTRIES) +
               "/indicator/" + indicator + "?format=json&date=2019:2026&per_page=500")
        values = parse_world_bank(fetch_json(url), indicator)
        for country, history in values.items():
            x = obs("world_bank", indicator + ":" + country, label, country,
                    unit, history, url, "annual")
            if x:
                result.append(x)
    return result

def eurostat():
    result = []
    for country in ("NO", "SE", "DK", "DE", "FR"):
        url = ("https://ec.europa.eu/eurostat/api/dissemination/statistics/1.0/data/"
               "prc_hicp_minr?format=JSON&geo=" + country
               + "&coicop18=TOTAL&unit=RCH_A&sinceTimePeriod=2025-01&lang=EN")
        history = parse_eurostat(fetch_json(url), country)
        x = obs("eurostat", "hicp_yoy:" + country,
                "Harmonised consumer prices, annual rate", country,
                "% year-on-year", history, url, "monthly")
        if x:
            result.append(x)
    return result

def verified_isins(root=ROOT):
    """Our listings by ISIN, from the two files where the ISIN itself was checked.

    A followed listing wins over a directory listing with the same ISIN.
    """
    def read(name, field):
        try:
            return json.loads((root/"data"/name).read_text(encoding="utf8")).get(field) or []
        except FileNotFoundError:
            return []
    rows = [(x.get("isin"), x.get("ticker"), x.get("name")) for x in read("issuer-identities.json", "entities")]
    rows += [(x.get("isin"), x.get("listingId"), x.get("registryName"))
             for x in read("registry-isin-v1.json", "records") if x.get("status") == "verified"]
    known = {}
    for isin, listing, name in rows:
        isin = str(isin or "").upper()
        if listing and re.fullmatch("[A-Z]{2}[A-Z0-9]{10}", isin):
            known.setdefault(isin, {"listingId": listing, "name": name or listing})
    return known

def public_shorts(root=ROOT):
    url = "https://ssr.finanstilsynet.no/api/v2/instruments"
    data = fetch_json(url, max_bytes=12000000)
    if not isinstance(data, list):
        raise ValueError("invalid_ssr_payload")
    known = verified_isins(root)
    rows = []
    for item in data:
        isin = str(item.get("isin") or "").upper()
        if isin not in known:
            continue
        events = sorted((e for e in item.get("events") or []
                         if isinstance(e, dict) and isinstance(e.get("date"), str)
                         and isinstance(e.get("shortPercent"), (int, float))), key=lambda e:e["date"])
        if not events:
            continue
        last = events[-1]
        holders = sorted(last.get("activePositions") or [], key=lambda h:-(h.get("shortPercent") or 0))
        top = holders[0] if holders else {}
        rows.append({**known[isin], "isin": isin, "percent": last["shortPercent"],
                     "previous": events[-2]["shortPercent"] if len(events) > 1 else None,
                     "date": last["date"][:10], "holders": len(holders),
                     "largest": top.get("positionHolder"), "largestPercent": top.get("shortPercent"),
                     "largestDate": (top.get("date") or "")[:10] or None})
    return {"trackedInRegister": len(data),
            "matchedByVerifiedIsin": sorted(rows, key=lambda r:r["listingId"]),
            "note": "Only public ≥0.5% positions; absence is not zero short interest.",
            "sourceUrl": url, "license": META["finanstilsynet"][1]}

def gleif_candidate(name):
    url = ("https://api.gleif.org/api/v1/lei-records?" +
           urllib.parse.urlencode({"filter[entity.legalName]": name, "page[size]": 10}))
    data = fetch_json(url)
    records = data.get("data") or []
    record = exact_candidate(name, records,
                             lambda r: ((r.get("attributes") or {}).get("entity") or {}).get("legalName", {}).get("name", ""))
    if not record:
        return None
    attr = record.get("attributes") or {}
    entity = attr.get("entity") or {}
    reg = attr.get("registration") or {}
    return {"provider": "gleif", "lei": attr.get("lei") or record.get("id"),
            "legalName": (entity.get("legalName") or {}).get("name"),
            "registrationStatus": reg.get("status"),
            "sourceUrl": "https://api.gleif.org/api/v1/lei-records/" + str(record.get("id") or ""),
            "verified": False, "match": "unique_normalized_exact_name_candidate"}

def brreg_candidate(name):
    url = ("https://data.brreg.no/enhetsregisteret/api/enheter?" +
           urllib.parse.urlencode({"navn": name, "size": 15}))
    data = fetch_json(url)
    records = (data.get("_embedded") or {}).get("enheter") or []
    record = exact_candidate(name, records, lambda r:r.get("navn"))
    if not record:
        return None
    org = str(record.get("organisasjonsnummer") or "")
    if not re.fullmatch(r"\d{9}", org):
        return None
    return {"provider": "brreg", "orgNumber": org, "legalName": record.get("navn"),
            "registrationStatus": "registered" if record.get("registrertIForetaksregisteret") else "not_flagged",
            "sourceUrl": "https://data.brreg.no/enhetsregisteret/api/enheter/" + org,
            "verified": False, "match": "unique_normalized_exact_name_candidate"}

def for_current_names(previous, watchlist):
    """Drop suggestions that were searched under a name the listing no longer has.

    Their lookups go too, so the weekly run searches again with the right name.
    """
    names = {x.get("ticker"): x.get("name") for x in watchlist.get("tickers") or []}
    old = previous.get("identityCandidates") or []
    stale = {(x.get("ticker"), x.get("provider")) for x in old
             if names.get(x.get("ticker")) and x.get("searchedName")
             and x["searchedName"] != names[x["ticker"]]}
    def keep(rows):
        return [x for x in rows or [] if (x.get("ticker"), x.get("provider")) not in stale]
    return {**previous, "identityCandidates": keep(old), "identityLookups": keep(previous.get("identityLookups"))}

def identity_candidates(previous, watchlist, limit=12):
    old = previous.get("identityCandidates") or []
    lookups = previous.get("identityLookups") or []
    existing = {(x.get("ticker"), x.get("provider")) for x in lookups}
    existing.update((x.get("ticker"), x.get("provider")) for x in old)
    out = list(old)
    attempted = {"gleif": 0, "brreg": 0}
    errors = {"gleif": [], "brreg": []}
    rows = watchlist.get("tickers") or []
    for row in rows:
        ticker, name = row.get("ticker"), row.get("name")
        if not ticker or not name:
            continue
        for provider, fn in (("gleif", gleif_candidate), ("brreg", brreg_candidate)):
            if provider == "brreg" and not ticker.endswith(".OL"):
                continue
            if attempted[provider] >= limit or (ticker, provider) in existing:
                continue
            attempted[provider] += 1
            try:
                candidate = fn(name)
                if candidate:
                    candidate.update(ticker=ticker, searchedName=name, checkedAt=utcnow())
                    out.append(candidate)
                lookups.append({"ticker":ticker,"provider":provider,"checkedAt":utcnow(),
                                "result":"candidate" if candidate else "no_unique_match"})
                existing.add((ticker, provider))
            except (OSError, ValueError, KeyError, TypeError) as error:
                errors[provider].append(type(error).__name__)
            time.sleep(0.2)
    return out[:300], lookups[:400], attempted, errors

def update_catalog(root, series_count):
    path = root / "data/dataset-catalog.json"
    try:
        catalog = json.loads(path.read_text(encoding="utf8"))
    except (OSError, ValueError):
        catalog = {"datasets":[]}
    entries = catalog.setdefault("datasets", [])
    if not isinstance(entries, list):
        raise ValueError("invalid_dataset_catalog")
    new = {"name":"Official macroeconomic and FX observations",
           "path":"data/open-data.json","records":series_count,
           "license":"Attributed per original source and series; official-source exception policies apply"}
    entries = [x for x in entries if x.get("path")!=new["path"]]
    entries.append(new)
    catalog["datasets"] = entries
    catalog["generated"] = utcnow()
    path.write_text(json.dumps(catalog,ensure_ascii=False,indent=2)+"\n",encoding="utf8")


def build(root=ROOT, mode="auto", now=None):
    dest = root / "data/open-data.json"
    now = now or datetime.now(timezone.utc)
    if mode == "auto":
        mode = "weekly" if now.weekday() in (0, 4) else "daily"
    try:
        previous = json.loads(dest.read_text(encoding="utf8"))
    except (OSError, ValueError):
        previous = {}
    stored = {x["key"]:x for x in previous.get("series") or [] if x.get("key")}
    statuses = {x["id"]:x for x in previous.get("sources") or [] if x.get("id")}
    for provider, (name, license, url) in META.items():
        statuses.setdefault(provider, {"id":provider, "name":name, "license":license, "documentation":url,
                                       "status":"not_checked", "lastSuccessAt":None})
    tasks = [
        ("norges_bank", lambda:[fx_norges(c) for c in NOK_FX]+[policy_rate_norges()]),
        ("ssb", cpi_ssb),
        ("ecb", lambda:[fx_ecb()]),
        ("world_bank", world_bank),
        ("eurostat", eurostat),
        ("finanstilsynet", lambda:public_shorts(root)),
    ]
    shorts = previous.get("publicShorts") or None
    for provider, action in tasks:
        status = statuses[provider]
        status["lastAttemptAt"] = utcnow()
        try:
            values = action()
            if provider == "finanstilsynet":
                shorts = values
                # A successful registry call is valid even with no ISIN crossmatches,
                # but the number of matches is kept apart so that zero is seen.
                status["matched"] = len(values.get("matchedByVerifiedIsin") or [])
                count = status["matched"] or values.get("trackedInRegister", 0)
            else:
                for item in values:
                    if item:
                        stored[item["key"]] = item
                count = sum(bool(item) for item in values)
            if count:
                status.update(status="ok", lastSuccessAt=utcnow(), records=count, error=None)
            else:
                status.update(status="empty", error="no_valid_records")
        except (OSError, ValueError, KeyError, TypeError, urllib.error.HTTPError) as error:
            status.update(status="error", error=type(error).__name__)
            if isinstance(error, urllib.error.HTTPError):
                status["httpStatus"] = int(error.code)
    watchlist = root/"watchlist.json"
    directory = json.loads(watchlist.read_text(encoding="utf8")) if mode == "weekly" or watchlist.exists() else {}
    previous = for_current_names(previous, directory)
    candidates = previous.get("identityCandidates") or []
    lookups = previous.get("identityLookups") or []
    if mode == "weekly":
        candidates, lookups, attempted, errors = identity_candidates(previous, directory)
        for provider in ("gleif", "brreg"):
            status = statuses[provider]
            status["lastAttemptAt"] = utcnow()
            if errors[provider]:
                status.update(status="partial_error", error="some_requests_failed",
                              lastSuccessAt=status.get("lastSuccessAt"))
            else:
                status.update(status="ok", lastSuccessAt=utcnow(), error=None)
            status["attempted"] = attempted[provider]
            status["candidates"] = sum(x.get("provider")==provider for x in candidates)
    result = {"generated":utcnow(), "mode":mode,
              "notice":"Official statistical series, not tradable live security prices or freight quotations.",
              "series":sorted(stored.values(),key=lambda x:x["key"]),
              "sources":sorted(statuses.values(),key=lambda x:x["id"]),
              "identityCandidates":candidates,
              "identityLookups":lookups,
              "identityNote":"Unverified name-search suggestions, never automatically linked to issuers.",
              "publicShorts":shorts}
    dest.parent.mkdir(parents=True, exist_ok=True)
    dest.write_text(json.dumps(result,ensure_ascii=False,indent=2)+"\n",encoding="utf8")
    update_catalog(root, len(result["series"]))
    print("Official open data: {} series; {} candidate identity matches; source status: {}".format(
        len(stored),len(candidates),",".join(x["id"]+"="+x["status"]+((":"+str(x.get("httpStatus") or x.get("error"))) if x["status"]=="error" else "") for x in result["sources"])))
    return result

def review_norwegian_entity(record, *, binding, grant, source, observed_at, as_of):
    """Match one already retrieved Brreg legal entity for private discovery.

    No network access. No role, beneficial owner or trade is derived here.
    Both the independent identity review and use grant must still apply.
    """
    def result(reason):
        return dict(status="matched" if reason == "exact_entity" else "held",
                    reason=reason, privateOnly=True, collectionAllowed=False,
                    publicationAllowed=False, ownershipVerified=False, alerts=[])

    def utc(value):
        if not isinstance(value, str) or not re.fullmatch(
                r"[0-9]{4}-[0-9]{2}-[0-9]{2}T[0-9]{2}:[0-9]{2}:[0-9]{2}Z", value):
            raise ValueError("Expected UTC")
        return datetime.fromisoformat(value)

    if not all(isinstance(x, dict) for x in (record, binding, grant)):
        return result("missing_packet")
    org = binding.get("orgNumber")
    if (not isinstance(org, str) or not re.fullmatch(r"[0-9]{9}", org)
            or org == "000000000" or sum(int(n)*w for n,w in zip(org, (3,2,7,6,5,4,3,2,1))) % 11):
        return result("invalid_number")
    url = "https://data.brreg.no/enhetsregisteret/api/enheter/" + org
    if (source != url or grant.get("source") != url or
            any(grant.get(key) is not True for key in ("reviewed", "privateReview", "retention"))
            or grant.get("paused") is not False or binding.get("identityReviewed") is not True):
        return result("missing_permission")
    try:
        now, observed = utc(as_of), utc(observed_at)
        if not utc(grant["validFrom"]) <= observed <= now < utc(grant["validUntil"]):
            return result("outside_grant")
        if now - observed >= timedelta(hours=24):
            return result("stale")
    except (ValueError, KeyError):
        return result("unverified_time")
    group = binding.get("groupId")
    if (not isinstance(group, str) or not re.fullmatch(r"INV(?!0+$)[0-9]{3,7}", group)
            or binding.get("purpose") not in ("issuer", "reporting_entity")):
        return result("unknown_scope")
    form = record.get("organisasjonsform")
    if (not isinstance(form, dict) or form.get("kode") not in {"AS", "ASA"}
            or form["kode"] != binding.get("form") or record.get("overordnetEnhet") is not None
            or record.get("organisasjonsnummer") != org):
        return result("entity_or_subunit")
    name = binding.get("legalName")
    if (not isinstance(name, str) or not 1 <= len(name) <= 200 or not name.isprintable()
            or name.strip() != name or record.get("navn") != name):
        return result("name_mismatch")
    if (any(record.get(k) is not False for k in ("konkurs", "underAvvikling", "underTvangsavviklingEllerTvangsopplosning"))
            or record.get("slettedato") is not None):
        return result("status_unverified")
    return dict(result("exact_entity"), groupId=group, purpose=binding["purpose"],
                orgNumber=org, source=source, observedAt=observed_at,
                attribution="Brønnøysundregistrene, NLOD 2.0")

if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--mode", choices=("auto","daily","weekly"), default="auto")
    args = parser.parse_args()
    build(mode=args.mode)
