"""B04 offline briefing preview from two exact, accepted financial index files."""
from hashlib import sha256
from html import escape
import json

STAGE = '0c88057b604086e90361027256cc36366e0a1926'
DAY = '2026-12-10'
SEC_PIN = '0e67e5d0de1b9e858835cf0c242b8d52cf31d034a8ae7028183776b3e42de8fd'
BRREG_PIN = 'd3492b96a6b3f439e679459e467790990aa8a05ed98d01d7a65e778a427f5af0'


def pinned(raw, digest):
    if type(raw) is not bytes or sha256(raw).hexdigest() != digest:
        raise ValueError('index revision mismatch')
    return json.loads(raw)


def count(n):
    if type(n) is not int or n < 0:
        raise ValueError('invalid count')
    return n


def build(sec_bytes, brreg_bytes, review_date):
    """Fixed review edition, not current collection or a historical replay."""
    report = dict(scope='offline_financial_inventory_review', stage=STAGE,
                  reviewDate=review_date if type(review_date) is str else None,
                  status='hold', sources={}, dailyChange=None, weeklyChange=None,
                  combinedIssuerCount=None, valuation=None, organicGrowth=None,
                  productionAuthorized=False, publicationAuthorized=False)
    if review_date != DAY:
        report['reason'] = 'unsupported_review_date'
        return report
    try:
        s = pinned(sec_bytes, SEC_PIN)
        rows = s['issuers']
        listings = [x for r in rows.values() for x in r['listingIds']]
        if (len(rows) != 56 or len(listings) != len(set(listings)) or
                any(r['status'] != 'ok' for r in rows.values())):
            raise ValueError('index scope')
        n = sum(count(r['records']) for r in rows.values())
        if n != 33341:
            raise ValueError('index total')
        report['sources']['SEC'] = dict(status='exact_index_verified',
            indexSha256=SEC_PIN, lastAttempt=s['lastAttempt'], issuers=len(rows),
            listingReferences=len(listings), retainedObservations=n,
            source=s['sourceUrl'])
    except (ValueError, TypeError, KeyError, AttributeError):
        report['sources']['SEC'] = dict(status='unavailable')
    try:
        b = pinned(brreg_bytes, BRREG_PIN)
        keys = ('issuers', 'accounts', 'observations', 'missing')
        totals = {k: sum(count(r[k]) for r in b['batches']) for k in keys}
        if len({r['path'] for r in b['batches']}) != 5 or totals != b['totals']:
            raise ValueError('batch totals')
        report['sources']['BRREG'] = dict(status='exact_index_verified',
            indexSha256=BRREG_PIN, retrievedDate=b['retrievedDate'],
            batches=len(b['batches']), licence=b['licence'], **totals)
    except (ValueError, TypeError, KeyError, AttributeError):
        report['sources']['BRREG'] = dict(status='unavailable')
    if all(v['status'] == 'exact_index_verified' for v in report['sources'].values()):
        report['status'] = 'review_candidate'
    report['limitations'] = [
        'Index inventory only; independent corpus audit recorded in PR 534 comment 7591693655.',
        'Not a current source health check, issuer overlap reconciliation or verified price coverage.',
        'No earlier accepted edition supplied; daily and weekly changes unavailable.',
        'Comparable performance, TTM, valuation and investment rankings not authorized.'
    ]
    return report


def render(sec_bytes, brreg_bytes, review_date):
    r = build(sec_bytes, brreg_bytes, review_date)
    e = lambda x: escape(str(x), quote=True)
    rows = []
    for name, source in r['sources'].items():
        if source['status'] != 'exact_index_verified':
            rows.append(f'<p>{e(name)}: unavailable; counts withheld.</p>')
        elif name == 'SEC':
            rows.append(f'<p>SEC: {e(source["issuers"])} issuer references; {e(source["retainedObservations"])} retained observations. Index last attempt: {e(source["lastAttempt"])}.</p>')
        else:
            rows.append(f'<p>BRREG: {e(source["issuers"])} issuers; {e(source["accounts"])} accounts; {e(source["observations"])} non-null observations; {e(source["missing"])} missing values. Retrieved date: {e(source["retrievedDate"])}.</p>')
    notes = ''.join(f'<li>{e(x)}</li>' for x in r.get('limitations', []))
    return (f'<section id="financial-inventory-review"><h2>Financial evidence inventory — offline review</h2>'
            f'<p>Review date: {e(r["reviewDate"])}. Status: {e(r["status"])}. Not approved for publication.</p>'
            + ''.join(rows) + f'<ul>{notes}</ul></section>')
