from decimal import Decimal


def compare(retained, display, unit, same_context=True):
    if unit not in (1, 1000, 1000000) or type(unit) is not int:
        raise ValueError('unit')
    a, b = Decimal(str(retained)), Decimal(str(display))
    if not a.is_finite() or not b.is_finite():
        raise ValueError('nonfinite')
    if same_context is not True:
        return 'context_hold'
    v = b * unit
    if a == v:
        return 'exact_display_match'
    if abs(a-v) <= (Decimal(10)**b.as_tuple().exponent)*unit/2:
        return 'rounding_consistent'
    return 'difference_hold'


def revision(old, new):
    keys = ('issuer', 'metric', 'period', 'currency', 'scope')
    if any(old[k] != new[k] for k in keys):
        raise ValueError('incompatible context')
    if new['published'] <= old['published']:
        raise ValueError('chronology')
    return {'old': dict(old), 'new': dict(new), 'correctionAuthorized': False}


def fcf(ocf, ppe, intangible):
    if None in (ocf, ppe, intangible) or min(ppe, intangible) < 0:
        raise ValueError('missing or invalid cash purchases')
    return ocf-ppe-intangible


def unique(rows):
    keys = set()
    for row in rows:
        key = (row['issuer'], row['metric'], row['period'])
        if key in keys or row.get('publicationAuthorized') is not False:
            raise ValueError('duplicate or unauthorized')
        keys.add(key)
    return len(keys)
