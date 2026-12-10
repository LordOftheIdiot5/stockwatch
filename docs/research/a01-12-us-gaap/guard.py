"""Research only: retained US GAAP fact selection, not source authorization."""
import hashlib, json, re
from datetime import date, datetime, timedelta
from decimal import Decimal
from fractions import Fraction

AUTH = dict(productionAuthorized=False, adjustmentAuthorized=False, valuationAuthorized=False, ttmAuthorized=False)
FIELDS = {'tag','unit','start','end','filed','accession','form','value','sourceUrl'}
TAGS = {'revenue':'Revenues','operatingIncome':'OperatingIncomeLoss','netIncome':'NetIncomeLoss','ocf':'NetCashProvidedByUsedInOperatingActivities','ppe':'PaymentsToAcquirePropertyPlantAndEquipment','currentDebt':'LongTermDebtCurrent','noncurrentDebt':'LongTermDebtNoncurrent'}
FLOW = set(TAGS)-{'currentDebt','noncurrentDebt'}

def unique(pairs):
    d = {}
    for k,v in pairs:
        if k in d: raise ValueError('duplicate JSON key')
        d[k] = v
    return d

def day(v):
    if type(v) is not str or not re.fullmatch(r'\d{4}-\d{2}-\d{2}',v): raise ValueError('date')
    return date.fromisoformat(v)

def clock(v):
    if type(v) is not str or not re.fullmatch(r'\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}Z',v): raise ValueError('clock')
    return datetime.fromisoformat(v.replace('Z','+00:00'))

def blob(raw):
    return hashlib.sha1(b'blob '+str(len(raw)).encode()+b'\0'+raw).hexdigest()

def load(raw, pin, cik, cutoff):
    if type(raw) is not bytes or blob(raw)!=pin: raise ValueError('source pin')
    if type(cik) is not str or not re.fullmatch(r'\d{10}',cik): raise ValueError('CIK')
    d=json.loads(raw,object_pairs_hook=unique,parse_float=Decimal,parse_constant=lambda _: (_ for _ in ()).throw(ValueError('constant')))
    if set(d)!={'cik','taxonomy','lastSuccess','records','notice'} or d['cik']!=cik or d['taxonomy']!='us-gaap' or type(d['records']) is not dict: raise ValueError('source identity')
    if clock(d['lastSuccess'])>clock(cutoff): raise ValueError('source after cutoff')
    for k,r in d['records'].items():
        if type(r) is not dict or set(r)!=FIELDS: raise ValueError('fact schema')
        a=r['accession']
        if type(a) is not str or not re.fullmatch(r'\d{10}-\d{2}-\d{6}',a): raise ValueError('accession')
        if r['form'] not in ('10-K','10-Q','10-K/A','10-Q/A'): raise ValueError('form')
        e,f=day(r['end']),day(r['filed'])
        if e>f or f>clock(d['lastSuccess']).date() or (r['start'] is not None and day(r['start'])>e): raise ValueError('chronology')
        if type(r['value']) not in (int,Decimal) or not Decimal(r['value']).is_finite(): raise ValueError('numeric')
        if any(type(r[x]) is not str or not r[x] or '|' in r[x] for x in ('tag','unit')): raise ValueError('tag/unit')
        if k!='|'.join((r['tag'],r['unit'],r['start'] or '',r['end'],a)): raise ValueError('record key')
        url=f"https://www.sec.gov/Archives/edgar/data/{int(cik)}/{a.replace('-','')}/{a}-index.htm"
        if r['sourceUrl']!=url: raise ValueError('source URL')
    return d

def pick(d, accession, metric, start, end):
    if metric not in TAGS or ((start is not None)!=(metric in FLOW)): raise ValueError('period type')
    day(end)
    if start is not None and day(start)>day(end): raise ValueError('period order')
    r=d['records'].get('|'.join((TAGS[metric],'USD',start or '',end,accession)))
    if r is None: return None
    if type(r['value']) is not int: raise ValueError('noninteger USD')
    if metric in ('revenue','ppe','currentDebt','noncurrentDebt') and r['value']<0: raise ValueError('sign')
    return r

def values(d, accession, start, end, metrics):
    rows=[pick(d,accession,m,start,end) for m in metrics]
    present=[r for r in rows if r is not None]
    if len({(r['filed'],r['form']) for r in present})>1: raise ValueError('mixed filing metadata')
    return dict(zip(metrics,[r['value'] if r is not None else None for r in rows]))

def flow(d, accession, start, end):
    v=values(d,accession,start,end,tuple(k for k in TAGS if k in FLOW))
    r,o,c,p=(v[k] for k in ('revenue','operatingIncome','ocf','ppe'))
    v['marginPct']=str(Fraction(o*100,r)) if r is not None and r>0 and o is not None else None
    v['simpleFCF']=c-p if c is not None and p is not None else None
    return dict(decision='retained_reported_only',values=v,**AUTH)

def debt(d, accession, end):
    v=values(d,accession,None,end,('currentDebt','noncurrentDebt'))
    a,b=v.values()
    return dict(decision='retained_reported_only',components=v,longTermDebtComponents=a+b if a is not None and b is not None else None,**AUTH)

def ttm_readiness(d, accession, metric, periods, fiscal_calendar):
    """Screen four direct quarters against externally supplied exact dates. Never sum."""
    try:
        if metric not in FLOW or type(periods) is not list or len(periods)!=4 or periods!=fiscal_calendar: raise ValueError('calendar/shape')
        intervals=[(day(a),day(b)) for a,b in periods]
        if any(a>b for a,b in intervals) or any(b+timedelta(days=1)!=c for (_,b),(c,_) in zip(intervals,intervals[1:])): raise ValueError('gap/overlap')
        if any(not 77<=(b-a).days+1<=105 for a,b in intervals) or not 350<=(intervals[-1][1]-intervals[0][0]).days+1<=371: raise ValueError('duration')
        rows=[pick(d,accession,metric,a,b) for a,b in periods]
        if any(r is None for r in rows): raise ValueError('missing direct quarter')
        if len({(r['filed'],r['form']) for r in rows})!=1: raise ValueError('filing vintage')
        reason='external calendar, context, restatement and event attestations not authenticated'
        shape=True
    except (ValueError,TypeError,KeyError,OverflowError):
        reason='incompatible or missing direct-quarter inputs'
        shape=False
    return dict(decision='hold',directQuarterShape=shape,reason=reason,**AUTH)
