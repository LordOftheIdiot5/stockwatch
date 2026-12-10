"""Frozen supplementary evidence candidate; not an operational lifecycle service."""
import hashlib
import json
from datetime import date

EXPECTED='9d63503c6ecf9c9546f874283e98c47ab0a315c3ac8a7ec064e3ac15eb28edc7'

def digest(value):
    return hashlib.sha256(json.dumps(value,sort_keys=True,separators=(',',':'),ensure_ascii=False,allow_nan=False).encode()).hexdigest()

def review_supplement(packet, original_events, *, knowledge_day):
    """Require exact candidate and matching original identities; date-only review cutoff."""
    if type(packet) is not dict or type(packet.get('schemaVersion')) is not int or packet['schemaVersion']!=1 or digest(packet)!=EXPECTED:
        raise ValueError('unreviewed supplement revision')
    if type(knowledge_day) is not str or date.fromisoformat(knowledge_day).isoformat()!=knowledge_day:
        raise ValueError('invalid knowledge date')
    if not isinstance(original_events,list) or len(original_events)!=12:
        raise ValueError('original event scope')
    by_id={e['id']:e for e in original_events}
    if len(by_id)!=12 or len({e['listingId'] for e in original_events})!=12:
        raise ValueError('original event scope')
    for row in packet['events']:
        old=by_id.get(row['eventId'])
        if old is None or (old['listingId'],old['mic'],old.get('isin',old.get('successorIsin')))!=(row['listingId'],row['mic'],row['isin']):
            raise ValueError('original event identity mismatch')
        for item in row['milestones']:
            if item['status']=='unverified':
                if item['date'] is not None or item['precision'] is not None or item['sources']:
                    raise ValueError('unverified milestone has evidence claim')
            elif item['precision']!='date' or date.fromisoformat(item['date']).isoformat()!=item['date'] or not item['sources'] or not all(s in packet['sources'] for s in item['sources']):
                raise ValueError('invalid milestone evidence')
    facts=next(r['facts'] for r in packet['events'] if r['eventId']=='martela-class-combination-20261012')
    if facts['convertedKShares']>facts['preexistingSharesIncludingK'] or facts['preexistingSharesIncludingK']+facts['compensationNewShares']+facts['paidIssueNewShares']!=facts['registeredTotalShares'] or facts['convertedKShares']+facts['compensationNewShares']+facts['paidIssueNewShares']!=facts['derivedSharesSubjectToApplication']:
        raise ValueError('Martela share reconciliation')
    known=knowledge_day>=packet['reviewedDate']
    return {'scope':packet['scope'],'events':json.loads(json.dumps(packet['events'])) if known else [],'sources':dict(packet['sources']) if known else {},'collectionAuthorized':False,'priceAdjustmentAuthorized':False,'productionAuthorized':False}
