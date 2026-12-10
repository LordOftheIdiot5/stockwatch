"""Synthetic-only annual comparison review; never transforms financial facts."""
from datetime import date, timedelta
import re

FIELDS = ('issuer', 'lineage', 'perimeter', 'concept', 'unit', 'standard',
          'basis', 'calendar', 'vintage')
BASES = {'reported', 'issuer-represented'}


def review_pair(previous, current, coverage, cutoff):
    def result(reason):
        return {'decision': 'synthetic_review_candidate' if reason == 'matched' else 'hold',
                'reason': reason, 'comparableProductionAuthorized': False,
                'adjustmentAuthorized': False, 'valuationAuthorized': False}

    def day(value):
        if not isinstance(value, str) or not re.fullmatch(r'\d{4}-\d{2}-\d{2}', value):
            raise ValueError('date')
        return date.fromisoformat(value)

    try:
        limit = day(cutoff)
        for fact in (previous, current):
            if type(fact) is not dict or fact.get('dataset') != 'synthetic':
                return result('non_synthetic')
            if not all(isinstance(fact.get(k), str) and fact[k].strip() for k in FIELDS):
                return result('missing_identity_or_basis')
            if fact['basis'] not in BASES or fact.get('periodType') != 'annual':
                return result('unsupported_basis_or_period')
            start, end, filed = (day(fact[k]) for k in ('start', 'end', 'filed'))
            if not 350 <= (end-start).days+1 <= 380 or not end <= filed <= limit:
                return result('invalid_period_or_cutoff')
        if any(previous[k] != current[k] for k in FIELDS):
            return result('identity_or_basis_changed')
        if day(previous['end']) + timedelta(days=1) != day(current['start']):
            return result('noncontiguous_periods')
        if type(coverage) is not dict or coverage.get('dataset') != 'synthetic' or coverage.get('status') != 'reviewed-complete' or coverage.get('issuer') != current['issuer']:
            return result('unverified_coverage')
        if day(coverage['from']) > day(previous['start']) or day(coverage['through']) < day(current['end']) or not day(coverage['through']) <= day(coverage['reviewed']) <= limit:
            return result('unverified_coverage_interval')
        events = coverage['events']
        if type(events) is not list:
            return result('invalid_events')
        seen = set()
        for event in events:
            if type(event) is not dict or not isinstance(event.get('id'), str) or not event['id'] or event['id'] in seen:
                return result('invalid_event_identity')
            seen.add(event['id'])
            if day(event['known']) > limit or day(event['known']) > day(coverage['reviewed']):
                return result('event_after_cutoff')
            if event.get('status') != 'effective' or event.get('date') is None:
                return result('unresolved_event')
            effective = day(event['date'])
            if effective > limit:
                return result('unresolved_event')
            if day(previous['start']) <= effective <= day(current['end']):
                return result('event_requires_separate_continuity_review')
        return result('matched')
    except (KeyError, TypeError, ValueError, OverflowError):
        return result('malformed_input')
