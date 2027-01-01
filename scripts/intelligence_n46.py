"""N46 offline research pilot. No network, writes, publication or trading."""
from __future__ import annotations

import argparse
import hashlib
import json
import math
from datetime import date, timedelta
from pathlib import Path
from intelligence_energy_n46 import scan_energy
from intelligence_valuation_n46 import evaluate_issuer
from intelligence_context_n46 import research_context

ROOT = Path(__file__).resolve().parents[1]


def _brief_public(row, directory, review_date=None):
    import company_history as h

    return (isinstance(row, dict) and not h._excluded(row, review_date=review_date)
            and not any(row.get(k, False) is not False
                        for k in ('withdrawn', 'revoked', 'held', 'void', 'truncated', 'embargoed'))
            and (not {'generation', 'payloadHash'}.intersection(row)
                 or h.same_snapshot(directory, row)))


def _brief_read(path, directory):
    import company_history as h

    raw = path.read_bytes()
    doc = json.loads(raw, object_pairs_hook=h._daily_fields)
    if not _brief_public(doc, directory):
        raise ValueError("restricted or mismatched source")
    return doc, hashlib.sha256(raw).hexdigest()


def _partial_disclosures(data, directory, now, feed, daily, briefs):
    """One archive can locate a filing but cannot certify that day's coverage."""
    import re
    from urllib.parse import urlsplit
    import company_history as h

    def link(url):
        if h.valid_link(url) and url.isprintable():
            parsed = urlsplit(url)
            return parsed._replace(netloc=parsed.hostname, fragment='').geturl()

    def trusted(row, rel):
        if any(row.get(k) for k in ('retracted', 'routine', 'duplicate', 'duplicateOf')):
            return False
        origin = row.get('sourceFeed')
        path = {'newsweb': r'https://newsweb\.oslobors\.no/message/[0-9]+',
                'mfn': r'https://mfn\.se/a/[a-z0-9-]+/[a-zA-Z0-9_-]+'}.get(origin)
        if not path or not re.fullmatch(path, row['url']):
            return False
        if rel.startswith('news-universe/'):
            return (row.get('match') == 'source_issuer_name'
                    and row.get('id') == 'u:' + hashlib.sha256(row['url'].encode()).hexdigest()[:32])
        return origin == 'newsweb' and row.get('match') == 'issuer_code'

    def complete_index(index):
        months = index.get('months')
        return (isinstance(months, list) and len(index['generated']) > 10
                and all(_brief_public(m, directory) and h.day(m['month'] + '-01', now.date())
                        and type(m['count']) is int and m['count'] >= 0 for m in months)
                and len({m['month'] for m in months}) == len(months))

    partial = {}
    folders = ('news-store', 'news-universe')
    unavailable = {d['date'] for d in daily['days'] if d['listed']['status'] == 'unavailable'}
    for month in {date_[:7] for date_ in unavailable}:
        files = [f'{folder}/{month}.json' for folder in folders]
        missing = [path for path in files if not (data / path).exists()]
        if len(missing) != 1:
            continue
        absent, = missing
        rel, = [path for path in files if path != absent]
        meta = daily['inputs'].get(rel, {})
        if meta.get('status') != 'available' or feed['inputs'][absent].get('status') != 'unavailable':
            continue
        # Require a healthy index that actually omits the month. A file
        # promised by its index but unreadable is not an empty sibling.
        index, index_hash = _brief_read((data / absent).with_name('index.json'), directory)
        capture = h._instant(index.get('generated'))
        if (not capture or capture > now or not complete_index(index)
                or any(m['month'] == month for m in index['months'])):
            continue
        header, _ = _brief_read((data / rel).with_name('index.json'), directory)
        doc, digest = _brief_read(data / rel, directory)
        source = h._daily_source(data, rel, meta, now)
        if (not source or source[1] != meta or digest != meta['sha256']
                or doc.get('month') != month or not complete_index(header)):
            continue
        for item in feed['items']:
            day = item['published'][:10]
            if (item['kind'] != 'issuer_disclosure' or item['file'] != rel
                    or day not in unavailable or day[:7] != month
                    or day > capture.date().isoformat()):
                continue
            row = source[0][item['row']]
            cid, lid = item['companyId'], row.get('ticker')
            key = link(row.get('url'))
            published = h._instant(row.get('published'))
            if (not key or not trusted(row, rel) or lid not in briefs[cid]['listingIds']
                    or not _brief_public(row, directory)
                    or row.get('listingId', lid) != lid or row.get('companyId', cid) != cid
                    or row.get('company', cid) != cid or not published or published > capture
                    or published != h._instant(item['published']) or published > h._instant(meta['capturedAt'])):
                continue
            partial[key] = dict(companyId=cid, listingId=lid, status='provisional',
                                sourceFeed=row['sourceFeed'],
                                reason='missing_monthly_archive', missingFile=absent,
                                missingIndexSha256=index_hash, missingIndexAt=index['generated'],
                                source=row['url'], topic=item['topic'], published=item['published'],
                                file=rel, row=item['row'], capturedAt=meta['capturedAt'], sha256=digest)
    if not partial:
        return []

    # Never use a reduced-source view to escape conflicting attribution,
    # withdrawals or an existing full-coverage citation for the same URL.
    for rel, meta in feed['inputs'].items():
        if rel == 'unlisted-news-latest-n41.json' or meta.get('status') != 'available':
            continue
        raw = (data / rel).read_bytes()
        if hashlib.sha256(raw).hexdigest() != meta['sha256']:
            raise ValueError("changed disclosure source")
        for row in json.loads(raw, object_pairs_hook=h._daily_fields)['items']:
            key = link(row.get('url'))
            if key not in partial:
                continue
            item = partial[key]
            cid, lid = item['companyId'], item['listingId']
            if (rel != item['file'] or not _brief_public(row, directory) or not trusted(row, rel)
                    or h._kind(row, 'listed') != 'issuer_disclosure'
                    or row.get('ticker') != lid or row.get('listingId', lid) != lid
                    or row.get('company', cid) != cid or row.get('companyId', cid) != cid
                    or h._instant(row.get('published')) != h._instant(item['published'])):
                del partial[key]
    return sorted(partial.values(), key=lambda event: event['published'], reverse=True)


def _brief_events(data, directory, now, briefs):
    import company_history as h

    feed = h.intelligence(data, directory, now)
    daily = json.loads(h._issuer_daily(data, directory, feed, now))
    if (not h.same_snapshot(directory, daily) or daily['truncated'] is not False
            or daily['throughDate'] != now.date().isoformat()):
        raise ValueError("disclosure snapshot mismatch")
    # Revalidate the actual public row. Never pass article text, model output or
    # named mentions through this interface, even when they have the same URL.
    checked, events = {}, {}
    for entry in daily['days']:
        for group in ('listed', 'unlisted'):
            section = entry[group]
            if section['status'] != 'available':
                continue
            for item in section['items']:
                rel, pos = item['file'], item['row']
                meta = daily['inputs'][rel]
                if rel not in checked:
                    raw = (data / rel).read_bytes()
                    doc = json.loads(raw, object_pairs_hook=h._daily_fields)
                    if (hashlib.sha256(raw).hexdigest() != meta['sha256']
                            or not _brief_public(doc, directory, now.date())):
                        raise ValueError("restricted disclosure source")
                    if group == 'listed':
                        _brief_read((data / rel).with_name('index.json'), directory)
                    source = h._daily_source(data, rel, meta, now)
                    if not source or source[1] != meta:
                        raise ValueError("disclosure input changed")
                    checked[rel] = source[0]
                row = checked[rel][pos]
                cid, listing = item['companyId'], item['listingId']
                url = row['url']
                if (item['kind'] != 'issuer_disclosure' or not _brief_public(row, directory)
                        or not h.valid_link(url) or not url.isprintable()
                        or (group == 'listed' and listing not in briefs[cid]['listingIds'])
                        or (group == 'unlisted' and listing is not None)):
                    continue
                key = cid, item['id']
                events[key] = dict(companyId=cid, listingId=listing, published=item['published'],
                                   topic=item['topic'], source=url, file=rel, row=pos,
                                   sha256=meta['sha256'], capturedAt=meta['capturedAt'])
    # A broken optional index must never hide confirmed items from another day.
    try:
        partial = _partial_disclosures(data, directory, now, feed, daily, briefs)
    except (OSError, ValueError, TypeError, AttributeError, KeyError, IndexError):
        partial = []
    for event in partial:
        briefs[event['companyId']]['partialDisclosures'].append(event)
    for (cid, _), event in events.items():
        briefs[cid]['disclosures'].append(event)
    for company in directory['companies']:
        brief = briefs[company['id']]
        brief['disclosures'].sort(key=lambda x: x['published'], reverse=True)
        if any(d[company['kind']]['status'] != 'available' for d in daily['days']):
            brief['holds'].append('incomplete_disclosure_window')
        if not brief['disclosures']:
            brief['holds'].append('no_eligible_disclosure')


def _brief_sec(data, directory, row, cutoff):
    import company_history as h
    import sec_public_fundamentals as sec

    cik = row['issuerCik']
    if not isinstance(cik, str) or len(cik) != 10 or not cik.isascii() or not cik.isdecimal():
        raise ValueError("invalid CIK")
    folder = data / "sec-companyfacts"
    index, _ = _brief_read(folder / "index.json", directory)
    meta = index['issuers'][cik]
    claims, competing = sec._claims(directory, index['issuers'])
    captured = h._instant(meta['lastSuccess'])
    if (meta['status'] != 'ok' or not _brief_public({k: v for k, v in meta.items() if k != 'status'}, directory)
            or meta['path'] != f'data/sec-companyfacts/{cik}.json'
            or sorted(claims[cik]) != row['listingIds'] or not captured or captured > cutoff
            or any(competing[key] != {cik} for key in row['listingIds'])):
        raise ValueError("ambiguous SEC identity")
    doc, digest = _brief_read(folder / f'{cik}.json', directory)
    records = doc['records']
    if (doc['cik'] != cik or doc['taxonomy'] != 'us-gaap' or doc['lastSuccess'] != meta['lastSuccess']
            or type(meta['records']) is not int or not 1 <= len(records) == meta['records'] <= 10000
            or not all(_brief_public(r, directory) for r in records.values())):
        raise ValueError("invalid SEC evidence")
    profile = sec.annual_profile(records, cik=cik, as_of=captured.date())
    if (not profile or any(row[k] != v for k, v in profile.items())
            or row['identityMatch'] != 'sec_issuer_listing' or row['consolidationVerified'] is not True):
        raise ValueError("annual evidence disagrees")
    return dict(assets=profile['metrics']['assets'], currency='USD', recordsSha256=digest)


def _brief_accounts(data, directory, now, briefs):
    import re
    import company_history as h

    owners = {lid: c['id'] for c in directory['companies'] for lid in c['listingIds']}
    candidates = {}
    for source in ('sec', 'esef'):
        path = data / f'fundamentals-{source}-v1.json'
        if not path.exists():
            continue
        doc, digest = _brief_read(path, directory)
        generated = h._instant(doc['generated'])
        if (doc['dataset'] != f'{source}-annual-fundamentals' or not generated or generated > now):
            raise ValueError("annual snapshot mismatch")
        for row in doc['companies']:
            ids = row['listingIds']
            for cid in {owners[i] for i in ids if i in owners}:
                candidates.setdefault(cid, []).append((source, row, digest, generated))
    for cid, brief in briefs.items():
        matches = candidates.get(cid, [])
        if len(matches) != 1:
            brief['holds'].append('conflicting_accounts' if matches else 'no_eligible_accounts')
            continue
        source, row, digest, generated = matches[0]
        try:
            start, end = day(row['periodStart']), day(row['periodEnd'])
            ids = row['listingIds']
            if (not _brief_public(row, directory) or not isinstance(ids, list)
                    or len(set(ids)) != len(ids) or any(owners.get(i) != cid for i in ids)
                    or row.get('companyId', cid) != cid or not 350 <= (end - start).days + 1 <= 380
                    or not row['filings']):
                raise ValueError("annual identity or period mismatch")
            refs = []
            for f in row['filings']:
                published = day(f['published'])
                if (not _brief_public(f, directory) or not end <= published <= generated.date()
                        or not h.valid_link(f['url'])):
                    raise ValueError("invalid annual source")
                if source == 'esef':
                    lei = row['issuerLei']
                    if (row['identityMatch'] != 'exact_isin_mic_figi_to_lei_unreviewed'
                            or row['consolidationVerified'] is not False
                            or not re.fullmatch('[A-Z0-9]{18}[0-9]{2}', lei)
                            or not published <= day(f['available']) <= generated.date()
                            or not re.fullmatch(rf'https://filings\.xbrl\.org/filing/{lei}-{end}-ESEF-[A-Z]{{2}}-[0-9]+', f['url'])):
                        raise ValueError("invalid ESEF reference")
                ref = dict(source=f['url'], published=f['published'])
                if ref not in refs:
                    refs.append(ref)
            evidence = dict(listingIds=ids, periodEnd=end.isoformat(), citations=refs, sha256=digest)
            if source == 'sec':
                brief['accounts'] = dict(evidence, **_brief_sec(data, directory, row, now))
            else:
                brief['unverifiedFiling'] = evidence
                brief['holds'].append('unreviewed_identity_and_group_scope')
        except (OSError, ValueError, KeyError, TypeError, AttributeError, OverflowError):
            brief['holds'].append('invalid_annual_evidence')


def ai5_briefs(data, as_of):
    """Private in-memory review only. Public evidence as of an explicit UTC cutoff.
    A disclosure is a dated source pointer, never a claim about price causation.
    """
    import company_history as h

    now = h._instant(as_of)
    if not now:
        raise ValueError("missing review cutoff")
    data = Path(data)
    directory, registry = h._directory(data)
    if (not h.same_snapshot(directory, registry) or not _brief_public(directory, directory)
            or any(not _brief_public(c, directory) for c in directory['companies'])):
        raise ValueError("invalid issuer directory")
    briefs = {c['id']: dict(listingIds=c['listingIds'], disclosures=[], partialDisclosures=[], accounts=None, holds=[])
              for c in directory['companies']}
    if len(briefs) != len(directory['companies']):
        raise ValueError("ambiguous company identifier")
    listings = [lid for c in directory['companies'] for lid in c['listingIds']]
    if len(listings) != len(set(listings)):
        raise ValueError("ambiguous listing")
    try:
        _brief_events(data, directory, now, briefs)
    except (OSError, ValueError, TypeError, AttributeError, KeyError, IndexError):
        for brief in briefs.values():
            brief['holds'].append('invalid_disclosure_snapshot')
    try:
        _brief_accounts(data, directory, now, briefs)
    except (OSError, ValueError, TypeError, AttributeError, KeyError):
        for brief in briefs.values():
            brief['holds'].append('invalid_annual_snapshot')
    return dict(generation=directory['generation'], payloadHash=directory['payloadHash'],
                asOf=as_of, companies=briefs)


def positive(value):
    return isinstance(value, (int, float)) and not isinstance(value, bool) and math.isfinite(value) and value > 0


def day(value):
    if not isinstance(value, str):
        raise ValueError("date must be a string")
    parsed = date.fromisoformat(value)
    if parsed.isoformat() != value:
        raise ValueError("expected YYYY-MM-DD")
    return parsed


def history(rows, as_of, key="value"):
    """Fail closed on conflicting duplicates, invalid dates or invalid values."""
    values = {}
    for row in rows:
        d = day(row["date"])
        if d > as_of:
            raise ValueError("future observation")
        v = row[key]
        if not positive(v):
            raise ValueError("invalid positive observation")
        if d in values and values[d] != v:
            raise ValueError("conflicting duplicate")
        values[d] = v
    return sorted(values.items())


def finding(series, kind, current, baseline, unit, source, n, note):
    d, value = current
    b, prior = baseline
    ident = hashlib.sha256(f"{series}|{kind}|{d}|{b}".encode()).hexdigest()[:20]
    return {"id": ident, "series": series, "kind": kind,
            "date": d.isoformat(), "baselineDate": b.isoformat(),
            "value": value, "baseline": prior, "unit": unit,
            "changePct": round((value / prior - 1) * 100, 4),
            "source": source, "sampleSize": n, "note": note,
            "publication": "private_review_only"}


def weekly_freight(doc, as_of):
    if doc.get("source", {}).get("status") != "ok":
        raise ValueError("source not healthy")
    out = []
    for s in doc["series"]:
        if s.get("frequency") != "weekly" or s.get("unit") != "index, 2017 = 100":
            raise ValueError("unsupported freight frequency or unit")
        rows = history(s["history"], as_of)
        if not rows or rows[-1] != (day(s["period"]), s["value"]):
            raise ValueError("latest summary does not match history")
        current = rows[-1]
        if (as_of - current[0]).days > 14:
            continue
        target = current[0] - timedelta(days=364)
        comparable = [r for r in rows[:-1] if abs((r[0] - target).days) <= 3]
        if comparable:
            base = min(comparable, key=lambda r: (abs((r[0] - target).days), r[0]))
            if abs(current[1] / base[1] - 1) >= .15:
                out.append(finding(s["key"], "52_week_change", current, base, s["unit"],
                                   s["sourceUrl"], len(rows),
                                   "USDA route cost index, not a spot rate or company earnings."))
        if len(rows) >= 52:
            high = max(rows[:-1], key=lambda r: r[1])
            low = min(rows[:-1], key=lambda r: r[1])
            for kind, base, condition in (("sample_high", high, current[1] > high[1]),
                                          ("sample_low", low, current[1] < low[1])):
                if condition:
                    out.append(finding(s["key"], kind, current, base, s["unit"], s["sourceUrl"],
                                       len(rows), "Strict record in available sample only."))
    return out


def share_spreads(doc, as_of):
    out = []
    for pair, observations in sorted(doc["sessionPairs"].items()):
        # Use matched source dates, never weekend-filled legacy snapshots.
        for r in observations:
            if day(r["scanDate"]) < day(r["date"]) or day(r["scanDate"]) > as_of:
                raise ValueError("invalid scan date")
        rows = history(observations, as_of)
        if len(rows) < 10 or (as_of - rows[-1][0]).days > 5:
            continue
        current, previous = rows[-1], rows[-2]
        if (current[0] - previous[0]).days > 5:
            continue
        source = "data/spread-observations.json"
        note = "Matched dated A/B ratio, not a live quote, arbitrage or completed-session certification."
        candidates = []
        if (current[1] - 1) * (previous[1] - 1) < 0:
            candidates.append(("parity_cross", previous))
        high = max(rows[:-1], key=lambda r: r[1])
        low = min(rows[:-1], key=lambda r: r[1])
        if current[1] > high[1]:
            candidates.append(("sample_high", high))
        if current[1] < low[1]:
            candidates.append(("sample_low", low))
        for kind, base in candidates:
            out.append(finding(pair, kind, current, base, "A/B price ratio", source, len(rows), note))
    return out


def nav_scenario(*, price, nav, price_date, nav_date, currency, nav_currency, as_of,
                 price_source, nav_source, nav_factor=1.0, multiple=1.0):
    """Private user-supplied scenario; never auto-rank or fetch market quotes."""
    if not all(positive(v) for v in (price, nav, nav_factor, multiple)):
        raise ValueError("positive finite inputs required")
    if not isinstance(currency, str) or len(currency) != 3 or currency != nav_currency or not currency.isupper():
        raise ValueError("currency mismatch")
    if not all(isinstance(s, str) and s.strip() for s in (price_source, nav_source)):
        raise ValueError("source evidence required")
    p, n = day(price_date), day(nav_date)
    if not 0 <= (as_of - p).days <= 7 or not 0 <= (as_of - n).days <= 150:
        raise ValueError("stale or future valuation inputs")
    scenario = nav * nav_factor * multiple
    if not positive(scenario) or not math.isfinite(price / nav) or not math.isfinite(scenario / price):
        raise ValueError("invalid computed valuation")
    return {"priceDate": price_date, "navDate": nav_date, "currency": currency,
            "priceSource": price_source, "navSource": nav_source,
            "priceToNav": price / nav, "discountPct": (1 - price / nav) * 100,
            "scenarioValue": scenario, "scenarioChangePct": (scenario / price - 1) * 100,
            "notice": "Scenario only; NAV estimate is not intrinsic value. No dividends, taxes or trading costs.",
            "publication": "private_review_only"}


ADAPTERS = {"shipping-open.json": weekly_freight, "spread-observations.json": share_spreads}


def scan(data_dir, as_of, energy_path=None, issuer_path=None):
    findings, status = [], {}
    for name, adapter in ADAPTERS.items():
        try:
            doc = json.loads((data_dir / name).read_text(encoding="utf-8"))
            result = adapter(doc, as_of)
            findings.extend(result)
            status[name] = {"status": "evaluated", "findings": len(result)}
        except (OSError, ValueError, KeyError, TypeError, AttributeError, OverflowError) as exc:
            status[name] = {"status": "unavailable_or_invalid", "reason": type(exc).__name__}
    if energy_path is not None:
        try:
            energy = json.loads(energy_path.read_text(encoding="utf-8"))
            extra, coverage = scan_energy(energy, as_of)
            findings.extend(extra)
            status.update({"energy:"+k:v for k,v in coverage.items()})
        except (OSError, ValueError, KeyError, TypeError, AttributeError, OverflowError) as exc:
            status["energy"] = {"status":"unavailable_or_invalid","reason":type(exc).__name__}
    else:
        status["energy"] = {"status":"not_supplied"}
    issuers = []
    if issuer_path is not None:
        try:
            records = json.loads(issuer_path.read_text(encoding="utf-8"))
            if not isinstance(records,list) or len({r["symbol"] for r in records}) != len(records):
                raise ValueError("invalid or duplicate issuer records")
            for record in records:
                try:
                    issuers.append(evaluate_issuer(record,as_of))
                    status["issuer:"+record["symbol"]]={"status":"evaluated","valuationStatus":"price_input_required"}
                except (ValueError,KeyError,TypeError,AttributeError,OverflowError) as exc:
                    status["issuer:"+record["symbol"]]={"status":"unavailable_or_invalid","reason":type(exc).__name__}
        except (OSError,ValueError,KeyError,TypeError,AttributeError,OverflowError) as exc:
            status["issuerEvidence"]={"status":"unavailable_or_invalid","reason":type(exc).__name__}
    else:
        status["issuerEvidence"]={"status":"not_supplied"}
    return {"schemaVersion": 1, "asOf": as_of.isoformat(), "publication": "private_review_only",
            "coverage": status, "findings": sorted(findings, key=lambda f: f["id"]), "issuerResearch":issuers,
            "researchConnections":research_context(issuers,findings)}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--data-dir", type=Path, default=ROOT / "data")
    parser.add_argument("--energy-file", type=Path, help="Local authorized Energy snapshot; no remote acquisition")
    parser.add_argument("--issuer-file", type=Path, help="Local issuer evidence registry")
    parser.add_argument("--as-of", required=True, type=day)
    args = parser.parse_args()
    print(json.dumps(scan(args.data_dir, args.as_of, args.energy_file, args.issuer_file), indent=2, allow_nan=False))


if __name__ == "__main__":
    main()
