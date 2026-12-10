"""Deterministic review-edition manifest and inventory-only daily comparison."""
from datetime import date, datetime, timedelta
from hashlib import sha256
import json
import re
from financial_briefing import build, DAY, STAGE

METHOD = 'b04-financial-inventory-v1'
METRICS = {'SEC': ('issuers', 'listingReferences', 'retainedObservations'),
           'BRREG': ('issuers', 'accounts', 'observations', 'missing')}


def canonical(value):
    return (json.dumps(value, sort_keys=True, separators=(',', ':'), ensure_ascii=True, allow_nan=False) + '\n').encode('ascii')


def digest(raw):
    return sha256(raw).hexdigest()


def day(value):
    if type(value) is not str or not re.fullmatch(r'\d{4}-\d{2}-\d{2}', value):
        raise ValueError('date')
    return date.fromisoformat(value)


def hexid(value, size=64):
    return type(value) is str and re.fullmatch('[a-f0-9]{%d}' % size, value) and value != '0'*size


def create_review_edition(sec_bytes, brreg_bytes):
    report = build(sec_bytes, brreg_bytes, DAY)
    if report['status'] != 'review_candidate':
        raise ValueError('incomplete input review')
    sources = {}
    for name, row in report['sources'].items():
        cohort = None
        if name == 'SEC':
            entries = json.loads(sec_bytes)['issuers']
            cohort = digest(canonical(sorted((cik, sorted(r['listingIds'])) for cik,r in entries.items())))
        sources[name] = dict(indexSha256=row['indexSha256'], cohortSha256=cohort,
            sourceClock=row['lastAttempt'] if name == 'SEC' else row['retrievedDate'],
            counts={k: row[k] for k in METRICS[name]})
    return canonical(dict(schemaVersion=1, kind='retained_review', method=METHOD, reviewDate=DAY,
        stage=STAGE, reportSha256=digest(canonical(report)), sources=sources,
        productionAuthorized=False, publicationAuthorized=False))


def load_pinned(raw, expected):
    if type(raw) is not bytes or len(raw) > 16384 or not hexid(expected) or digest(raw) != expected:
        raise ValueError('edition pin mismatch')
    x = json.loads(raw)
    if canonical(x) != raw or set(x) != {'schemaVersion','kind','method','reviewDate','stage','reportSha256','sources','productionAuthorized','publicationAuthorized'}:
        raise ValueError('noncanonical edition')
    if (type(x['schemaVersion']) is not int or x['schemaVersion'] != 1 or x['kind'] not in ('retained_review','synthetic') or x['method'] != METHOD or not hexid(x['stage'],40) or not hexid(x['reportSha256']) or x['productionAuthorized'] is not False or x['publicationAuthorized'] is not False or set(x['sources']) != set(METRICS)):
        raise ValueError('edition scope')
    edition_day = day(x['reviewDate'])
    for name,r in x['sources'].items():
        if set(r) != {'indexSha256','cohortSha256','sourceClock','counts'} or not hexid(r['indexSha256']) or (r['cohortSha256'] is not None and not hexid(r['cohortSha256'])):
            raise ValueError('source identity')
        clock = r['sourceClock']
        observed = datetime.strptime(clock, '%Y-%m-%dT%H:%M:%SZ').date() if name == 'SEC' else day(clock)
        if observed > edition_day or set(r['counts']) != set(METRICS[name]) or any(type(v) is not int or not 0 <= v <= 10**12 for v in r['counts'].values()):
            raise ValueError('source clock or counts')
    return x


def compare_daily(previous, current, previous_pin, current_pin):
    """Pins must originate from an independent approved review register, not the inputs."""
    out = dict(status='hold', dailyInventoryDelta=None, weeklyChange=None,
               productionAuthorized=False, publicationAuthorized=False)
    if previous is None or previous_pin is None:
        return out | dict(reason='prior_accepted_edition_unavailable')
    try:
        a,b = load_pinned(previous, previous_pin), load_pinned(current, current_pin)
        if a['kind'] != b['kind'] or day(a['reviewDate'])+timedelta(days=1) != day(b['reviewDate']):
            return out | dict(reason='incompatible_or_nonadjacent_editions')
        rows = {}
        for name in METRICS:
            p,q = a['sources'][name],b['sources'][name]
            if q['sourceClock'] < p['sourceClock']:
                rows[name] = dict(status='source_clock_regressed')
            elif p['indexSha256'] == q['indexSha256'] and p != q:
                rows[name] = dict(status='inconsistent_index_identity')
            elif not p['cohortSha256'] or p['cohortSha256'] != q['cohortSha256']:
                rows[name] = dict(status='cohort_unverified_or_changed')
            else:
                rows[name] = dict(status='net_inventory_delta', counts={k:q['counts'][k]-p['counts'][k] for k in METRICS[name]})
        return out | dict(status='review_only', reason='inventory_not_financial_events', dailyInventoryDelta=rows)
    except (ValueError, TypeError, KeyError, AttributeError, OverflowError):
        return out | dict(reason='invalid_edition_evidence')
