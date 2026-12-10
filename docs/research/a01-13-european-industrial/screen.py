"""Research-only annual ESEF screen; no normalization or authorization."""
from decimal import Decimal
from datetime import date
import hashlib, json, sys
PIN = 'b61eb1b4bd265d5d39d4290ae38c65f36cdba462'

def load(raw, pin=PIN):
    if hashlib.sha1(b'blob '+str(len(raw)).encode()+b'\0'+raw).hexdigest()!=pin:
        raise ValueError('source pin mismatch')
    return json.loads(raw)

def screen(c):
    m=c['metrics']
    def val(k):
        if k not in m: return None
        if type(m[k]) is not str: raise ValueError('expected decimal string')
        v=Decimal(m[k])
        if not v.is_finite(): raise ValueError('nonfinite')
        return v
    def ratio(a,b): return str(a/b) if a is not None and b is not None and b>0 else None
    r=val('revenue'); alt=val('revenueFromContracts')
    op=val('operatingIncome'); cf=val('operatingCashFlow'); a=val('assets'); e=val('equity'); l=val('liabilities')
    if date.fromisoformat(c['periodStart'])>date.fromisoformat(c['periodEnd']): raise ValueError('period order')
    flags=[]
    if op is not None and cf is not None:
        if op>0 and cf<0: flags.append('profit_negative_ocf')
        if op<0 and cf>0: flags.append('loss_positive_ocf')
    if e is not None and e<0: flags.append('negative_equity')
    if r is not None and alt is not None and r!=alt: flags.append('distinct_revenue_concepts')
    return dict(listingIds=c['listingIds'],issuerLei=c['issuerLei'],currency=c['currency'],periodEnd=c['periodEnd'],reportedRevenueMargin=ratio(op,r),contractRevenueMargin=ratio(op,alt),ocfToOperatingIncome=ratio(cf,op),balanceGap=ratio(a-e-l,a) if None not in (a,e,l) else None,flags=flags,decision='reported_tag_screen_only',productionAuthorized=False)

if __name__=='__main__':
    with open(sys.argv[1],'rb') as f: d=load(f.read())
    rows=[screen(c) for c in d['companies']]
    if len(rows)!=96 or len({r['issuerLei'] for r in rows})!=96 or len({i for r in rows for i in r['listingIds']})!=98: raise ValueError('coverage drift')
    print(json.dumps(rows,indent=2))
