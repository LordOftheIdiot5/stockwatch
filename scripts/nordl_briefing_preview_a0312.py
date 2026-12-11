"""Bounded N48 public-aggregate -> review HTML/PDF, never publish or archive."""
import argparse, hashlib, json, math
from datetime import date, datetime, timedelta, timezone
from html import escape
from pathlib import Path

VERSION = 'a0312-v1'
STOCK = 'https://github.com/LordOftheIdiot5/stockwatch/blob/main/data/listing-coverage-v1.json'
FREIGHT = 'https://agtransport.usda.gov/Transportation-Costs/Grain-Transportation-Cost-Indicators/8uye-ieij'
ENERGY = 'https://api.nve.no/doc/magasinstatistikk/'
LIMIT = 2_000_000

def require(ok, msg):
    if not ok: raise ValueError(msg)

def day(s):
    d = date.fromisoformat(s)
    require(d.isoformat() == s, 'noncanonical date')
    return d

def count(x):
    require(type(x) is int and 0 <= x <= 1_000_000, 'invalid count')
    return x

def number(x):
    require(type(x) in (int, float) and math.isfinite(x) and abs(x) <= 1e9, 'invalid number')
    return x

def label(x):
    require(type(x) is str and 0 < len(x) <= 160 and not any(ord(c) < 32 for c in x), 'invalid label')
    return x

def canonical(d):
    return (json.dumps(d, sort_keys=True, ensure_ascii=False, allow_nan=False, separators=(',', ':'))+'\n').encode()

def digest(b): return hashlib.sha256(b).hexdigest()

def project(d, kind):
    require(kind in ('daily','weekly') and d.get('schemaVersion') == 1 and d.get('publication') == 'public_aggregate_noindex', 'N48 public aggregate required')
    # Do not allow private review material through this renderer, even as ignored fields.
    def guard(x):
        if isinstance(x, dict):
            require(not {'sentinelCryptoCoverage','priceRecovery','privateEvidence','tenantId','restrictedEvidence'}.intersection(x), 'restricted fields')
            for v in x.values(): guard(v)
        elif isinstance(x,list):
            for v in x: guard(v)
    guard(d)
    asof=day(d['asOf']); daily=d['daily']; weekly=d['weekly']
    end=asof-timedelta(days=asof.weekday()+1); start=end-timedelta(days=6)
    require(daily['date']==d['asOf'] and day(weekly['start'])==start and day(weekly['end'])==end, 'invalid period')
    sections=[]; chart=None
    if kind=='daily':
        s=daily.get('stockwatch')
        if s is not None:
            n,p,m=(count(s[k]) for k in ('listings','datedPrices','missingPrices'))
            stamp=datetime.fromisoformat(s['snapshot'].replace('Z','+00:00'))
            require(n>0 and p+m==n and stamp.tzinfo is not None and stamp.astimezone(timezone.utc).date()<=asof and s['source']==STOCK,'invalid inventory')
            sections.append({'title':'Stockwatch inventory coverage','note':'Local inventory only; not combined exchange coverage or executable quotes. Dated does not mean current-session fresh.','rows':[['Tracked listings',str(n)],['Dated prices',str(p)],['Missing dated prices',str(m)],['Snapshot (UTC)',stamp.astimezone(timezone.utc).isoformat()]],'source':STOCK})
            chart={'label':'Dated price coverage (local inventory)','covered':p,'total':n}
        else: sections.append({'title':'Stockwatch inventory coverage','note':'Unavailable for this input; not zero.','rows':[],'source':None})
        sections.append({'title':'Material changes and next checks','note':'No material change is established by this snapshot alone. No prior approved comparable edition was supplied; unchanged evidence is not presented as news. Review price dates and source rights before investment comparisons.','rows':[],'source':None})
    else:
        rows=[]; seen=set()
        for r in weekly['freight']:
            key=label(r['series']); dt=day(r['date']); val=number(r['value']); base=r.get('baseline'); ch=r.get('changePct')
            require(key not in seen and start<=dt<=end and r['source']==FREIGHT and r['unit']=='index, 2017 = 100' and val>=0,'invalid freight row')
            seen.add(key)
            if base is None: require(ch is None and r.get('baselineDate') is None,'missing baseline mismatch'); change='Unavailable (no baseline)'
            else:
                base=number(base); require(base>0 and day(r['baselineDate'])==dt-timedelta(days=7) and abs(number(ch)-round((val/base-1)*100,4))<0.0001,'invalid weekly comparator'); change=f'{ch:+.2f}%'
            rows.append([label(r['route'])+' | '+dt.isoformat(),f'{val:,.2f} | {change}'])
        require(len(rows)<=12,'too many freight rows')
        sections.append({'title':'Ocean grain freight cost indices','note':'USDA AMS, index 2017 = 100. Values and weekly change compare the same series; not quoted freight rates.','rows':rows,'source':FREIGHT})
        rows=[]; seen=set()
        for r in weekly['reservoirs']:
            key=label(r['series']); dt=day(r['date']); val,base,ch=(number(r[k]) for k in ('value','baseline','changePp'))
            require(key not in seen and start<=dt<=end and r['source']==ENERGY and 0<=val<=100 and 0<=base<=100 and abs(ch-(val-base))<=0.11,'invalid reservoir row')
            seen.add(key); rows.append([key+' | '+dt.isoformat(),f'{val:.1f}% vs {base:.1f}% normal | {ch:+.1f} pp'])
        require(len(rows)<=12,'too many reservoir rows')
        sections.append({'title':'Reservoir deviations','note':'NVE attribution; Nordl processing. Fill and seasonal normal in percent; deviation in percentage points. Not a generation forecast.','rows':rows,'source':ENERGY})
        sections.append({'title':'Company and market research','note':'No approved completed-week comparable share-price archive or company research changes in this preview. No inferred returns, recommendations, backlog or valuation.','rows':[],'source':None})
    return {'schemaVersion':1,'renderer':VERSION,'publication':'review_candidate_only','kind':kind,'asOf':d['asOf'],'period':{'start':d['asOf'] if kind=='daily' else start.isoformat(),'end':d['asOf'] if kind=='daily' else end.isoformat()},'sections':sections,'chart':chart,'notice':'Review preview. Selected N48 aggregates only; not an approved edition. Unavailable data are not zero. Informational research, not personalized investment advice.'}

CSS='''*{box-sizing:border-box}html{color:#152b40;background:#edf2f6}body{margin:0;font:14px/1.55 system-ui,sans-serif}main{max-width:780px;margin:24px auto;background:white;padding:32px}header{border-top:7px solid #0d4351;padding-top:18px;border-bottom:1px solid #b9cbd4;padding-bottom:18px}h1{font-size:32px;line-height:1.12;margin:10px 0;color:#102a43}h2{font-size:19px;margin:0 0 8px;color:#0d4351}p{margin:7px 0}.brand{font-size:18px;font-weight:800;letter-spacing:3px;color:#0d4351}.eyebrow{font-size:11px;letter-spacing:1px;text-transform:uppercase;font-weight:700;color:#526779}.review{background:#f3f4f6;padding:8px 12px;border-left:3px solid #82909b;font-size:12px}.section{margin-top:18px;padding:14px 0;border-bottom:1px solid #d8e2e8;break-inside:avoid}.note{color:#43586b}.rows{width:100%;border-collapse:collapse;font-size:13px;margin:10px 0;table-layout:fixed}.rows th,.rows td{text-align:left;padding:8px 6px;border-bottom:1px solid #dce5eb;overflow-wrap:anywhere}.rows th{width:53%;font-weight:600}.rows td{font-variant-numeric:tabular-nums}.bar{height:15px;background:#dbe5ec;border-radius:3px;overflow:hidden}.bar span{display:block;height:100%;background:#19758a}.chart{margin-top:18px}.chart strong{font-size:25px}.source{font-size:11px;overflow-wrap:anywhere}a{color:#125875;text-decoration:underline}footer{font-size:11px;color:#43586b;margin-top:20px;border-top:1px solid #b9cbd4;padding-top:12px}@media(max-width:500px){main{margin:0;padding:18px}h1{font-size:26px}.rows{font-size:12px}}@page{size:A4;margin:15mm 17mm;@bottom-right{content:"NORDL / REVIEW  |  " counter(page);font-size:9px;color:#536778}}@media print{html,body{background:white}main{margin:0;padding:0;max-width:none}body{font-size:11px}.rows{font-size:10.5px}h1{font-size:27px}h2{font-size:16px}.section{margin-top:14px;padding:10px 0}.source{font-size:9px}}'''

def render(p):
    e=lambda x:escape(str(x),quote=True)
    title='Daily Brief' if p['kind']=='daily' else 'Weekly Brief'
    blocks=[]
    if p['chart']:
        c=p['chart']; pct=c['covered']/c['total']*100
        blocks.append(f'<div class="chart"><p class="eyebrow">{e(c["label"])}</p><strong>{c["covered"]:,} / {c["total"]:,}</strong><p>{pct:.1f}% dated | local inventory only</p><div class="bar" role="img" aria-label="{pct:.1f}% dated"><span style="width:{pct:.6f}%"></span></div></div>')
    for s in p['sections']:
        rows=''.join(f'<tr><th scope="row">{e(k)}</th><td>{e(v)}</td></tr>' for k,v in s['rows'])
        table=f'<table class="rows"><tbody>{rows}</tbody></table>' if rows else ''
        if not rows and s['source']: table='<p>No eligible observations supplied for the period.</p>'
        link=f'<p class="source">Source: <a href="{e(s["source"])}">{e(s["source"])}</a></p>' if s['source'] else ''
        blocks.append(f'<section class="section"><h2>{e(s["title"])}</h2><p class="note">{e(s["note"])}</p>{table}{link}</section>')
    start,end=p['period']['start'],p['period']['end']
    return '<!doctype html><html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><meta name="robots" content="noindex,nofollow"><title>Nordl '+title+'</title><style>'+CSS+'</style></head><body><main><header><div class="brand">NORDL</div><p class="eyebrow">Intelligence / Research / Review candidate</p><h1>'+title+'</h1><p>Report date: '+e(p['asOf'])+' | Period: '+e(start)+' to '+e(end)+'</p><p class="review">'+e(p['notice'])+'</p></header>'+''.join(blocks)+'<footer>Method: N48 selected aggregates / '+e(p['renderer'])+'. Dates refer to source periods, not release authorization. No automatic publication.</footer></main></body></html>'

def build(input_file,out,executable=None):
    from playwright.sync_api import sync_playwright
    raw=Path(input_file).read_bytes();require(len(raw)<=LIMIT,'input too large');d=json.loads(raw)
    out=Path(out).resolve();root=Path(__file__).resolve().parents[1]
    require(out!=root and root not in out.parents and not out.exists(),'isolated new output required')
    models=[project(d,k) for k in ('daily','weekly')];out.mkdir(parents=True)
    receipt={'scope':'review_candidate_only','publicationAuthorized':False,'inputSHA256':digest(raw),'renderer':VERSION,'editions':[]}
    with sync_playwright() as pw:
        opts={'executable_path':executable} if executable else {}
        browser=pw.chromium.launch(**opts)
        try:
            page=browser.new_page(viewport={'width':1000,'height':1200})
            page.route('**/*',lambda route:route.abort())
            for p in models:
                stem=p['kind']; j=canonical(p); h=render(p).encode(); (out/(stem+'.json')).write_bytes(j); (out/(stem+'.html')).write_bytes(h)
                page.set_content(h.decode(),wait_until='load'); pdf=page.pdf(format='A4',prefer_css_page_size=True,print_background=True,tagged=True)
                require(pdf.startswith(b'%PDF-') and 1000<len(pdf)<=LIMIT,'invalid PDF')
                (out/(stem+'.pdf')).write_bytes(pdf)
                receipt['editions'].append({'kind':stem,'period':p['period'],'projectionSHA256':digest(j),'files':{ext:{'name':stem+'.'+ext,'bytes':len(b),'sha256':digest(b),'mime':mime} for ext,b,mime in [('json',j,'application/json'),('html',h,'text/html'),('pdf',pdf,'application/pdf')]}})
        finally: browser.close()
    (out/'review-receipt.json').write_bytes(canonical(receipt));return receipt

if __name__=='__main__':
    cli=argparse.ArgumentParser(description=__doc__);cli.add_argument('--input',type=Path,required=True);cli.add_argument('--out',type=Path,required=True);cli.add_argument('--chromium-executable');a=cli.parse_args();print(json.dumps(build(a.input,a.out,a.chromium_executable),indent=2))
