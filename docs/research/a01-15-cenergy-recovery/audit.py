from decimal import Decimal, InvalidOperation


def compare(original, displayed, multiplier, *, same_context, approximate=False):
    """Statement comparison, not permission to correct or publish."""
    if type(multiplier) is not int or multiplier not in (1, 1000, 1000000, 1000000000):
        raise ValueError('unsupported display unit')
    try:
        a, b = Decimal(str(original)), Decimal(str(displayed))
    except InvalidOperation as exc:
        raise ValueError('invalid amount') from exc
    if not a.is_finite() or not b.is_finite():
        raise ValueError('nonfinite amount')
    if not same_context:
        return 'context_hold'
    if a == b * multiplier:
        return 'exact_display_match'
    precision = Decimal(10) ** b.as_tuple().exponent
    if abs(a - b * multiplier) <= precision * multiplier / 2:
        return 'rounding_consistent'
    return 'approximate_difference_hold' if approximate else 'discrepancy_hold'


def fcf(ocf, ppe, intangibles):
    if ppe is None or intangibles is None or ocf is None:
        raise ValueError('missing cash flow component')
    if ppe < 0 or intangibles < 0:
        raise ValueError('expected positive cash purchase magnitudes')
    return ocf - ppe - intangibles


def unique(rows):
    keys = set()
    for row in rows:
        key = tuple(row[k] for k in ('metric', 'periodStart', 'periodEnd', 'scope', 'currency'))
        if key in keys:
            raise ValueError('duplicate observation')
        if row.get('commercialUseAuthorized') is not False:
            raise ValueError('authorization must remain false')
        keys.add(key)
    return len(keys)
