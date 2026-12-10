"""Offline policy/budget evaluator. A positive result is not an execution grant."""
from datetime import datetime, timezone
from decimal import Decimal
from urllib.parse import urlsplit
from pilot import check_signed

LIMITS={'worker_requests':10000000,'worker_cpu_ms':30000000,'d1_rows_read':25000000000,'d1_rows_written':50000000,'d1_storage_gb':5,'r2_standard_gb_month':10,'r2_class_a':1000000,'r2_class_b':10000000,'observability_ingest_gb':50,'observability_storage_gb_month':10}
RIGHTS={'collection','privateRetention','derivedResearch','commercialRedistribution'}

def time(v):
    t=datetime.fromisoformat(v.replace('Z','+00:00'))
    if t.tzinfo is None: raise ValueError('naive time')
    return t.astimezone(timezone.utc)

def meter(v):
    if type(v) not in (int,float): raise ValueError('meter type')
    x=Decimal(str(v))
    if not x.is_finite() or x<0: raise ValueError('meter')
    return x

def evaluate(policy, telemetry, request, active, proposal, *, policy_key, telemetry_key, account, now):
    """All keys/account/limits must be independently pinned in a real deployment."""
    p=check_signed(policy,policy_key); s=check_signed(telemetry,telemetry_key)
    if p['account']!=account or s['account']!=account or s['scope']!='entire_cloudflare_account' or s['plan']!='workers_paid': raise ValueError('account')
    if p['source']!=request['source'] or p['revision']!=request['policyRevision'] or p.get('revoked') is not False: raise ValueError('policy')
    if not time(p['validFrom'])<=now<time(p['expires']): raise ValueError('policy time')
    if set(p['rights'])!=RIGHTS or any(type(v) is not bool for v in p['rights'].values()): raise ValueError('rights shape')
    if not p['rights']['collection'] or not p['rights']['privateRetention']: raise ValueError('retention denied')
    u=urlsplit(request['url'])
    if u.scheme!='https' or u.username or u.password or u.port not in (None,443) or u.hostname not in p['hosts'] or request['mediaType'] not in p['mediaTypes']: raise ValueError('source')
    if not 0<request['byteLength']<=p['maxBytes']: raise ValueError('size')
    start,at,end=(time(s[k]) for k in ('cycleStart','asOf','cycleEnd'))
    if not start<=at<=now<end or (now-at).total_seconds()>900 or not 27*86400<=(end-start).total_seconds()<=32*86400: raise ValueError('stale or invalid cycle')
    if any(set(x)!=set(LIMITS) for x in (s['meters'],active,proposal)): raise ValueError('meter coverage')
    elapsed=Decimal(str(max((at-start).total_seconds(),86400))); duration=Decimal(str((end-start).total_seconds()))
    ratios={}
    for k,limit in LIMITS.items():
        used=meter(s['meters'][k]); base=used if k=='d1_storage_gb' else max(used,used*duration/elapsed)
        ratios[k]=(base+meter(active[k])+meter(proposal[k]))/Decimal(limit)
    return {'decision':'offline_candidate' if max(ratios.values())<Decimal('.6') else 'hold_budget','executionAuthorized':False,'publicationAuthorized':False,'retentionAuthorized':False,'derivedResearchPolicy':p['rights']['derivedResearch'],'commercialRedistributionPolicy':p['rights']['commercialRedistribution']}
