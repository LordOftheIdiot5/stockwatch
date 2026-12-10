"""A01-11 closed synthetic review boundary. No financial transformations."""
from datetime import date, timedelta
from fractions import Fraction
import hashlib
import json
import re

FIELDS = set('dataset issuer lineage perimeter standard currency scope operations actuality concept unit start end periodType calendar filing filed authorized acquired vintage basis eventIds precision scale value shareClass epsKind continuingControl'.split())
CURRENCIES = set('USD EUR NOK SEK DKK CHF GBP CAD JPY KRW CNY INR TRY HKD PLN AUD'.split())
COVER = set('dataset issuer lineage perimeter status start end reviewed events'.split())
EVENT = set('id type status effective known'.split())
TYPES = {'split','rights','bonus','acquisition','disposal','restatement','other'}
AUTH = dict(productionAuthorized=False, adjustmentAuthorized=False, valuationAuthorized=False)


def digest(x):
    return hashlib.sha256(json.dumps(x, sort_keys=True, separators=(',', ':'), ensure_ascii=False, allow_nan=False).encode()).hexdigest()


def day(x):
    if type(x) is not str or not re.fullmatch(r'\d{4}-\d{2}-\d{2}', x):
        raise ValueError('date')
    return date.fromisoformat(x)


def exact(x):
    if type(x) is not str or not re.fullmatch(r'-?\d{1,24}(?:\.\d{1,12})?', x):
        raise ValueError('decimal')
    return Fraction(x)


def hold(reason):
    return dict(decision='hold', reason=reason, **AUTH)


def review(facts, coverage, expected_digest, cutoff, mode):
    """Only synthetic review readiness; expected_digest is an external trusted TEST pin.

    Real facts, actual-source attestations and any calculations remain outside this API.
    No output from this function is an authorization or proof of source completeness.
    """
    try:
        limit = day(cutoff)
        sizes = {'annual':4, 'basic_eps':2, 'diluted_eps':2, 'ttm_flows':4}
        if mode not in sizes or type(facts) is not list or len(facts) != sizes[mode]:
            return hold('shape')
        for f in facts:
            if type(f) is not dict or set(f) != FIELDS or f['dataset'] != 'synthetic':
                return hold('closed_synthetic_schema')
            keys = ('issuer','lineage','perimeter','calendar','filing','vintage','shareClass')
            if any(type(f[k]) is not str or not f[k].strip() for k in keys):
                return hold('identity')
            if f['standard'] != 'IFRS' or f['currency'] not in CURRENCIES or f['scope'] != 'consolidated' or f['operations'] not in ('continuing','total') or f['actuality'] != 'actual' or f['basis'] not in ('as_reported','issuer_represented'):
                return hold('reporting_basis')
            if f['precision'] != 'exact' or f['scale'] != '1' or type(f['eventIds']) is not list or any(type(x) is not str or not x for x in f['eventIds']) or len(set(f['eventIds'])) != len(f['eventIds']):
                return hold('precision_or_event_basis')
            if not day(f['start']) <= day(f['end']) <= day(f['authorized']) <= day(f['filed']) <= day(f['acquired']) <= limit:
                return hold('chronology')
            exact(f['value'])
        common = ('issuer','lineage','perimeter','standard','currency','scope','operations','actuality','calendar','basis','eventIds','shareClass')
        if any(f[k] != facts[0][k] for f in facts for k in common):
            return hold('incompatible_reporting_basis')
        if type(coverage) is not dict or set(coverage) != COVER or coverage['dataset'] != 'synthetic' or coverage['status'] != 'reviewed-complete' or digest(coverage) != expected_digest:
            return hold('coverage_pin')
        if any(coverage[k] != facts[0][k] for k in ('issuer','lineage','perimeter')):
            return hold('coverage_identity')
        start = min(day(f['start']) for f in facts)
        end = max(day(f['end']) for f in facts)
        auth = max(day(f['authorized']) for f in facts)
        if not day(coverage['start']) <= start <= end <= auth <= day(coverage['end']) <= day(coverage['reviewed']) <= limit or day(coverage['reviewed']) < max(day(f['acquired']) for f in facts):
            return hold('coverage_window')
        if type(coverage['events']) is not list:
            return hold('event_shape')
        seen = set()
        for e in coverage['events']:
            if type(e) is not dict or set(e) != EVENT or type(e['id']) is not str or not e['id'] or e['id'] in seen or e['type'] not in TYPES:
                return hold('event_shape')
            seen.add(e['id'])
            if e['status'] != 'effective' or day(e['known']) > day(coverage['reviewed']):
                return hold('unresolved_event')
            effective = day(e['effective'])
            if effective > limit:
                return hold('unresolved_event')
            if start <= effective <= end or (mode.endswith('eps') and end < effective <= auth and e['type'] in ('split','bonus','rights','restatement','other')):
                return hold('event_requires_separate_review')
        if any(not set(f['eventIds']) <= seen for f in facts):
            return hold('unverified_event_basis')
        if mode.endswith('eps'):
            n,d = facts
            same = ('start','end','periodType','filing','filed','authorized','acquired','vintage','epsKind','continuingControl')
            if any(n[k] != d[k] for k in same) or n['periodType'] not in ('annual','quarter') or day(n['start']) == day(n['end']):
                return hold('eps_period_or_basis')
            kind = 'basic' if mode == 'basic_eps' else 'diluted'
            concept = 'ordinary_profit_attributable' if kind == 'basic' else 'diluted_profit_attributable'
            if n['epsKind'] != kind or n['concept'] != concept or n['unit'] != n['currency'] or d['concept'] != 'weighted_average_'+kind+'_shares' or d['unit'] != 'shares' or exact(d['value']) <= 0:
                return hold('eps_denominator_or_concept')
            if kind == 'diluted':
                # No complete instrument-level IAS33 assessment in this prototype.
                if n['continuingControl'] is None or exact(n['continuingControl']) <= 0:
                    return hold('dilution_control')
                return hold('dilution_instruments_required')
            if n['continuingControl'] is not None:
                return hold('unexpected_control')
        else:
            if any(f['unit'] != f['currency'] or f['epsKind'] is not None or f['continuingControl'] is not None for f in facts):
                return hold('flow_unit_or_basis')
            if len({(f['filing'],f['vintage'],f['filed'],f['authorized'],f['acquired']) for f in facts}) != 1:
                return hold('filing_vintage')
            if mode == 'annual':
                a,b,c,d = facts
                if [f['concept'] for f in facts] != ['revenue','revenue','operating_profit','operating_profit'] or any(f['periodType'] != 'annual' for f in facts) or any((x['start'],x['end']) != (y['start'],y['end']) for x,y in ((a,c),(b,d))) or day(a['end'])+timedelta(days=1) != day(b['start']) or any(not 350 <= (day(f['end'])-day(f['start'])).days+1 <= 371 for f in (a,b)) or exact(a['value']) <= 0 or exact(b['value']) <= 0:
                    return hold('annual_period_or_concept')
            else:
                if any(f['concept'] not in ('revenue','operating_profit','operating_cash_flow') or f['concept'] != facts[0]['concept'] or f['periodType'] != 'quarter' or not 77 <= (day(f['end'])-day(f['start'])).days+1 <= 105 for f in facts) or any(day(a['end'])+timedelta(days=1) != day(b['start']) for a,b in zip(facts,facts[1:])) or not 350 <= (end-start).days+1 <= 371:
                    return hold('ttm_period_or_concept')
        return dict(decision='synthetic_review_candidate', reason='matched', inputDigest=digest(facts), coverageDigest=expected_digest, **AUTH)
    except (KeyError, TypeError, ValueError, OverflowError):
        return hold('malformed_input')
