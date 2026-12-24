"""Small public identity projection for Stockwatch and the private HQ verifier.

Reuse EDGAR's configured contact and daily scan. EDINET provides a separate
documented code-list download. Do not retain the raw files or contact data.
"""
import csv
import io
import json
import os
import re
import time
import unicodedata
import zipfile
from collections import defaultdict
from datetime import datetime, timezone, timedelta
from pathlib import Path
from urllib.request import Request, urlopen
from urllib.error import HTTPError

ROOT=Path(__file__).resolve().parents[1]
OUT='data/official-directory-evidence-v1.json'
SEC='https://data.sec.gov'
INDEX='https://www.sec.gov/files/company_tickers_exchange.json'
JP='https://disclosure2dl.edinet-fsa.go.jp'
LIST=JP+'/searchdocument/codelist/Edinetcode.zip'
JPL='https://www.digital.go.jp/en/resources/open_data/public_data_license_v1.0'
SECL='https://www.sec.gov/about/webmaster-frequently-asked-questions'
HEADER=['ＥＤＩＮＥＴコード','提出者種別','上場区分','連結の有無','資本金','決算日','提出者名','提出者名（英字）','提出者名（ヨミ）','所在地','提出者業種','証券コード','提出者法人番号']
# Cross-border securities require an independently reviewed crosswalk.
# This binds the Italian ordinary shares to Nasdaq certification and an
# independently filed N-PORT ISIN. A seed alone never authorizes admission.
BRIDGES={'8156003EE5CFCCBBEB31':dict(
    country='IT',registrationNumber='08931860962',isin='IT0005717696',
    legalName='Bending Spoons S.p.A.',cik='0002004711',mic='XNAS',symbol='BSP',sic='7370',
    certificate='https://www.sec.gov/Archives/edgar/data/2004711/000135445726000631/BSP_8A_Cert_2004711.pdf',
    registration='https://www.sec.gov/Archives/edgar/data/2004711/000110465926054644/filename5.htm',
    security='https://www.sec.gov/Archives/edgar/data/2060280/000094040026047100/primary_doc.xml')}
def stamp(t):
    return t.isoformat(timespec='seconds').replace('+00:00','Z')

def full(name):
    # No legal suffix removal, token guessing or fuzzy joins.
    return ''.join(c for c in unicodedata.normalize('NFKC',str(name)).upper() if c.isalnum())

def sec_candidate(r):
    # Canadian federal filers need domestic securities plus independent US venue proof.
    isin=r.get('isin')
    return isinstance(isin,str) and (
        (r.get('country')=='US' and isin.startswith('US')) or
        (r.get('country')=='CA' and isin.startswith('CA') and
         isinstance(r.get('registrationNumber'),str) and
         bool(re.fullmatch(r'[0-9]{6,7}-[0-9]',r['registrationNumber']))))

def eligible(doc,now):
    rows=[]
    items=doc.get('items',[])
    if not isinstance(items,list) or len(items)>50:
        raise ValueError('invalid discovery window')
    for item in items:
        r=doc.get('resolutions',{}).get(item.get('key')) or {}
        try:
            age=now-datetime.fromisoformat(r['checkedAt'].replace('Z','+00:00'))
        except (ValueError,TypeError,KeyError,AttributeError):
            continue
        if not (timedelta(0)<=age<=timedelta(days=30) and r.get('registrationStatus')=='ISSUED'
                and all(r.get(k) for k in ('lei','country','legalName','registrationNumber'))
                and not r.get('ambiguousSecurities')):
            continue
        if r.get('status')=='listed' and r.get('isin') and (r['lei'] in BRIDGES or
                sec_candidate(r)):
            rows.append(r)
        elif (r.get('status')=='needs_human' and r['country']=='JP' and not r.get('isin')
              and item.get('tickerMentioned') is False and re.fullmatch('[0-9]{13}',r['registrationNumber'])):
            rows.append(r)
    return rows

def project(r,now):
    return dict(lei=r['lei'],country=r['country'],registrationNumber=r['registrationNumber'],
                legalName=r['legalName'],active=True,asOf=stamp(now))

def sec_record(r,pin,payload,now):
    if (any(r.get(k)!=pin[k] for k in ('country','registrationNumber','isin')) or
        full(r['legalName'])!=full(pin['legalName']) or full(payload.get('name',''))!=full(r['legalName']) or
        str(payload.get('cik','')).zfill(10)!=pin['cik'] or
        payload.get('tickers')!=[pin['symbol']] or payload.get('exchanges')!=[{'XNAS':'Nasdaq','XNYS':'NYSE'}[pin['mic']]]):
        return None
    if pin.get('sic') and payload.get('sic')!=pin['sic']:
        return None
    filings=payload.get('filings',{}).get('recent',{})
    forms=filings.get('form',[])
    dates=filings.get('filingDate',[])
    if not forms or len(forms)!=len(dates) or any(re.fullmatch(r'(25(-NSE)?|15(F)?-\w+)(/A)?',f) for f in forms):
        return None
    if not any(f in ('10-K','10-Q','20-F','6-K','40-F') and
               (now.date()-timedelta(days=180)).isoformat()<=d<=now.date().isoformat()
               for f,d in zip(forms,dates)):
        return None
    extra={}
    if r['country']=='CA':
        if not sec_candidate(r) or payload.get('stateOfIncorporation')!='Z4':
            return None
        for form,day in zip(forms,dates):
            if form not in ('6-K','40-F'):
                continue
            if (isinstance(day,str) and re.fullmatch('[0-9]{4}-[0-9]{2}-[0-9]{2}',day) and
                    timedelta(0)<=now.date()-datetime.fromisoformat(day).date()<=timedelta(days=180)):
                extra=dict(incorporation='Z4',foreignForm=form,foreignDate=day)
                break
        if not extra:
            return None
    sic=str(payload.get('sic',''))
    if not re.fullmatch(r'[0-9]{4}',sic):
        return None
    sector='Software' if sic=='7370' else str(payload.get('sicDescription') or '').strip()
    if not sector or len(sector)>100:
        return None
    return dict(**project(r,now),sourceUrl=SEC+'/submissions/CIK'+pin['cik']+'.json',
                listingStatus='listed',securityType='equity',mic=pin['mic'],symbol=pin['symbol'],
                isin=pin['isin'],sector=sector,cik=pin['cik'],sic=sic,**extra,
                evidence=[pin[k] for k in ('certificate','registration','security') if k in pin] or [INDEX])

def us_pin(r,index):
    if not sec_candidate(r):
        return None
    if index.get('fields')!=['cik','name','ticker','exchange']:
        return None
    matches=[row for row in index['data'] if full(row[1])==full(r['legalName'])]
    if len(matches)!=1:
        return None
    cik,name,ticker,exchange=matches[0]
    mic={'Nasdaq':'XNAS','NYSE':'XNYS'}.get(exchange)
    if not mic or not re.fullmatch('[A-Z]{1,5}',ticker or '') or sum(row[2]==ticker or row[0]==cik for row in index['data'])!=1 or full(name)!=full(r['legalName']) or not re.fullmatch('[0-9]{1,10}',str(cik)):
        return None
    return dict(**{k:r[k] for k in ('country','registrationNumber','isin','legalName')},
                mic=mic,symbol=ticker,cik=str(cik).zfill(10))

def jp_names(r,row):
    if not full(row[7]) or full(row[7])!=full(r['legalName']):
        return False
    if not any(k in r for k in ('nativeLegalName','registeredAs','registrationAuthority')):
        return True
    # Bilingual GLEIF records must match *both* official names and
    # the complete registration including the NTA check digit.
    base=r.get('registeredAs') or ''
    if (r.get('registrationAuthority')!='RA000412' or not re.fullmatch('[0-9]{4}-[0-9]{2}-[0-9]{6}',base)
            or not r.get('nativeLegalName') or not full(row[6]) or full(row[6])!=full(r['nativeLegalName'])):
        return False
    base=base.replace('-','')
    digit=9-sum(int(n)*(1+i%2) for i,n in enumerate(reversed(base)))%9
    return str(digit)+base==row[12]


def jp_records(raw,candidates,now):
    # EDINET code list only. Ignore all natural persons, addresses, funds,
    # domestic issuers with a security code, and every non-exact identity.
    by_number=defaultdict(list)
    wanted={r['registrationNumber'] for r in candidates}
    with zipfile.ZipFile(io.BytesIO(raw)) as z:
        if z.namelist()!=['EdinetcodeDlInfo.csv'] or z.infolist()[0].file_size>12000000:
            raise ValueError('unexpected EDINET document')
        with z.open(z.namelist()[0]) as f:
            reader=csv.reader(io.TextIOWrapper(f,encoding='cp932',newline=''))
            meta,header=next(reader),next(reader)
            if meta[0]!='ダウンロード実行日' or header!=HEADER:
                raise ValueError('wrong code list')
            published=datetime.strptime(meta[1],'%Y年%m月%d日現在').date()
            today=(now+timedelta(hours=9)).date()
            if not 0<=(today-published).days<=3:
                raise ValueError('stale code list')
            for row in reader:
                if len(row)!=13:
                    raise ValueError('invalid EDINET row')
                if row[12] in wanted:
                    by_number[row[12]].append(row)
    result=[]
    for r in candidates:
        rows=by_number[r['registrationNumber']]
        if len(rows)!=1 or r['country']!='JP' or r.get('isin'):
            continue
        row=rows[0]
        if (row[1]!='内国法人・組合' or row[2]!='非上場' or row[11].strip()
            or not re.fullmatch('E[0-9]{5}',row[0]) or not row[10].strip()
            or not jp_names(r,row)):
            continue
        result.append(dict(**project(r,now),listingStatus='unlisted',sourceUrl=LIST,edinet=row[0],
                           sector=unicodedata.normalize('NFKC',row[10]).strip(),sourceDate=published.isoformat(),
                           **({'registeredAs':r['registeredAs']} if 'registeredAs' in r else {})))
    return result

def download(url,agent):
    request=Request(url,headers={'User-Agent':agent})
    with urlopen(request,timeout=22) as response:
        if response.geturl()!=url:
            raise ValueError('unexpected source location')
        raw=response.read(4000001)
        if len(raw)>4000000:
            raise ValueError('source too large')
        return raw

def us_match(isin,symbol,net):
    # Confirm the SEC symbol in memory. Publish no OpenFIGI payload or identifiers.
    from find_onboarding_suggestions import OPENFIGI
    if not re.fullmatch(r'(?:US|CA)[A-Z0-9]{9}[0-9]',isin):
        return False
    result=net.call(OPENFIGI,[dict(idType='ID_ISIN',idValue=isin,marketSecDes='Equity',exchCode='US')])
    if not isinstance(result,list) or len(result)!=1:
        return False
    listings=result[0].get('data') or []
    return (len(listings)==1 and listings[0].get('ticker')==symbol and
            listings[0].get('securityType2')=='Common Stock' and listings[0].get('exchCode')=='US')


def sec_batch(rows,now):
    # Rotate the existing four checks across eligible issuers. Duplicated
    # identities wait for resolution rather than occupying multiple slots.
    pool=[x for x in rows if x['country']!='JP']
    pool=sorted((r for r in pool if sum(x['lei']==r['lei'] for x in pool)==1),key=lambda r:r['lei'])
    if len(pool)<=4:
        return pool
    offset=(now.date().toordinal()*4)%len(pool)
    return (pool[offset:]+pool[:offset])[:4]


def collect(rows,now,agent,fetch,get=download,pause=time.sleep,net=None):
    feeds=[]
    jp=[r for r in rows if r['country']=='JP']
    if jp:
        try:
            records=jp_records(get(LIST,'StockwatchResearch/1.0 (+https://stocks.nordl.dev/)'),jp,now)
            if records:
                feeds.append(dict(authority='registry',country='JP',origin=JP,license=JPL,
                    credit='Nordl adaptation of FSA Japan EDINET code list, PDL 1.0',records=records,publicReferenceAllowed=True))
        except Exception as e:
            print('EDINET held',type(e).__name__)
    if not agent or '@' not in agent:
        return feeds
    index=None
    for r in sec_batch(rows,now):
        try:
            pin=BRIDGES.get(r['lei'])
            if not pin:
                if index is None:
                    pause(.5)
                    index=json.loads(get(INDEX,agent))
                pin=us_pin(r,index)
                if net is None:
                    from find_onboarding_suggestions import Net
                    net=Net()
                if pin and not us_match(r['isin'],pin['symbol'],net):
                    continue
            if not pin:
                continue
            pause(.5)
            record=sec_record(r,pin,fetch(pin['cik'],agent),now)
            if record:
                feeds.append(dict(authority='regulator',origin=SEC,license=SECL,mic=pin['mic'],
                                  publicReferenceAllowed=True,records=[record]))
        except HTTPError as e:
            print('SEC held',e.code)
            if e.code in (403,429):
                break
        except Exception as e:
            print('SEC held',type(e).__name__)
    return feeds

def refresh(sec,fetch,root=ROOT,now=None):
    now=now or datetime.now(timezone.utc)
    target=root/OUT
    if target.exists() and (json.loads(target.read_text(encoding='utf-8')).get('generated') or '')[:10]==now.date().isoformat():
        return
    window=json.loads((root/'data/onboarding-suggestions.json').read_text(encoding='utf-8'))
    rows=eligible(window,now)
    contacts=sec.get('issuers',{})
    agent=os.getenv('STOCKWATCH_SEC_USER_AGENT','').strip() if contacts and all(
        x.get('status')=='ok' for x in contacts.values()) else None
    feeds=collect(rows,now,agent,fetch)
    doc={'schema':1,'generated':stamp(now),'sources':feeds}
    tmp=target.with_suffix('.tmp')
    tmp.write_text(json.dumps(doc,ensure_ascii=False,indent=2)+'\n',encoding='utf-8')
    tmp.replace(target)
    print('Official company references:',len(rows),'eligible,',sum(len(f['records']) for f in feeds),'corroborated')
