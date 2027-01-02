"""Reindex already public references on every Pages build. Keep raw stories at source."""
from collections import defaultdict
from datetime import date, datetime, timedelta, timezone
import hashlib
import json
import re
from urllib.parse import urlsplit


def valid_link(url):
    if not isinstance(url, str) or len(url) > 1024 or any(ch.isspace() or ch in '\\<>"' for ch in url):
        return False
    try:
        p = urlsplit(url)
        return bool(p.scheme == 'https' and p.hostname and not p.username and not p.password
                    and '@' not in p.netloc and p.port in (None, 443))
    except ValueError:
        return False


def day(raw, today):
    try:
        parsed = date.fromisoformat(raw)
        return parsed if parsed.isoformat() == raw and parsed <= today else None
    except (ValueError, TypeError):
        return None


def company_key(company):
    fields = ("id", "kind", "name", "country", "isin", "members", "mic")
    return hashlib.sha256(json.dumps([company.get(k) for k in fields]).encode()).hexdigest()


def same_snapshot(directory, other):
    """Match typed snapshot keys. In Python True == 1, which is not a generation."""
    generation = directory.get("generation")
    digest = directory.get("payloadHash")
    return (type(generation) is int and generation >= 0 and isinstance(digest, str)
            and bool(digest.strip()) and isinstance(other, dict)
            and type(other.get("generation")) is int and other["generation"] == generation
            and other.get("payloadHash") == digest)


def registry_facts(company, record, today):
    """Registry checks are not new issuer events, market data or evidence of trading."""
    if not isinstance(record, dict) or record.get("identity") != company_key(company):
        return None
    matched = day(record.get("matched"), today)
    facts = record.get("facts")
    if (not matched or (today - matched).days >= 30 or not isinstance(facts, dict)
            or record.get("status") not in ("matched", "retry")):
        return None
    org, lei = facts.get("organisation"), facts.get("lei")
    result = {"checked": matched.isoformat(), "retained": record["status"] == "retry"}
    if isinstance(org, str) and re.fullmatch(r"[0-9]{9}", org) and (
            "entity:NO:" + org) in company.get("members", []):
        result.update(organisation=org, source="Brønnøysundregistrene · NLOD 2.0",
                      url="https://data.brreg.no/enhetsregisteret/api/enheter/" + org)
        code = facts.get("industryCode")
        if isinstance(code, str) and re.fullmatch(r"[0-9]{2}\.[0-9]{3}", code):
            result["industryCode"] = code
    elif isinstance(lei, str):
        from gleif_isin_lei import valid_lei
        if not valid_lei(lei):
            return None
        result.update(lei=lei, source="GLEIF · CC0",
                      url="https://api.gleif.org/api/v1/lei-records/" + lei)
    else:
        return None
    return result


def _optional_input(path, directory):
    try:
        source = json.loads(path.read_text(encoding="utf8"))
    except (OSError, ValueError):
        return {}
    if not isinstance(source, dict):
        return {}
    if ("generation" in source or "payloadHash" in source) and not same_snapshot(directory, source):
        return {}
    return source


SEC_FLOW_TAGS = {
    'RevenueFromContractWithCustomerExcludingAssessedTax': 'revenue',
    'Revenues': 'revenue', 'SalesRevenueNet': 'revenue',
    'OperatingIncomeLoss': 'operatingIncome', 'NetIncomeLoss': 'netIncome',
    'EarningsPerShareDiluted': 'eps',
}


def _sec_excluded(row):
    # The cache uses status=ok for retrieval, independent of publication review.
    if not isinstance(row, dict) or row.get('held', False) is not False:
        return True
    if row.get('status') == 'ok':
        row = {k: v for k, v in row.items() if k != 'status'}
    return _excluded(row) or row.get('identityTier') == 'review_candidate'


def _sec_input(data, name):
    """Only public manifest files can contribute facts or identity evidence."""
    def unique(pairs):
        row = dict(pairs)
        if len(pairs) != len(row):
            raise ValueError('Ambiguous SEC record')
        return row

    path = data / (name + '.json')
    try:
        if path.is_symlink() or path.parent.is_symlink() or not path.is_file():
            return {}
        with path.open('rb') as handle:
            raw = handle.read(2_000_001)
        if len(raw) > 2_000_000:
            return {}
        doc = json.loads(raw, object_pairs_hook=unique)
    except (ValueError, OSError, RecursionError):
        return {}
    return {} if _sec_excluded(doc) else doc


def sec_quarter(data, cik, info, filings, today):
    """Use one latest, unamended 10-Q and only its directly reported standalone flows."""
    latest = max(filed for filed, *_ in filings)
    candidates = {(form, acc, url) for filed, form, acc, url in filings if filed == latest}
    if len(candidates) != 1:
        return None
    form, acc, url = candidates.pop()
    stamp = info.get('lastSuccess')
    count = info.get('records')
    if (form != '10-Q' or info.get('path') != f'data/sec-companyfacts/{cik}.json'
            or type(count) is not int or not 1 <= count <= 10000
            or not isinstance(stamp, str) or not re.fullmatch(r'\d{4}-\d\d-\d\dT\d\d:\d\d:\d\dZ', stamp)):
        return None
    # Construct the path from the checked CIK. An unavailable or oversized cache
    # must not break the rest of the public directory.
    try:
        if not latest <= datetime.fromisoformat(stamp).date() <= today:
            return None
    except ValueError:
        return None
    doc = _sec_input(data, f'sec-companyfacts/{cik}')
    if (doc.get('cik') != cik or doc.get('taxonomy') != 'us-gaap'
            or doc.get('lastSuccess') != stamp or not isinstance(doc.get('records'), dict)
            or len(doc['records']) != count):
        return None

    metrics, periods = {}, set()
    for key, row in doc['records'].items():
        if not isinstance(row, dict):
            return None
        if row.get('form') == '10-Q/A' and (day(row.get('filed'), today) or today) >= latest:
            return None
        if row.get('accession') != acc:
            # A newer facts cache than filing index cannot validate an older
            # quarter as the latest available, or resolve competing receipts.
            if row.get('form') == '10-Q' and (day(row.get('filed'), today) or today) >= latest:
                return None
            continue
        if (_sec_excluded(row) or row.get('form') != form or row.get('sourceUrl') != url
                or day(row.get('filed'), today) != latest):
            return None
        tag = row.get('tag')
        if not isinstance(tag, str) or tag not in SEC_FLOW_TAGS:
            continue
        start, end = day(row.get('start'), latest), day(row.get('end'), latest)
        # Exclude YTD, instant and prior-year comparatives in the same accession.
        if (not start or not end or not 75 <= (end - start).days + 1 <= 105
                or (latest - end).days > 75):
            continue
        metric, value = SEC_FLOW_TAGS[tag], row.get('value')
        unit = 'USD/shares' if metric == 'eps' else 'USD'
        if (row.get('unit') != unit or key != f'{tag}|{unit}|{start}|{end}|{acc}'
                or type(value) not in (int, float) or not abs(value) < 2**53
                or (metric in metrics and metrics[metric] != value)):
            return None
        periods.add((start, end))
        metrics[metric] = value
    if len(periods) != 1 or 'netIncome' not in metrics:
        return None
    start, end = periods.pop()
    # Fiscal quarter numbering is not available in the retained SEC facts.
    return dict(asOf=end.isoformat(), period=f'Three months ended {end}', periodStart=start.isoformat(),
                published=latest.isoformat(), currency='USD', sourceUrl=url, metrics=metrics,
                issuerCik=cik, accession=acc, form=form, source='SEC EDGAR · US GAAP')


def evidence(data, directory, groups, references, last_issuer, today):
    """Only reuse the public build inputs. Re-evaluate the entire directory on every build."""
    def read(name):
        p = data / (name + '.json')
        return json.loads(p.read_text(encoding='utf8')) if p.is_file() else {}

    companies = {c['id']: c for c in directory['companies']}
    facts = {key: {} for key in companies}
    official = _optional_input(data / 'news-universe/index.json', directory).get('official') or {}
    if same_snapshot(directory, official) and isinstance(official.get('records'), dict):
        for key, company in companies.items():
            entry = registry_facts(company, official['records'].get(key), today)
            if entry:
                facts[key]['registry'] = entry
    private = read('unlisted-news-reviewed-n41')
    for card in private.get('companies', []):
        key = 'unlisted:' + card['id']
        source = card.get('activityEvidence') or {}
        if (key in facts and source.get('label') and valid_link(source.get('url'))
                and day(source.get('date'), today) and source.get('name') == companies[key].get('name')):
            facts[key]['activity'] = {k: source[k] for k in ('label', 'url', 'date')}
            milestones = []
            for item in source.get('milestones', []):
                if (day(item.get('date'), today) and valid_link(item.get('url')) and
                        urlsplit(item['url']).hostname == urlsplit(source['url']).hostname and
                        item.get('category') in ('Funding', 'Products', 'Projects') and
                        isinstance(item.get('summary'), str) and 0 < len(item['summary']) <= 180):
                    milestones.append({k: item[k] for k in ('date','category','url','summary')})
            facts[key]['milestones'] = sorted(milestones, key=lambda x: x['date'], reverse=True)

    # Distinct statement periods must never compete for the same annual slot.
    allowed = {'revenue', 'operatingIncome', 'adjustedOperatingIncome', 'netIncome',
               'dividendPerShare', 'eps'}
    quarters = defaultdict(list)
    for listing, row in read('fundamentals').get('companies', {}).items():
        key = groups.get(listing)
        if key is None or listing not in companies[key]['listingIds'] or not isinstance(row, dict):
            continue
        end = day(row.get('asOf'), today)
        published = day(row.get('published'), today)
        if (not end or not valid_link(row.get('sourceUrl')) or
                not re.fullmatch(r'Q[1-4] \d{4} \(three months\)', str(row.get('period'))) or
                not re.fullmatch('[A-Z]{3}', str(row.get('currency'))) or
                not isinstance(row.get('metrics'), dict) or
                ('published' in row and (not published or published < end))):
            continue
        metrics = {k: v for k, v in row['metrics'].items() if k in allowed
                   and type(v) in (float, int) and abs(v) < 2**53}
        if metrics:
            item = {k: row[k] for k in ('asOf', 'currency', 'period', 'sourceUrl')}
            if published:
                item['published'] = published.isoformat()
            quarters[key].append(dict(item, metrics=metrics))
    for key, reports in quarters.items():
        reports.sort(key=lambda x: x['asOf'], reverse=True)
        if all(r == reports[0] for r in reports if r['asOf'] == reports[0]['asOf']):
            facts[key]['quarter'] = reports[0]

    # A ticker alone is ambiguous between venues. Require a reviewed CIK-to-listing mapping.
    issuers = defaultdict(set)
    annual = _sec_input(data, 'fundamentals-sec-v1').get('companies')
    for row in annual if isinstance(annual, list) else []:
        if _sec_excluded(row):
            continue
        cik = row.get('issuerCik')
        if (row.get('identityMatch') == 'sec_issuer_listing' and row.get('consolidationVerified') is True
                and isinstance(cik, str) and re.fullmatch('[0-9]{10}', cik)
                and isinstance(row.get('listingIds'), list)):
            for listing in row['listingIds']:
                if isinstance(listing, str) and listing in groups and listing in companies[groups[listing]]['listingIds']:
                    issuers[cik].add(groups[listing])
    # The approved facts index also covers issuers without an annual US-GAAP summary.
    # Join only on a full venue and symbol pair, never a bare ticker or a name.
    pairs = defaultdict(set)
    for key, company in companies.items():
        for listing in company['listingIds']:
            parts = listing.split(':')
            pair = ':'.join(parts[-2:]) if len(parts) >= 2 else (company.get('mic') or '') + ':' + listing
            if re.fullmatch(r'[A-Z0-9]{4}:[A-Z0-9.-]+', pair):
                pairs[pair].add(key)
    metadata = _sec_input(data, 'sec-companyfacts/index').get('issuers')
    matched = defaultdict(set)
    for cik, info in (metadata.items() if isinstance(metadata, dict) else ()):
        if (not re.fullmatch('[0-9]{10}', cik) or _sec_excluded(info)
                or info.get('status') != 'ok' or not isinstance(info.get('listingIds'), list)):
            continue
        for listing in info['listingIds']:
            if not isinstance(listing, str):
                continue
            # Grid-prefixed listings must match the complete local key. Bare
            # tickers never become cross-venue evidence.
            if listing.startswith('grid:') and listing in groups:
                matched[cik].add(groups[listing])
            else:
                matched[cik].update(pairs.get(listing, set()))
        issuers[cik].update(matched[cik])
    by_company = defaultdict(set)
    for cik, keys in issuers.items():
        for key in keys:
            by_company[key].add(cik)
    reports = defaultdict(set)
    withheld = set()
    items = _sec_input(data, 'sec-filings').get('items')
    for filing in items if isinstance(items, list) else []:
        if not isinstance(filing, dict) or not isinstance(filing.get('sourceIssuer'), str):
            continue
        cik = filing.get('sourceIssuer')
        if _sec_excluded(filing):
            if filing.get('form') in ('10-Q', '10-Q/A'):
                withheld.add(cik)
            continue
        keys = issuers.get(cik, set())
        acc = filing.get('sourceAccession')
        filed = day(filing.get('filingDate'), today)
        form = filing.get('form')
        if (len(keys) != 1 or not filed or filing.get('match') != 'issuer_code' or
                filing.get('sourceFeed') != 'sec_edgar' or not isinstance(acc, str) or
                not re.fullmatch(r'[0-9]{10}-[0-9]{2}-[0-9]{6}', acc) or
                form not in ('10-K', '10-Q', '10-Q/A', '8-K', '20-F', '40-F', '6-K')):
            continue
        url = f"https://www.sec.gov/Archives/edgar/data/{int(cik)}/{acc.replace('-', '')}/{acc}-index.htm"
        if filing.get('url') == url:
            if form in ('10-Q', '10-Q/A'):
                reports[cik].add((filed, form, acc, url))
            if form != '10-Q/A':
                references[next(iter(keys))][url] = (filed.isoformat(), 'SEC ' + form)

    for cik, filings in reports.items():
        key = next(iter(issuers[cik]))
        # Never overwrite reviewed quarters or mask a conflict in those inputs.
        if (cik in withheld or key in quarters or companies[key].get('kind') != 'listed'
                or _sec_excluded(companies[key])
                or matched[cik] != {key} or len(by_company[key]) != 1):
            continue
        report = sec_quarter(data, cik, metadata[cik], filings, today)
        if report:
            facts[key]['quarter'] = report

    # Keep ESEF links explicitly provisional. They are not confirmed consolidated accounts.
    for report in read('fundamentals-esef-v1').get('companies', []):
        lei = report.get('issuerLei')
        end = day(report.get('periodEnd'), today)
        if (not end or not isinstance(lei, str) or not re.fullmatch('[A-Z0-9]{20}', lei)
                or report.get('identityMatch') != 'exact_isin_mic_figi_to_lei_unreviewed'
                or not isinstance(report.get('listingIds'), list)):
            continue
        keys = {groups[lid] for lid in report['listingIds'] if lid in groups and lid in companies[groups[lid]]['listingIds']}
        if len(keys) != 1:
            continue
        for filing in report.get('filings') or []:
            url = filing.get('url')
            stamp = day(filing.get('published'), today)
            if (stamp and stamp >= end and valid_link(url) and url.startswith(
                    f'https://filings.xbrl.org/filing/{lei}-{end.isoformat()}-')):
                references[next(iter(keys))][url] = (stamp.isoformat(), 'ESEF candidate')

    # Relationships are verified publications about a company. The counterparty
    # may have filed the disclosure, so never treat it as the company's own news.
    graph = read('company-relationships')
    if graph:
        from relationship_discovery import reviewed_references
        for key, url, stamp in reviewed_references(graph, directory['companies'], today):
            if not valid_link(url):
                continue
            existing = references[key].get(url)
            if not existing or (existing[1] == 'Relationship disclosure' and stamp < existing[0]):
                references[key][url] = (stamp, 'Relationship disclosure')

    for key, row in facts.items():
        records = sorted(references[key].items(), key=lambda pair: (pair[1][0], pair[0]), reverse=True)
        dated = [x[1][0] for x in records if x[1][1] not in ('ESEF candidate', 'Relationship disclosure')]
        if row.get('milestones'):
            dated.extend(x['date'] for x in row['milestones'])
        if key in last_issuer:
            row['lastIssuerReference'] = last_issuer[key]
            dated.append(last_issuer[key])
        if 'quarter' in row:
            report = row['quarter']
            if 'published' in report:
                dated.append(report['published'])
            # Keep period-only reports available without inventing a news date.
            report['units'] = {metric: report['currency'] + (
                '/share' if metric in ('eps', 'dividendPerShare') else '')
                for metric in report['metrics']}
        # A counterparty disclosure is evidence, but must not end issuer research.
        direct = list(dated)
        dated.extend(x[1][0] for x in records if x[1][1] == 'Relationship disclosure')
        if dated:
            row['lastPublication'] = max(dated)
        if 'quarter' in row and 'published' not in row['quarter']:
            dated.append(row['quarter']['asOf'])
        # Recompute per canonical company on every build, including issuers with
        # recent news. Missing coverage is never a zero or an instruction to fetch.
        row['needs'] = []
        if 'registry' not in row:
            row['needs'].append('registry')
        elif row['registry']['retained']:
            row['needs'].append('registryRetry')
        if companies[key].get('kind') == 'listed' and 'quarter' not in row:
            row['needs'].append('quarter')
        if not companies[key].get('sector') and not row.get('activity'):
            row['needs'].append('activity')
        if any(x[1][1] == 'ESEF candidate' for x in records):
            row['needs'].append('filingReview')
        if not direct or (today - date.fromisoformat(max(direct))).days > 90:
            row['needs'].append('issuerUpdate')
        if dated:
            row['lastEvidence'] = max(dated)
        row['review'] = ('missing' if not dated else 'aging' if
                         (today - date.fromisoformat(max(dated))).days > 90 else 'recent')
        # Limit the preview, never the number of issuers evaluated.
        row['sources'] = [{'date': stamp, 'kind': kind, 'url': url}
                          for url, (stamp, kind) in records[:5]]
    return facts


def archive(data, directory):
    groups = {}
    for c in directory['companies']:
        for key in c['listingIds'] or [c['id']]:
            if key in groups:
                raise ValueError('ambiguous issuer history')
            groups[key] = c['id']
    periods = defaultdict(lambda: defaultdict(int))

    research = {c['id']: {'topics': {}, 'shared': []} for c in directory['companies']}
    by_url = defaultdict(dict)
    # No article text or new archive URLs leave this build. One URL counts once per issuer.
    signals = defaultdict(dict)
    cutoff = datetime.now(timezone.utc)

    references = defaultdict(dict)
    last_issuer = {}

    def include(key, stamp, url, category, kind):
        if key not in groups or not isinstance(url, str) or not isinstance(stamp, str):
            return
        try:
            u = urlsplit(url)
            if u.scheme != 'https' or not u.hostname or u.username or u.password:
                return
            parsed = datetime.fromisoformat(stamp)
            if parsed.tzinfo is None:
                if len(stamp) != 10:
                    return
                parsed = parsed.replace(tzinfo=timezone.utc)
            if parsed > cutoff:
                return
            date.fromisoformat(stamp[:10])
            stamp = parsed.astimezone(timezone.utc).date().isoformat()
        except (ValueError, OverflowError):
            return
        if not valid_link(url):
            return
        # A verified source wins over a mention. Reposts cannot renew its date.
        history = signals[groups[key]]
        entry = (kind == 'mention', stamp, kind, category if isinstance(category, str) else '')
        if url not in history or entry < history[url]:
            history[url] = entry

    for folder in ('news-store','news-universe'):
        for p in sorted((data / folder).glob('????-??.json')):
            for x in json.loads(p.read_text(encoding='utf8'))['items']:
                if (x.get('identityTier') in ('issuer_verified','named_reference') and
                        not any(x.get(k) for k in ('routine','duplicate','duplicateOf'))):
                    include(x.get('ticker'), x.get('published'), x.get('url'), x.get('category'),
                            'issuer' if x['identityTier'] == 'issuer_verified' else 'mention')
    for f in ('reviewed','latest'):
        p = data / ('unlisted-news-' + f + '-n41.json')
        for x in json.loads(p.read_text(encoding='utf8'))['items']:
            if f == 'reviewed' or (x.get('tier') == 'named reference' and
                                   str(x.get('url')).startswith('https://news.google.com/rss/articles/')):
                include('unlisted:'+str(x.get('company')), x.get('date'), x.get('url'), x.get('category'),
                        'announcement' if f == 'reviewed' and x.get('tier') == 'issuer announcement' else 'mention')
    # Use the same source and date for the timeline, freshness and topic summary.
    for issuer, items in signals.items():
        for url, (_, stamp, kind, category) in items.items():
            if kind == 'announcement':
                references[issuer][url] = (stamp, 'issuer')
            elif kind == 'issuer':
                last_issuer[issuer] = max(last_issuer.get(issuer, ''), stamp)
            periods[issuer][stamp[:7]] += 1
            # A shared reference alone does not establish a relationship.
            by_url[url][issuer] = stamp
            if category in ('Contracts', 'Capital & ownership', 'M&A', 'Earnings / results',
                            'Management', 'Guidance', 'Dividends', 'Partnerships', 'Financing',
                            'Customers', 'Products', 'Projects', 'Acquisitions', 'Funding',
                            'Financial results', 'Commercial deployments'):
                topics = research[issuer]['topics']
                topics[category] = topics.get(category, 0) + 1

    for url, hits in by_url.items():
        # Bound each group and the exported size. Ignore generic mass references.
        if 2 <= len(hits) <= 6:
            for issuer, stamp in hits.items():
                for other in hits:
                    if issuer != other:
                        research[issuer]['shared'].append({'id': other, 'date': stamp, 'url': url})
    for row in research.values():
        latest = {}
        for ref in sorted(row['shared'], key=lambda x: (x['date'], x['url']), reverse=True):
            latest.setdefault(ref['id'], ref)
        row['shared'] = list(latest.values())[:5]
    for issuer, items in signals.items():
        categories = research[issuer]['topics']
        summary = research[issuer]['evidence'] = {}
        for mention, stamp, _, category in items.values():
            signal = 'mention' if mention else 'issuer'
            group = summary.setdefault(signal, {'count': 0, 'latest': stamp})
            group['count'] += 1
            if stamp >= group['latest']:
                if stamp > group['latest']:
                    group.pop('topics', None)
                group['latest'] = stamp
                if isinstance(category, str) and category in categories:
                    group['topics'] = sorted(set(group.get('topics', [])) | {category})
    return {'schema':1, 'research':research,
            'coverage':evidence(data, directory, groups, references, last_issuer, cutoff.date()), 'generation':directory['generation'], 'payloadHash':directory['payloadHash'],
            'periods':{c['id']:dict(sorted(periods[c['id']].items())) for c in directory['companies']}}


def research_backlog(directory, history):
    """Private, deterministic work queue. No raw text, contact or public writes."""
    if not same_snapshot(directory, history):
        raise ValueError("Stale history")
    companies = directory["companies"]
    ids = {c["id"] for c in companies}
    coverage = history["coverage"]
    if len(ids) != len(companies) or ids != set(coverage):
        raise ValueError("Incomplete coverage")
    result = []
    for c in companies:
        key = c["id"]
        row = coverage[key]
        if "issuerUpdate" not in row["needs"]:
            continue
        mentioned = history["research"][key].get("evidence", {}).get("mention", {}).get("latest")
        # A filing lead is actionable but never a verified account or a news event.
        route = ("review_filing" if "filingReview" in row["needs"] else
                 "issuer_announcements" if c["kind"] == "unlisted" else
                 "exchange_disclosures" if c.get("isin") or row.get("registry") else
                 "resolve_listing")
        result.append(dict(id=key, route=route, kind=c["kind"], review=row["review"],
                           lastEvidence=row.get("lastEvidence"), mention=mentioned))
    return sorted(result, key=lambda x: (x["review"] != "missing", x["lastEvidence"] or "",
                                         x["route"] != "review_filing", x["id"]))


def filing_backlog(directory, history, links, references):
    """Keep ambiguous identities and other provisional filing leads separate from the exact joins."""
    from collections import defaultdict
    queue = research_backlog(directory, history)
    companies = {c["id"]: c for c in directory["companies"]}
    owners, by_listing, by_lei = defaultdict(set), defaultdict(list), defaultdict(set)
    for key, company in companies.items():
        for symbol in company["listingIds"]:
            if symbol:
                owners[symbol].add(key)
    for record in links:
        for symbol in record["listingIds"]:
            by_listing[symbol].append(record)
            by_lei[record["lei"]].update(owners.get(symbol, ()))
    for row in queue:
        key = row["id"]
        company = companies[key]
        row.update(filings=[], reviewRequired=True, previousRoute=row["route"])
        if company["kind"] != "listed":
            row["route"] = "issuer_announcements"
            continue
        listings = company["listingIds"]
        candidates = [rec for symbol in listings for rec in by_listing.get(symbol, ())]
        if not candidates:
            continue
        leis = {rec["lei"] for rec in candidates}
        exact = [rec for rec in candidates if company.get("isin") and company.get("mic")
                 and (rec["isin"], rec["mic"]) == (company["isin"], company["mic"])]
        if (len(leis) != 1 or len(exact) != 1 or any(len(owners[s]) != 1 for s in listings)
                or by_lei[exact[0]["lei"]] != {key}):
            row["route"] = "review_identity"
            continue
        lei = exact[0]["lei"]
        row.update(lei=lei, sourceDate=exact[0].get("sourceDate"), filings=references.get(lei, []))
        if row["filings"]:
            row["route"] = "review_index"
    return queue


def _annual_blocked(row):
    flags = {"superseded", "revoked", "withdrawn", "held", "void", "voided",
             "retracted", "duplicate", "amended", "restated", "blocked"}
    return (any(row.get(k, False) is not False for k in flags)
            or str(row.get("status", "")).strip().lower() in flags | {"hold"})


def annual_recovery(directory, published, links, as_of, *, retained=None, references=None):
    """Partition *all* listed issuers once, independently of recent issuer news.

    References are clean annual index locators, never substitutes for local facts.
    A missing archive/index is unknown, distinct from a checked empty collection.
    """
    from collections import Counter
    from exchange_identity import valid_isin
    from financial_history import _annual_receipts, _annual_facts
    from gleif_isin_lei import valid_lei

    cutoff = date.fromisoformat(as_of)
    companies = directory["companies"]
    issuers = {c["id"]: c for c in companies if c["kind"] == "listed"}
    if (len({c["id"] for c in companies}) != len(companies)
            or len(issuers) != directory["coverage"]["listed"]
            or any(c["kind"] not in ("listed", "unlisted") for c in companies)):
        raise ValueError("Inconsistent issuer population")
    owners, by_issuer, by_lei = {}, defaultdict(list), defaultdict(set)
    for key, c in issuers.items():
        if not c["listingIds"] or c["listingIds"][0] != key:
            raise ValueError("Missing primary listing")
        for listing in c["listingIds"]:
            if not listing or listing in owners:
                raise ValueError("Ambiguous listing")
            owners[listing] = key

    def owner(ids):
        keys = {owners.get(lid) for lid in ids}
        if None in keys or len(keys) != 1 or len(set(ids)) != len(ids):
            raise ValueError("Ambiguous annual set")
        return keys.pop()

    covered = set()
    for report in published:
        key = owner(report["listingIds"])
        if key in covered:
            raise ValueError("Duplicate annual set")
        covered.add(key)
        if report.get("issuerLei"):
            by_lei[report["issuerLei"]].add(key)
    for link in links:
        for lid in link["listingIds"]:
            key = owners.get(lid)
            by_lei[link["lei"]].add(key)
            if key is not None:
                by_issuer[key].append((lid, link))

    archive, claims = defaultdict(list), defaultdict(set)
    for row in retained if retained is not None else ():
        if not isinstance(row, dict) or not row.get("issuerLei") or not row.get("listingIds"):
            raise ValueError("Incomplete retained report")
        archive[row["issuerLei"]].append(row)
        for lid in row["listingIds"]:
            claims[owners.get(lid)].add(row["issuerLei"])
    rows = []
    for key in sorted(issuers.keys() - covered):
        company = issuers[key]
        detail = dict(id=key, route="missing_identity", reviewRequired=True)
        rows.append(detail)
        records = by_issuer[key]
        if not records:
            continue
        detail["route"] = "identity_conflict"
        primary = [r for lid, r in records if lid == key]
        if len(primary) != 1 or len({lid for lid, _ in records}) != len(records):
            continue
        target = primary[0]
        lei = target["lei"]
        if (not valid_lei(lei) or by_lei[lei] != {key}
                or not re.fullmatch("[A-Z0-9]{4}", company.get("mic") or "")
                or not valid_isin(company.get("isin")) or company["isin"] != target["isin"]
                or company["mic"] != target["mic"]
                or any(r["lei"] != lei or not day(r.get("sourceDate"), cutoff) for _, r in records)):
            continue
        detail.update(lei=lei, evidenceDate=target["sourceDate"])
        reports = archive[lei]
        locators = references.get(lei, []) if references is not None else None
        if claims[key] - {lei}:
            detail["route"] = "report_hold"
            continue
        if not reports:
            detail["route"] = ("archive_unavailable" if retained is None else
                               "reference_only" if locators else "report_missing")
            continue
        detail["route"] = "report_hold"
        if len(reports) != 1:
            continue
        report = reports[0]
        # Require the primary security itself. No sibling or secondary listing substitution.
        if (report.get("identityMatch") != "exact_isin_mic_figi_to_lei_unreviewed"
                or report["listingIds"] != [key] or report.get("mic", target["mic"]) != target["mic"]
                or report.get("isin", target["isin"]) != target["isin"]):
            continue
        receipts = _annual_receipts(report, as_of)
        if (not receipts or len(report["filings"]) != 1 or not _annual_facts(report)
                or any(_excluded(r) or _annual_blocked(r) for r in (report, *report["filings"]))):
            continue
        if locators is None:
            detail["route"] = "index_unavailable"
            continue
        url = next(iter(receipts))
        if (len(locators) != 1 or locators[0]["url"] != url
                or locators[0]["period"] != report["periodEnd"]
                or not day(locators[0]["indexed"], cutoff)
                or not report["periodEnd"] <= locators[0]["indexed"] <= receipts[url][1]):
            continue
        detail.update(route="review_stored", filing=url, period=report["periodEnd"])

    priority = ("review_stored", "index_unavailable", "reference_only", "report_hold",
                "archive_unavailable", "report_missing", "identity_conflict", "missing_identity")
    rows.sort(key=lambda r: (priority.index(r["route"]), r["id"]))
    totals = Counter(r["route"] for r in rows)
    return dict(asOf=as_of, listed=len(issuers), published=len(covered), gaps=len(rows),
                exactIdentity=sum("lei" in r for r in rows), routes=dict(totals), queue=rows,
                archiveChecked=retained is not None, indexChecked=references is not None,
                reviewable=totals["review_stored"] if retained is not None and references is not None else None,
                financialFactsPublished=0)


def retained_filings(plan, directory, reports, as_of):
    """Attach existing provisional references separately when live coverage is incomplete."""
    cutoff = date.fromisoformat(as_of)
    issuers = defaultdict(set)
    for company in directory["companies"]:
        for lid in company["listingIds"]:
            if lid:
                issuers[lid].add(company["id"])
    by_id = {row["id"]: row for row in plan}
    leads = defaultdict(set)
    for source in reports:
        if source.get("identityMatch") != "exact_isin_mic_figi_to_lei_unreviewed":
            continue
        keys = set().union(*(issuers.get(lid, set()) for lid in source.get("listingIds", ())))
        if len(keys) != 1:
            continue
        key, = keys
        row = by_id.get(key)
        if not row or row.get("kind") != "listed" or row["route"] == "review_identity":
            continue
        lei = source.get("issuerLei")
        period = day(source.get("periodEnd"), cutoff)
        if not period or not isinstance(lei, str) or not re.fullmatch("[A-Z0-9]{18}[0-9]{2}",lei):
            continue
        for filing in source.get("filings", ()):
            url = filing.get("url")
            published = day(filing.get("published"), cutoff)
            if (published and period <= published and isinstance(url, str)
                    and re.fullmatch(r"https://filings[.]xbrl[.]org/filing/"+lei+"-"+period.isoformat()+"-ESEF-[A-Z]{2}-[0-9]+", url)):
                leads[key].add((lei, period.isoformat(), published.isoformat(), url))
    for key, row in by_id.items():
        row["provisional"] = []
        ids = {x[0] for x in leads[key]}
        if row.get("lei"):
            ids.add(row["lei"])
        if len(ids) > 1:
            row.update(route="review_identity", filings=[])
            continue
        indexed = {f["url"] for f in row["filings"]}
        for lei, end, published, url in sorted(leads[key]):
            if url not in indexed:
                row["provisional"].append(dict(url=url, period=end, published=published, reviewRequired=True))
    return plan


INTELLIGENCE_LIMIT = 1_499_000
_FEED_TOPICS = frozenset((
    'Contracts', 'Capital & ownership', 'M&A', 'Earnings / results', 'Management',
    'Guidance', 'Dividends', 'Partnerships', 'Financing', 'Customers', 'Products',
    'Projects', 'Acquisitions', 'Funding', 'Financial results', 'Commercial deployments',
))


def _instant(value):
    """Only explicit UTC offsets or a calendar day. Never assume local time."""
    if not isinstance(value, str) or not re.fullmatch(
            r'\d{4}-\d\d-\d\d(?:T\d\d:\d\d:\d\d(?:\.\d+)?(?:Z|[+-]\d\d:\d\d))?', value):
        return None
    try:
        dt = datetime.fromisoformat(value)
        return dt.astimezone(timezone.utc) if dt.tzinfo else dt.replace(tzinfo=timezone.utc)
    except (ValueError, OverflowError):
        return None


def _excluded(row, *, review_date=None):
    # A positive identity tag must never override a separate restriction.
    flags = ('reviewRequired', 'requiresReview', 'reviewOnly', 'candidate', 'private',
             'privateOnly', 'restricted', 'pendingReview', 'needsReview', 'blocked',
             'privateLead', 'pending', 'unverified', 'reviewCandidate', 'requiresApproval')
    reviewed = row.get('reviewed', True)
    if reviewed is not True and not (review_date and day(reviewed, review_date)):
        return True
    if row.get('review', True) is not True and row.get('review') not in ('verified', 'approved', 'reviewed'):
        return True
    return (any(row.get(k, False) is not False for k in flags)
            or any(row.get(k, True) is not True for k in ('public', 'publishable', 'approved'))
            or row.get('visibility', 'public') != 'public'
            or any(k in row and row[k] not in ('approved', 'verified', 'reviewed', 'public', 'published')
                   for k in ('status', 'reviewStatus', 'publicationStatus', 'reviewState')))


def _kind(row, origin):
    if origin == 'listed':
        if row.get('identityTier') == 'issuer_verified' and row.get('type') == 'disclosure':
            return 'issuer_disclosure'
        if row.get('identityTier') == 'named_reference':
            return 'named_mention'
    elif origin == 'reviewed':
        if (row.get('tier'), row.get('dateType')) in (
                ('issuer announcement', 'announcement date'), ('issuer publication', 'publication date')):
            return 'issuer_disclosure'
    elif (row.get('tier') == 'named reference' and row.get('dateType') == 'reported publication time'
          and row['url'].startswith('https://news.google.com/rss/articles/')):
        return 'named_mention'
    return None


def intelligence(data, directory, now):
    """Public evidence pointers for the last seven UTC dates. No article text or URLs."""
    by_key, companies = {}, set()
    for c in directory['companies']:
        issuer = c['id']
        listed = c['kind'] == 'listed'
        ids = c['listingIds']
        if (not isinstance(issuer, str) or not issuer.strip() or issuer in companies
                or c['kind'] not in ('listed', 'unlisted') or not isinstance(ids, list)
                or listed != bool(ids) or (listed and issuer not in ids)
                or listed == issuer.startswith('unlisted:')):
            raise ValueError('inconsistent intelligence directory')
        companies.add(issuer)
        for key in c['listingIds'] or [issuer]:
            if (not isinstance(key, str) or not key.strip() or key in by_key
                    or (listed and key.startswith('unlisted:'))):
                raise ValueError('ambiguous intelligence mapping')
            by_key[key] = (issuer, listed)

    first = now.date() - timedelta(days=6)
    months = sorted({first.isoformat()[:7], now.date().isoformat()[:7]})
    found, withheld, inputs = {}, set(), {}

    def add(row, origin, rel, pos):
        listed = origin == 'listed'
        raw = row.get('ticker' if listed else 'company')
        if not isinstance(raw, str):
            return
        target = by_key.get(raw if listed else 'unlisted:' + raw)
        url = row.get('url')
        if not target or target[1] != listed or not valid_link(url) or any(ord(a) < 32 for a in url):
            return
        issuer = target[0]
        u = urlsplit(url)
        key = (issuer, u._replace(netloc=u.hostname, fragment='').geturl())
        kind = _kind(row, origin)
        if (_excluded(row) or row.get('identityTier') == 'review_candidate'
                or (not listed and 'identityTier' in row and
                    row['identityTier'] not in (('reviewed', 'issuer_verified') if origin == 'reviewed'
                                                else ('named_reference',)))):
            withheld.add(key)
            return
        if not kind or any(row.get(k) for k in ('routine', 'duplicate', 'duplicateOf')):
            return
        raw_stamp = row.get('published' if listed else 'date')
        dt = _instant(raw_stamp)
        if not dt or dt > now:
            return
        stamp = dt.date().isoformat() if len(raw_stamp) == 10 else dt.isoformat().replace('+00:00', 'Z')
        topic = row.get('category')
        if not isinstance(topic, str) or topic not in _FEED_TOPICS:
            topic = 'Other'
        # Preserve the earliest evidence within a tier. Prefer issuer sources to references.
        value = (kind == 'named_mention', dt, rel, pos, stamp, kind, topic)
        if key not in found or value < found[key]:
            found[key] = value

    def consume(rel, origin, clock=None):
        path = data / rel
        if not path.exists():
            inputs[rel] = {'status': 'unavailable'}
            return
        payload = path.read_bytes()
        doc = json.loads(payload)
        if _excluded(doc, review_date=now.date() if origin == "reviewed" else None) or not isinstance(doc.get('items'), list):
            inputs[rel] = {'status': 'unavailable'}
            return
        if origin != 'listed':
            clock = doc.get('reviewed' if origin == 'reviewed' else 'attemptedAt')
        dt = _instant(clock)
        inputs[rel] = {'status': 'available', 'sha256': hashlib.sha256(payload).hexdigest(),
                       'sourceDate': dt.date().isoformat() if dt and dt <= now else None}
        for pos, row in enumerate(doc['items']):
            if isinstance(row, dict):
                add(row, origin, rel, pos)

    for folder in ('news-store', 'news-universe'):
        index = data / folder / 'index.json'
        generated = json.loads(index.read_bytes()).get('generated') if index.exists() else None
        for month in months:
            consume(folder + '/' + month + '.json', 'listed', generated)
    for origin in ('reviewed', 'latest'):
        consume('unlisted-news-' + origin + '-n41.json', origin)

    items = []
    for key, (_, dt, rel, pos, stamp, kind, topic) in sorted(
            found.items(), key=lambda pair: (pair[1][1], pair[0]), reverse=True):
        if key in withheld or dt.date() < first:
            continue
        uid = hashlib.sha256(json.dumps(key, separators=(',', ':')).encode()).hexdigest()[:32]
        items.append({'id': uid, 'companyId': key[0], 'kind': kind, 'published': stamp,
                      'topic': topic, 'file': rel, 'row': pos})
    return {'schema': 1, 'generation': directory['generation'], 'payloadHash': directory['payloadHash'],
            'fromDate': first.isoformat(), 'throughDate': now.date().isoformat(),
            'inputs': inputs, 'eligible': len(items), 'truncated': False, 'items': items,
            'notice': 'UTC dates. Named mentions do not confirm events or links. '
                      'Source dates mark index generation, review or attempt, not publication. '
                      'Match directory generation and payloadHash. Resolve zero-based rows under data/ '
                      'only against matching input SHA-256.'}


ISSUER_DAILY_LIMIT = 950_000
_REVIEWED = 'unlisted-news-reviewed-n41.json'


def _daily_fields(pairs):
    if len(dict(pairs)) != len(pairs):
        raise ValueError('ambiguous issuer source')
    return dict(pairs)


def _daily_source(data, rel, meta, now):
    """Recheck the exact public bytes and the capture clock used for this build."""
    if meta.get('status') != 'available':
        return None
    payload = (data / rel).read_bytes()
    if hashlib.sha256(payload).hexdigest() != meta['sha256']:
        raise ValueError('issuer source changed during build')
    doc = json.loads(payload, object_pairs_hook=_daily_fields)
    rows = doc['items']
    if doc.get('truncated', False) is not False or not all(isinstance(r, dict) for r in rows):
        return None
    if rel == _REVIEWED:
        stamp = doc.get('reviewed')
    else:
        index = (data / rel).with_name('index.json')
        if not index.is_file():
            return None
        header = json.loads(index.read_bytes(), object_pairs_hook=_daily_fields)
        if (not isinstance(header, dict) or _excluded(header)
                or header.get('truncated', False) is not False):
            return None
        month = rel[-12:-5]
        if doc.get('month', month) != month:
            return None
        if 'months' in header:
            if not isinstance(header['months'], list):
                return None
            counts = [m.get('count') for m in header['months']
                      if isinstance(m, dict) and m.get('month') == month]
            if len(counts) != 1 or type(counts[0]) is not int or counts[0] != len(rows):
                return None
        stamp = header.get('generated')
    clock = _instant(stamp)
    if not clock or clock > now or clock.date().isoformat() != meta['sourceDate']:
        return None
    captured = clock.date().isoformat() if len(stamp) == 10 else clock.isoformat().replace('+00:00', 'Z')
    return rows, dict(meta, capturedAt=captured)


def _issuer_daily(data, directory, feed, now):
    """Project verified disclosure pointers only. Availability describes archive coverage
    through each source capture, never the absence of real-world news.
    """
    if (type(directory['generation']) is not int or directory['generation'] < 1
            or not isinstance(directory['payloadHash'], str)
            or not re.fullmatch('[0-9a-f]{64}', directory['payloadHash'])):
        raise ValueError('invalid issuer generation or hash')
    for company in directory['companies']:
        for key in [company['id'], *company['listingIds']]:
            if (key != key.strip() or not key.isprintable() or len(key) > 256
                    or key == 'unlisted:' or any(ch in key for ch in '<>"')):
                raise ValueError('invalid issuer identifier')
    owners = {key: c['id'] for c in directory['companies'] for key in c['listingIds']}
    positions = defaultdict(set)
    for item in feed['items']:
        if item['kind'] == 'issuer_disclosure':
            positions[item['file']].add(item['row'])
    inputs, sources, claims = {}, {}, defaultdict(set)
    uncertain = set()
    # Listed files are monthly. The reviewed archive spans the entire window.
    undated_sources = set()
    issuers = {c['id'] for c in directory['companies']}
    for rel, meta in feed['inputs'].items():
        if rel == 'unlisted-news-latest-n41.json':  # named mentions only
            continue
        source = _daily_source(data, rel, meta, now)
        if source is None:
            inputs[rel] = {'status': 'unavailable'}
            continue
        rows, inputs[rel] = source
        sources[rel] = {i: rows[i] for i in positions[rel]}
        listed = rel != _REVIEWED
        for row in rows:
            url = row.get('url')
            if _kind(row, 'listed' if listed else 'reviewed') != 'issuer_disclosure':
                continue
            published = _instant(row.get('published' if listed else 'date'))
            if published is None:
                undated_sources.add(rel)
            if not valid_link(url):
                continue
            parsed = urlsplit(url)
            key = parsed._replace(netloc=parsed.hostname, fragment='').geturl()
            if listed:
                listing = row.get('ticker')
                company = owners.get(listing) if isinstance(listing, str) else None
            else:
                listing, company = None, 'unlisted:' + str(row.get('company'))
            claims[key].add(company)
            mismatch = (company not in issuers or row.get('companyId', company) != company
                        or row.get('listingId', listing) != listing
                        or (listed and 'company' in row and row['company'] != company)
                        or (not listed and ('ticker' in row or not isinstance(row.get('company'), str))))
            if mismatch:
                claims[key].add(None)
            if published and (mismatch or published > _instant(inputs[rel]['capturedAt'])):
                uncertain.add((published.date().isoformat(), 'listed' if listed else 'unlisted'))

    result = {k: feed[k] for k in ('schema', 'generation', 'payloadHash', 'fromDate', 'throughDate')}
    result.update(inputs=inputs, truncated=False, days=[])
    for offset in range(7):
        day = (now.date() - timedelta(days=6-offset)).isoformat()
        entry = {'date': day}
        for group, files in (('listed', [f'{folder}/{day[:7]}.json' for folder in ('news-store', 'news-universe')]),
                             ('unlisted', [_REVIEWED])):
            if ((day, group) not in uncertain
                    and all(name not in undated_sources and name in sources
                            and inputs[name]['sourceDate'] >= day for name in files)):
                entry[group] = {'status': 'available', 'items': []}
            else:
                entry[group] = {'status': 'unavailable'}
        result['days'].append(entry)
    days = {entry['date']: entry for entry in result['days']}
    for item in feed['items']:
        if item['kind'] != 'issuer_disclosure':
            continue
        rel, pos = item['file'], item['row']
        listed = rel != _REVIEWED
        group = 'listed' if listed else 'unlisted'
        entry = days[item['published'][:10]]
        if entry[group]['status'] != 'available':
            continue
        if rel not in sources:
            entry[group] = {'status': 'unavailable'}
            continue
        row = sources[rel][pos]
        parsed = urlsplit(row['url'])
        key = parsed._replace(netloc=parsed.hostname, fragment='').geturl()
        capture = inputs[rel]['capturedAt']
        if (claims[key] != {item['companyId']} or _instant(item['published']) > _instant(capture)
                or (listed and rel[-12:-5] != item['published'][:7])):
            entry[group] = {'status': 'unavailable'}
            continue
        entry[group]['items'].append(dict(item, listingId=row['ticker'] if listed else None))

    def encode():
        return (json.dumps(result, sort_keys=True, separators=(',', ':')) + '\n').encode()

    payload = encode()
    if len(payload) > ISSUER_DAILY_LIMIT:
        result['truncated'] = True
        for entry in result['days']:
            for group in ('listed', 'unlisted'):
                entry[group] = {'status': 'unavailable'}
        payload = encode()
        if len(payload) > ISSUER_DAILY_LIMIT:
            raise ValueError('issuer metadata too large')
    return payload


def publish_intelligence(out, *, daily=False, now=None):
    data = out / 'data'
    directory, reg = _directory(data)
    coverage = directory["coverage"]
    listed = sum(c["kind"] == "listed" for c in directory["companies"])
    if (reg.get("signed") is not True or type(reg["generation"]) is not int
            or coverage.get("generation") != reg["generation"] or not reg["payloadHash"]
            or coverage.get("listed") != listed or coverage.get("unlisted") != coverage["total"] - listed):
        raise ValueError("intelligence registry inconsistent or unsigned")
    now = now or datetime.now(timezone.utc)
    result = intelligence(data, directory, now)
    if daily:
        for name in ('company-directory-v1.json', 'onboarding-registry.json'):
            json.loads((data / name).read_bytes(), object_pairs_hook=_daily_fields)
        companion = _issuer_daily(data, directory, result, now)
        result['issuerDailySha256'] = hashlib.sha256(companion).hexdigest()
    # Bound transfer size, not company selection. Report any omitted tail explicitly.
    def encode():
        return (json.dumps(result, sort_keys=True, separators=(',', ':')) + '\n').encode()
    payload = encode()
    if len(payload) > INTELLIGENCE_LIMIT:
        result['truncated'] = True
        items, result['items'] = result['items'], []
        used = len(encode())
        for item in items:
            used += len(json.dumps(item, separators=(',', ':'))) + bool(result['items'])
            if used > INTELLIGENCE_LIMIT:
                break
            result['items'].append(item)
        payload = encode()
        if len(payload) > INTELLIGENCE_LIMIT:
            raise ValueError('intelligence metadata too large')
    if daily:
        (data / 'company-issuer-daily-v1.json').write_bytes(companion)
    (data / 'company-intelligence-v1.json').write_bytes(payload)


def _directory(data):
    directory = json.loads((data / 'company-directory-v1.json').read_text(encoding='utf8'))
    reg = json.loads((data / 'onboarding-registry.json').read_text(encoding='utf8'))
    if (directory['generation'] != reg['generation'] or directory['payloadHash'] != reg['payloadHash']
            or directory['coverage'] != reg['companyCoverage'] or len(directory['companies']) != directory['coverage']['total']):
        raise ValueError('company directory out of sync')
    return directory, reg


def sync_evidence(data, directory, registry, history, now, *, primary_receipt=None):
    """Keep optional primary research outcomes private to the calling scan."""
    from news_universe import admission_order, universe

    if not same_snapshot(directory, history) or admission_order(directory, registry) is None:
        return None
    companies = directory["companies"]
    members = {member for c in companies for member in c.get("members", [])}
    if members != {r["id"] for r in registry.get("added", []) if r.get("status") == "enabled"}:
        return None

    def read(path):
        # Legacy scan envelopes without generations still require exact keys
        # and the same query fingerprint as the writer for individual outcomes.
        return _optional_input(data / path, directory)

    def unique(rows, field):
        found = {}
        for row in rows if isinstance(rows, list) else ():
            if isinstance(row, dict) and isinstance(row.get(field), str):
                key = row[field]
                found[key] = row if key not in found else None
        return found

    def stamp(raw, end):
        value = _instant(raw)
        return value if value and len(raw) > 10 and value <= end else None

    def observed(status, at):
        # Use the same seven-day window as the public news projection.
        if (now.date() - at.date()).days >= 7:
            status = "stale"
        return dict(status=status, at=at.isoformat().replace("+00:00", "Z"))

    def outcome(row, identity, generated, private_company=False):
        missing = {"status": "missing"}
        if not generated or not isinstance(row, dict) or row.get("identity") != hashlib.sha256(
                json.dumps(identity).encode()).hexdigest():
            return missing
        state = row.get("status")
        if _excluded({k:v for k,v in row.items() if k != "status"}):
            return missing
        if not private_company:
            attempted = stamp(row.get("attempted"), generated)
            if (not attempted or state not in ("complete", "retry", "needs_search_alias")
                    or state == "complete" and stamp(row.get("success"), attempted) != attempted):
                return missing
            return observed(state, attempted)
        states = {"provider_skipped_after_error": "deferred", "queued": "queued",
                  "provider_http_error": "retry", "unconfirmed": "retry",
                  "named_references_observed": "complete", "no_usable_results_or_unconfirmed": "complete"}
        if not isinstance(state, str) or state not in states:
            return missing
        result = observed(states[state], generated)
        success = stamp(row.get("lastSuccess"), generated)
        if states[state] == "complete":
            count = row.get("freshNamedReferences")
            if (success != generated or stamp(row.get("lastAttempt"), generated) != generated
                    or type(count) is not int or count < 0):
                return missing
            if result["status"] == "complete":
                if state == "no_usable_results_or_unconfirmed":
                    if count:
                        return missing
                    result["status"] = "no_usable_results"
                result["freshNamedReferences"] = count
        elif success:
            result["lastSuccess"] = success.isoformat().replace("+00:00", "Z")
        return result

    config = read("../watchlist.json")
    watch = unique(config.get("tickers"), "ticker")
    signals = read("signals.json")
    scanned = unique(signals.get("companies"), "ticker")
    scan_time = stamp(signals.get("generated"), now)
    index = read("news-universe/index.json")
    generated = stamp(index.get("generated"), now)
    primary = {}
    receipt = primary_receipt
    if scan_time and isinstance(receipt,dict) and "outcomes" in receipt:
        from sources import primary_search_states
        at = stamp(receipt.get("at"),now)
        if at and scan_time <= at and not _excluded({k:v for k,v in receipt.items() if k!="status"}):
            primary = primary_search_states(receipt, config.get("tickers"), config.get("extraLocales", []),
                                            signals["generated"], registry)
    rotation = index.get("rotation")
    rotating = set(rotation) if isinstance(rotation, list) and all(isinstance(k, str) for k in rotation) else set()
    if rotating and len(rotating) != len(rotation):
        rotating.clear()
    queries = index.get("queries", {})
    try:
        pool = {entry["id"]: entry for entry in universe(data.parent) if entry["id"] in rotating}
    except (KeyError, AttributeError, TypeError, ValueError):
        pool = {}  # no routing claim when the underlying inventory is invalid
    profiles = unique(read("unlisted-news-reviewed-n41.json").get("companies"), "id")
    latest = read("unlisted-news-latest-n41.json")
    attempted = stamp(latest.get("attemptedAt"), now)
    coverage = latest.get("coverage", {})
    result = {}
    for c in companies:
        key = c["id"]
        review = history["coverage"][key]["review"]
        if review not in ("missing", "aging", "recent"):
            return None
        row = result[key] = {"history": review}

        def matches(entry):
            if not entry or (entry.get("onboarding") and entry["onboarding"] not in c.get("members", [])):
                return False
            labels = [c.get("name"), *c.get("aliases", [])]
            aliases = entry.get("aliases", [])
            return (isinstance(entry.get("name"), str) and entry["name"] in labels
                    or isinstance(aliases, list) and any(isinstance(v, str) and v in labels for v in aliases))

        if c["kind"] == "unlisted":
            ident = key.removeprefix("unlisted:")
            profile = profiles.get(ident)
            if key.startswith("unlisted:") and matches(profile):
                identity = [profile.get("onboarding"), profile.get("aliases")]
                record = coverage.get(ident) if isinstance(coverage, dict) else None
                row["unlisted"] = outcome(record, identity, attempted, True)
            if primary:
                state = row.get("unlisted",{}).get("status","missing")
                if profile and not _excluded(profile):
                    aliases = profile.get("aliases")
                    if not isinstance(aliases,list) or not aliases or not all(isinstance(v,str) and v.strip() for v in aliases):
                        state = "needs_search_alias"
                else:
                    state = "missing"
                row["search"] = state
            continue
        for lid in c["listingIds"]:
            ticker = watch.get(lid)
            if matches(ticker):
                # Keep scan evidence separate from actual primary search outcomes.
                signal = scanned.get(lid)
                matched = (scan_time and signal and not _excluded(signal) and ticker.get("name")
                           and ticker["name"] == signal.get("name"))
                row.setdefault("primary", {})[lid] = (
                    observed("signal_observed", scan_time) if matched else {"status": "missing"})
                if (matched and lid in primary and not _excluded(ticker)
                        and all(signal.get(k,ticker.get(k)) == ticker.get(k) for k in ("onboarding","mic","isin")
                                if ticker.get(k))):
                    row["primary"][lid]["search"] = observed(primary[lid],scan_time)["status"]
            if matches(pool.get(lid)):
                identity = [pool[lid]["name"], pool[lid]["venue"]]
                record = queries.get(lid) if isinstance(queries, dict) else None
                row.setdefault("rotating", {})[lid] = outcome(record, identity, generated)
        if primary:
            # A missing class must not inherit another listing's result.
            states = []
            for lid in c["listingIds"]:
                main = row.get("primary", {}).get(lid)
                other = row.get("rotating", {}).get(lid)
                if main and not other:
                    states.append(main.get("search","missing"))
                elif other and not main:
                    states.append(other["status"])
                else:
                    states.append("missing")
            unique_states = set(states)
            if len(unique_states)==1:
                row["search"] = states[0]
            elif unique_states and unique_states <= {"complete","empty","nonempty"}:
                row["search"] = "complete"
            else:
                row["search"] = "partial" if states else "missing"
    return result


def primary_audit_summary(data, receipt, now):
    """Only aggregate counters may leave this scan. Prior queues retain their own dates."""
    from collections import Counter
    directory, registry = _directory(data)
    if not receipt:
        raise ValueError("No primary receipt")
    rows = sync_evidence(data, directory, registry, archive(data,directory), now, primary_receipt=receipt)
    if not rows or any("search" not in r for r in rows.values()):
        raise ValueError("Unreconciled primary search")
    return dict(companies=Counter(r["search"] for r in rows.values()),
                primary=Counter(item.get("search","missing") for r in rows.values()
                                for item in r.get("primary",{}).values()))


def with_sync(history, status, limit=1_499_000):
    """Optional metadata must never displace company history or produce a partial directory."""
    if status is not None:
        # Never export private search results even if handed the in-memory audit.
        if any("search" in row for row in status.values()):
            legacy = {}
            for key, row in status.items():
                copy = dict(row)
                copy.pop("search",None)
                if "primary" in copy:
                    copy["primary"] = {lid:{k:v for k,v in entry.items() if k!="search"}
                                       for lid,entry in copy["primary"].items()}
                legacy[key] = copy
            status = legacy
        candidate = json.dumps(dict(history, sync=status), sort_keys=True, separators=(',', ':')) + '\n'
        if len(candidate) <= limit:
            return candidate
    return json.dumps(history, sort_keys=True, separators=(',', ':')) + '\n'


def publish(out):
    data = out / 'data'
    directory, reg = _directory(data)
    path = data / 'company-history-v1.json'
    from company_arrivals import published, read_receipts
    result = archive(data, directory)
    result["addedAt"] = published(read_receipts(), reg, directory)
    # Preserve the existing reader contract before adding optional archive statistics.
    if len(json.dumps(result, sort_keys=True, separators=(',', ':'))) + 1 > 1499000:
        for row in result['research'].values():
            row.pop('evidence', None)
    # Keep the optional projection within the existing member reader's byte ceiling.
    for depth in (5, 3, 1, 0):
        for row in result['coverage'].values():
            row['sources'] = row['sources'][:depth]
        payload = json.dumps(result, sort_keys=True, separators=(',', ':')) + '\n'
        if len(payload) <= 1499000:
            break
    else:
        del result['coverage']
        payload = json.dumps(result, sort_keys=True, separators=(',', ':')) + '\n'
    if 'coverage' in result:
        status = sync_evidence(data, directory, reg, result, datetime.now(timezone.utc))
        payload = with_sync(result, status)
    path.write_bytes(payload.encode('utf8'))
