"""Pinned documentary event lookup; absence of a record is not continuity proof."""
import hashlib
import json
import re
from datetime import date

PACKET_SHA256 = 'c9388e8234dd2663b60fff9f7650f6b0a17f640d54c0819d4a93e16b65ff8d60'
REVIEW_DATE = '2026-12-10'
MARKERS = {
    'nobia-rights-20260219': 'exRights',
    'nobia-reverse-split-20260512': 'firstAdjustedSession',
    'sleepcycle-audiowell-20261120': 'closingDate',
    'bong-rights-20260630': 'exRights',
    'caven-placement-20260710': 'registrationDate',
    'caven-incentives-20260720': 'issueDate',
}


def day(value):
    if not isinstance(value, str) or not re.fullmatch(r'\d{4}-\d{2}-\d{2}', value):
        raise ValueError('invalid date')
    return date.fromisoformat(value)


def review_coverage(packet, listing_id, mic, start, end, cutoff):
    """Read only the retained exact revision, never synthesize issuer completeness."""
    def hold(reason, events=None, notes=None):
        return dict(decision='hold', reason=reason, coverageComplete=False,
                    comparableProductionAuthorized=False, adjustmentAuthorized=False,
                    valuationAuthorized=False, events=events or [], notes=notes or [])

    try:
        if type(packet) is not bytes or hashlib.sha256(packet).hexdigest() != PACKET_SHA256:
            return hold('packet_identity_mismatch')
        p = json.loads(packet)
        if day(start) > day(end) or day(end) > day(cutoff):
            return hold('invalid_review_interval')
        if day(cutoff) < day(REVIEW_DATE):
            return hold('packet_not_available_at_cutoff')
        if not isinstance(listing_id, str) or not listing_id or not isinstance(mic, str):
            return hold('invalid_listing_identity')
        matches = [r for r in p['records'] if r['listingId'] == listing_id and r['mic'] == mic]
        if len(matches) != 1:
            return hold('no_exact_listing_evidence')
        r = matches[0]
        events = []
        for e in r['events']:
            field = MARKERS[e['id']]
            marker = e[field]
            relation = ('before' if day(marker) < day(start) else
                        'after' if day(marker) > day(end) else 'within')
            events.append(dict(eventId=e['id'], eventType=e['type'], milestone=field,
                               date=marker, relation=relation, sources=list(e['sources'])))
        a = r['accounting']
        notes = ['partial_listing_evidence_not_issuer_coverage', 'date_only_review_not_intraday_archive']
        if a.get('reportedRetrospectiveEpsAdjustment') is True:
            notes.append('reported_eps_restatement_do_not_reapply')
        if a.get('classification') == 'IFRS 3 reverse acquisition':
            notes.extend(['accounting_acquirer_lineage_review_required', 'rename_proposal_date_label_disputed'])
        if a.get('roundedDenominator') is True:
            notes.append('rounded_weighted_share_count_not_exact_denominator')
        if a.get('epsReportingCurrency') != a.get('listingCurrencyExpected') and a.get('epsReportingCurrency'):
            notes.append('reporting_and_listing_currency_differ')
        if r.get('primaryCurrentIdentityConfirmed') is False:
            notes.append('ordinary_identity_not_fully_verified')
        return hold('partial_evidence_requires_review', events, notes)
    except (KeyError, TypeError, ValueError, OverflowError):
        return hold('invalid_input')
