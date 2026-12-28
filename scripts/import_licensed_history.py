"""Import licensed daily price and freight history; never scrape or invent figures.

Input is a UTF-8 CSV with date,close,volume (equity) or date,value (freight)
plus an explicit JSON entitlement manifest supplied by the data owner/provider.
The manifest MUST grant public redistribution for stockwatch; private analytics
rights are insufficient. Imported data retains source, rights and fetch date.
"""
from __future__ import annotations
import argparse,csv,json,math,re
from datetime import date,datetime,timezone
from pathlib import Path
from urllib.parse import urlsplit
from tempfile import NamedTemporaryFile
ROOT=Path(__file__).resolve().parents[1]

BASIS = ('raw', 'split_only', 'dividend_inclusive', 'unknown')
SECURITY = ('mic', 'isin', 'providerSymbol', 'listingId')
GRANT_FIELDS = ('publicDisplay', 'publicDisplayPermitted', 'historicalStorage',
                'identityReviewed', 'reviewed', 'approved', 'public', 'publishable',
                'rawRedistributionPermitted', 'publicRawRedistribution', 'derivedAnalytics',
                'validFrom', 'validThrough')
RESTRICTIONS = ('private', 'restricted', 'reviewRequired', 'evaluationOnly', 'revoked',
                'held', 'blocked', 'pendingReview', 'privateOnly', 'unverified')
# Weekend checks only for the regular markets handled by the existing scanner.
# Neither this check nor the absence of a bar establishes a holiday.
WEEKDAYS = {'XOSL', 'XSTO', 'XHEL', 'XCSE', 'XNYS', 'XNAS', 'XLON', 'XETR'}


def strict_json(path):
    def unique(pairs):
        obj = dict(pairs)
        if len(obj) != len(pairs):
            raise ValueError('Duplicate metadata field')
        return obj
    if path.is_symlink() or path.parent.is_symlink():
        raise ValueError('Unexpected history link')
    doc = json.loads(path.read_text(encoding='utf8'), object_pairs_hook=unique)
    if not isinstance(doc, dict):
        raise ValueError('Invalid history object')
    return doc


def clean(value):
    return isinstance(value, str) and bool(value) and value == value.strip() and value.isprintable()


def public_url(value):
    if not clean(value) or re.search(r'[\s\\<>]', value):
        return False
    try:
        ref = urlsplit(value)
        return (ref.scheme == 'https' and bool(ref.hostname) and ref.port in (None, 443)
                and '@' not in ref.netloc and not ref.query and not ref.fragment)
    except ValueError:
        return False


def canonical_date(value):
    if not isinstance(value, str):
        raise ValueError('Missing date')
    stamp = date.fromisoformat(value)
    if stamp.isoformat() != value:
        raise ValueError('Expected YYYY-MM-DD')
    return stamp


def rights(doc, source, *, reference=False):
    if (not clean(doc.get(source)) or not public_url(doc.get('sourceUrl'))
            or not public_url(doc.get('licenseReference'))):
        raise ValueError('Provider and public HTTPS references required')
    today = datetime.now(timezone.utc).date()
    if (('validFrom' in doc and canonical_date(doc['validFrom']) > today) or
            ('validThrough' in doc and canonical_date(doc['validThrough']) < today)):
        raise ValueError('History grant outside validity period')
    for field in RESTRICTIONS:
        if doc.get(field, False) is not False:
            raise ValueError('History not cleared for publication')
    for field in ('publicDisplay', 'publicDisplayPermitted', 'historicalStorage',
                  'identityReviewed', 'reviewed', 'approved', 'public', 'publishable'):
        if doc.get(field, True) is not True:
            raise ValueError('Conflicting history grant')
    if (doc.get('visibility','public') != 'public' or
            doc.get('reviewStatus','approved') not in ('approved','reviewed','verified')):
        raise ValueError('History requires review')
    raw = doc.get('redistributionPermitted')
    if type(raw) is not bool or (not raw and not reference):
        raise ValueError('Explicit redistribution rights required')
    if any(doc.get(field, raw) is not raw for field in ('rawRedistributionPermitted','publicRawRedistribution')):
        raise ValueError('Conflicting redistribution rights')
    if not raw and (doc.get('publicDisplayPermitted') is not True or doc.get('rawRedistributionPermitted') is not False):
        raise ValueError('Explicit display rights required')
    derived = doc.get('derivedResearchPermitted', False)
    if type(derived) is not bool or (derived and doc.get('derivedAnalytics', True) is not True):
        raise ValueError('Invalid research rights')
    return raw


def adjustment_basis(doc):
    if doc.get('priceType','end_of_day') != 'end_of_day' or doc.get('assetType','equity') != 'equity':
        raise ValueError('Daily equity observations only')
    adjusted = doc.get('adjusted')
    if (type(adjusted) is not bool or not clean(doc.get('currency'))
            or not re.fullmatch('[A-Z]{3}', doc['currency'])):
        raise ValueError('Equity prices require currency and explicit adjustment status')
    # A legacy adjusted flag alone never proves a dividend or split treatment.
    basis = doc.get('adjustmentBasis', 'unknown' if adjusted else 'raw')
    if (basis not in BASIS or (basis == 'raw') == adjusted
            or any(doc.get(k, basis) != basis for k in ('priceBasis','adjustmentType','basis'))):
        raise ValueError('Invalid or conflicting adjustment basis')
    return basis


def security(doc, expected=()):
    for field in SECURITY:
        if field in doc and not clean(doc[field]):
            raise ValueError('Invalid security identifier')
    if 'mic' in doc and not re.fullmatch('[A-Z0-9]{4}', doc['mic']):
        raise ValueError('Invalid venue')
    if 'isin' in doc and not re.fullmatch('[A-Z]{2}[A-Z0-9]{9}[0-9]', doc['isin']):
        raise ValueError('Invalid security identifier')
    if expected and 'listingId' in doc:
        ids = {row[k] for row in expected for k in ('listingId','onboarding') if row.get(k)}
        if ids != {doc['listingId']}:
            raise ValueError('No exact listing ID match for this ticker')
    identity = {k:doc[k] for k in SECURITY if k in doc}
    for record in expected:
        for field in ('mic', 'isin', 'currency'):
            val = record.get(field)
            if val and val != identity.get(field, doc.get(field, val)):
                raise ValueError('Conflicting security identity or currency')
            if val and field != 'currency':
                identity[field] = val
    if 'listingId' in identity and 'mic' in identity:
        pair = identity['listingId'].split(':')
        if len(pair) < 2 or pair[-2] != identity['mic']:
            raise ValueError('Listing and venue disagree')
    return identity


def equity_universe(root):
    universe = {}
    if (root/'watchlist.json').exists():
        for row in strict_json(root/'watchlist.json')['tickers']:
            if row['ticker'] in universe:
                raise ValueError('Ambiguous watchlist identity')
            universe[row['ticker']] = [row]
    if (root/'data/context.json').exists():
        for row in strict_json(root/'data/context.json').get('shareClasses', []):
            for field in ('a','b'):
                if row.get(field):
                    universe.setdefault(row[field], []).append({'currency':row.get('currency')})
    return universe


def checked_bars(series, doc, field='close'):
    mic = doc.get('mic')
    if not isinstance(series, list) or not series:
        raise ValueError('Missing historical observations')
    today = datetime.now(timezone.utc).date()
    result = {}
    for bar in series:
        if not isinstance(bar, dict):
            raise ValueError('Invalid bar')
        stamp = canonical_date(bar.get('date'))
        if stamp > today or (mic in WEEKDAYS and stamp.weekday() >= 5):
            raise ValueError('Invalid observation date')
        if bar['date'] in result:
            raise ValueError('Duplicate historical observation')
        value, volume = bar.get(field), bar.get('volume')
        if type(value) not in (int,float) or not 0 < value < 2**53:
            raise ValueError('Invalid price')
        if volume is not None and (type(volume) is not int or not 0 <= volume < 2**53):
            raise ValueError('Invalid volume')
        for key in (*SECURITY, 'ticker', 'currency', 'adjusted', 'adjustmentBasis', 'source',
                    'sourceUrl', 'licenseReference', 'priceType', 'derivedResearchPermitted',
                    'redistributionPermitted', *GRANT_FIELDS):
            # A row cannot grant or deny a right different from its series.
            if key in bar and (bar[key] != doc.get(key) or type(bar[key]) is not type(doc.get(key))):
                raise ValueError('Observation metadata differs from series')
        if field == 'close' and any(bar.get(k, doc.get('adjustmentBasis')) != doc.get('adjustmentBasis')
                                    for k in ('basis','priceBasis','adjustmentType')):
            raise ValueError('Contradictory observation basis')
        if any(bar.get(k, False) is not False for k in RESTRICTIONS):
            raise ValueError('Uncleared observation')
        if bar.get('sessionComplete', True) is not True:
            raise ValueError('Unconfirmed observation')
        result[bar['date']] = bar
    return result


def valid_manifest(m, asset):
    if m.get('assetType') != asset:
        raise ValueError('Unrecognized history grant')
    rights(m, 'provider')
    if asset == 'equity':
        fields = {'assetType','provider','sourceUrl','licenseReference','redistributionPermitted',
                  'ticker','currency','adjusted','adjustmentBasis','derivedResearchPermitted',
                  'priceType', *SECURITY, *GRANT_FIELDS, *RESTRICTIONS}
        if set(m) - fields:
            raise ValueError('Unsupported equity metadata requires review')
        adjustment_basis(m)
    elif not m.get('unit'):
        raise ValueError('Freight history requires an explicit unit')

def import_csv(root, csv_path, manifest_path):
    m = strict_json(Path(manifest_path))
    asset = m.get('assetType')
    if asset not in ('equity', 'freight'):
        raise ValueError('Unknown asset type')
    valid_manifest(m, asset)
    equity = asset == 'equity'
    key = m.get('ticker' if equity else 'routeCode')
    if not isinstance(key, str) or not re.fullmatch(r'[A-Za-z0-9.\-_=^]{1,40}', key):
        raise ValueError('Invalid ticker/route')
    payload = dict(source=m['provider'], sourceUrl=m['sourceUrl'], licenseReference=m['licenseReference'],
                   redistributionPermitted=True, updated=datetime.now(timezone.utc).isoformat(timespec='seconds'))
    for field in ('validFrom', 'validThrough'):
        if field in m:
            payload[field] = m[field]
    if equity:
        universe = equity_universe(root)
        if key not in universe:
            raise ValueError('Ticker not on watchlist or supported A/B pair')
        payload.update({k:m[k] for k in (*GRANT_FIELDS, 'priceType') if k in m})
        payload.update(ticker=key, currency=m['currency'], adjusted=m['adjusted'],
                       adjustmentBasis=adjustment_basis(m),
                       derivedResearchPermitted=m.get('derivedResearchPermitted',False),
                       **security(m, universe[key]))
    else:
        routes = strict_json(root/'data/freight-routes.json')['routes']
        route = next((r for r in routes if r['code'] == key), None)
        if not route or route['unit'] != m['unit']:
            raise ValueError('Route code or unit differs from official catalog')
        payload.update(code=key, unit=m['unit'])

    field, price = ('bars','close') if equity else ('observations','value')
    series = []
    with Path(csv_path).open(encoding='utf-8-sig', newline='') as f:
        reader = csv.DictReader(f, strict=True)
        headers = reader.fieldnames or []
        allowed = {'date', price} | ({'volume'} if equity else set())
        if len(headers) != len(set(headers)) or not {'date',price} <= set(headers) <= allowed:
            raise ValueError('Invalid history columns')
        for row in reader:
            if None in row or None in row.values():
                raise ValueError('Invalid historical observation')
            value = float(row[price])
            if not math.isfinite(value) or (equity and round(value,8) != value):
                raise ValueError('Unrepresentable price precision')
            entry = {'date':row['date'], price:round(value,8)}
            if equity:
                volume = row.get('volume','').strip()
                entry['volume'] = int(volume) if volume else None
            series.append(entry)
    if len(series) < 3:
        raise ValueError('Need at least 3 real dated observations')
    incoming = checked_bars(series, payload, price)

    data = root/'data'/('history' if equity else 'freight-history')
    dest = data/(key+'.json')
    if data.is_symlink() or data.parent.is_symlink() or dest.is_symlink():
        raise ValueError('Unexpected history link')
    if dest.exists():
        previous = strict_json(dest)
        rights(previous, 'source')
        if equity:
            previous['adjustmentBasis'] = adjustment_basis(previous)
            previous.setdefault('derivedResearchPermitted', False)
            if previous['adjustmentBasis'] == 'unknown':
                raise ValueError('Unknown adjustment basis requires review before merging')
        fixed = (set(previous) | set(payload)) - {field, 'updated'}
        if any(previous.get(k) != payload.get(k) or type(previous.get(k)) is not type(payload.get(k))
               for k in fixed):
            raise ValueError('Existing history has different identity, source, adjustment or licence; separate review required')
        prior = checked_bars(previous.get(field), previous, price)
        for stamp, observation in incoming.items():
            if stamp in prior and prior[stamp] != observation:
                raise ValueError('Conflicting historical observation; review correction before importing: '+stamp)
        incoming = {**prior, **incoming}
    payload[field] = [incoming[stamp] for stamp in sorted(incoming)]
    data.mkdir(exist_ok=True, parents=True)
    with NamedTemporaryFile(mode='w', dir=data, delete=False, encoding='utf8') as f:
        temp = Path(f.name)
        json.dump(payload, f, ensure_ascii=False, indent=2, allow_nan=False)
        f.write('\n')
    temp.replace(dest)
    return dest

if __name__=='__main__':
    parser=argparse.ArgumentParser();parser.add_argument('csv');parser.add_argument('manifest');a=parser.parse_args()
    print(import_csv(ROOT, a.csv, a.manifest))
