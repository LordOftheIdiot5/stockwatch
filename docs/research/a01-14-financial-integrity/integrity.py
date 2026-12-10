"""Research-only monetary reconciliation; inputs are not source authentication."""
from decimal import Decimal, localcontext
import re

AUTH = dict(productionAuthorized=False, valuationAuthorized=False, correctionAuthorized=False)
CONTEXT = {'entity','concept','currency','period','scope','basis','dimensions'}

def number(x):
    if type(x) is not str or not re.fullmatch(r'-?\d{1,30}(?:\.\d{1,12})?', x):
        raise ValueError('numeric lexical form')
    return Decimal(x)

def exponent(x):
    if type(x) is not int or not -12 <= x <= 12:
        raise ValueError('scale or precision')
    return x

def context(c):
    if type(c) is not dict or set(c) != CONTEXT:
        raise ValueError('context shape')
    if any(type(c[k]) is not str or not c[k].strip() for k in CONTEXT-{'dimensions'}):
        raise ValueError('context field')
    if not re.fullmatch('[A-Z]{3}',c['currency']) or c['scope'] not in ('consolidated','parent','continuing','total') or c['basis'] not in ('actual','restated'):
        raise ValueError('currency/scope/basis')
    if type(c['dimensions']) is not dict or any(type(k) is not str or type(v) is not str or not k or not v for k,v in c['dimensions'].items()):
        raise ValueError('dimensions')
    return c

def reconcile(ix, normalized, retained, statement):
    """Inputs use resolved concept/context IDs and already transformed lexical text.
    No raw XML parser or trusted context attestation. Always HOLD for publication.
    """
    def result(reason, **extra):
        return dict(decision='hold',reason=reason,**extra,**AUTH)
    try:
        if set(ix)!={'lexical','scale','sign','decimals','context'} or set(normalized)!={'value','decimals','context'} or set(retained)!={'value','context'} or set(statement)!={'display','displayScale','context'}:
            raise ValueError('closed schema')
        contexts=[context(r['context']) for r in (ix,normalized,retained,statement)]
        if any(c!=contexts[0] for c in contexts[1:]):
            return result('incompatible_context')
        if ix['sign'] not in ('+','-') or ix['lexical'].startswith('-'):
            raise ValueError('sign')
        if ix['decimals']!='INF': exponent(ix['decimals'])
        if normalized['decimals']!='INF': exponent(normalized['decimals'])
        if ix['decimals']!=normalized['decimals']:
            return result('precision_mismatch')
        with localcontext() as ctx:
            ctx.prec=80
            factor=Decimal(10)**exponent(ix['scale'])
            a=number(ix['lexical'])*factor*(-1 if ix['sign']=='-' else 1)
            b=number(normalized['value']); c=number(retained['value'])
            quantum=Decimal(10)**exponent(statement['displayScale'])
            displayed=number(statement['display']); s=displayed*quantum
            # Statement precision is the last shown decimal place, not the XBRL decimals attribute.
            tolerance=quantum*Decimal(10)**displayed.as_tuple().exponent/2
            details=dict(ixValue=str(a),normalizedValue=str(b),retainedValue=str(c),statementValue=str(s),statementTolerance=str(tolerance))
            if a!=b:
                return result('normalization_mismatch',**details)
            if b!=c:
                return result('retention_mismatch',**details)
            if abs(c-s)>=tolerance:
                return result('statement_mismatch_or_rounding_boundary',**details)
            return result('amounts_consistent_context_attestation_pending',**details)
    except (ValueError,TypeError,KeyError,AttributeError,ArithmeticError):
        return result('malformed_or_missing_evidence')
