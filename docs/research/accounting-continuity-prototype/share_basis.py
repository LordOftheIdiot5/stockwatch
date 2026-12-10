"""Synthetic share-basis review. Never adjusts or publishes a financial fact."""
from datetime import date
from fractions import Fraction
import re


def result(reason, **extra):
    return dict(decision='synthetic_review_candidate' if reason == 'matched' else 'hold',
                reason=reason, productionAuthorized=False, adjustmentAuthorized=False,
                valuationAuthorized=False, **extra)


def day(x):
    if not isinstance(x, str) or not re.fullmatch(r'\d{4}-\d{2}-\d{2}', x):
        raise ValueError('date')
    return date.fromisoformat(x)


def exact(x):
    if not isinstance(x, str) or not re.fullmatch(r'-?\d{1,24}(?:\.\d{1,12})?', x):
        raise ValueError('decimal')
    return Fraction(x)


def review_eps(numerator, denominator, cutoff):
    """Exact synthetic quotient, not an issuer EPS restatement or valuation."""
    try:
        facts = (numerator, denominator)
        if any(type(f) is not dict or f.get('dataset') != 'synthetic' for f in facts):
            return result('non_synthetic')
        keys = ('issuer', 'lineage', 'perimeter', 'shareClass', 'start', 'end', 'filing', 'filed', 'basis', 'epsKind')
        if any(not isinstance(f.get(k), str) or not f[k].strip() for f in facts for k in keys):
            return result('missing_identity')
        if any(numerator[k] != denominator[k] for k in keys):
            return result('identity_or_basis_mismatch')
        n, d = facts
        if n['basis'] not in ('as_reported', 'issuer_represented') or n['epsKind'] not in ('basic', 'diluted'):
            return result('unsupported_basis')
        if any(f.get('adjustmentRequested') is not False for f in facts):
            return result('adjustment_not_permitted')
        expected = 'ordinary_profit_attributable' if n['epsKind'] == 'basic' else 'diluted_profit_attributable'
        if n.get('concept') != expected or d.get('concept') != 'weighted_average_' + n['epsKind'] + '_shares':
            return result('wrong_numerator_or_denominator')
        if any(f.get('precision') != 'exact' or f.get('scale') != '1' for f in facts):
            return result('rounded_or_scaled_fact')
        if not isinstance(n.get('unit'), str) or not re.fullmatch(r'[A-Z]{3}', n['unit']) or d.get('unit') != 'shares':
            return result('wrong_unit')
        if not day(n['start']) <= day(n['end']) <= day(n['filed']) <= day(cutoff):
            return result('invalid_period_or_cutoff')
        a, b = exact(n['value']), exact(d['value'])
        if b <= 0:
            return result('nonpositive_denominator')
        if n['epsKind'] == 'diluted' and a < 0:
            return result('loss_dilution_requires_review')
        q = a / b
        return result('matched', quotient=dict(numerator=str(q.numerator), denominator=str(q.denominator), unit=n['unit']+'/share'))
    except (KeyError, TypeError, ValueError, OverflowError):
        return result('malformed_input')


def review_outstanding(fact, cutoff):
    """Point-in-time issued less treasury; never a weighted EPS denominator."""
    try:
        if type(fact) is not dict or fact.get('dataset') != 'synthetic':
            return result('non_synthetic')
        if any(not isinstance(fact.get(k), str) or not fact[k].strip() for k in ('issuer','shareClass','filing')):
            return result('missing_identity')
        if fact.get('precision') != 'exact' or fact.get('unit') != 'shares' or fact.get('scale') != '1':
            return result('rounded_or_scaled_fact')
        if not day(fact['asOf']) <= day(fact['filed']) <= day(cutoff):
            return result('invalid_period_or_cutoff')
        i, t = fact['issued'], fact['treasury']
        if type(i) is not int or type(t) is not int or not 0 <= t <= i <= 10**24:
            return result('invalid_share_counts')
        return result('matched', outstanding=i-t, eligibleAsEpsDenominator=False)
    except (KeyError, TypeError, ValueError, OverflowError):
        return result('malformed_input')
