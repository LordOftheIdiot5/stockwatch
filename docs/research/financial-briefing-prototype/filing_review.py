"""Retained SEC accession inventory; not a live filing or acquisition-time monitor."""
from datetime import date, datetime
from hashlib import sha1
import json
import re

STAGE = '0c88057b604086e90361027256cc36366e0a1926'
INDEX = '4fda98b6d96ab429b87adb07990ee85722035c3d'


def git_blob(raw):
    if type(raw) is not bytes or len(raw) > 2_000_000:
        raise ValueError('invalid bytes')
    return sha1(b'blob ' + str(len(raw)).encode() + b'\0' + raw).hexdigest()


def day(value):
    if type(value) is not str or not re.fullmatch(r'\d{4}-\d{2}-\d{2}', value):
        raise ValueError('invalid date')
    return date.fromisoformat(value)


def scan(index, snapshot, cik, trusted_blob, start, end):
    out = dict(status='hold', reason='invalid_evidence', productionAuthorized=False,
               publicationAuthorized=False, newlyAcquired=None, financialEvents=None)
    try:
        if git_blob(index) != INDEX or git_blob(snapshot) != trusted_blob:
            return out | dict(reason='input_identity_mismatch')
        if not re.fullmatch(r'\d{10}', cik) or day(start) > day(end):
            return out
        m = json.loads(index)['issuers'][cik]
        d = json.loads(snapshot)
        stamp = datetime.strptime(d['lastSuccess'], '%Y-%m-%dT%H:%M:%SZ')
        if day(end) > stamp.date() or m['status'] != 'ok' or m['path'] != 'data/sec-companyfacts/'+cik+'.json' or d['cik'] != cik or d['taxonomy'] != 'us-gaap' or d['lastSuccess'] != m['lastSuccess'] or len(d['records']) != m['records']:
            return out
        groups = {}
        for key,f in d['records'].items():
            acc, filed, form, url = (f[k] for k in ('accession','filed','form','sourceUrl'))
            if not re.fullmatch(r'\d{10}-\d{2}-\d{6}', acc) or form not in ('10-K','10-K/A','10-Q','10-Q/A','20-F','20-F/A','40-F','40-F/A','8-K','8-K/A','6-K','6-K/A'):
                return out
            if key != '|'.join((f['tag'],f['unit'],f['start'] or '',f['end'],acc)) or day(f['end']) > day(filed) or day(filed) > stamp.date() or (f['start'] is not None and day(f['start']) > day(f['end'])):
                return out
            expected = f'https://www.sec.gov/Archives/edgar/data/{int(cik)}/{acc.replace("-", "")}/{acc}-index.htm'
            if url != expected:
                return out
            g = groups.setdefault(acc, dict(accession=acc,filed=filed,form=form,sourceUrl=url,facts=0))
            if (g['filed'],g['form'],g['sourceUrl']) != (filed,form,url):
                return out | dict(reason='accession_metadata_conflict')
            g['facts'] += 1
        ordered = sorted(groups.values(),key=lambda g:(g['filed'],g['accession']),reverse=True)
        return out | dict(status='review_only',reason='retained_filing_dates_only',stage=STAGE,
            cik=cik,listingIds=m['listingIds'],sourceBlob=trusted_blob,sourceClock=d['lastSuccess'],
            records=len(d['records']),accessions=len(groups),window=dict(start=start,end=end),
            matching=[g for g in ordered if start<=g['filed']<=end],
            latest=[g for g in ordered if g['filed']==ordered[0]['filed']])
    except (ValueError,TypeError,KeyError,AttributeError,OverflowError):
        return out
