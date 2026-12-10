"""N48 review-only financial adapter. No publication, provider I/O or effect executor."""
import copy
import hashlib
import json
import math
import re
import sqlite3
from contextlib import closing
from datetime import date, datetime, timedelta
from pathlib import Path

POLICY = 'a02-12-n48-financial-review-v1'
AUTH = {'productionAuthorized': False, 'publicationAuthorized': False,
        'valuationAuthorized': False, 'authorizesExecution': False}
HEX = re.compile(r'[a-f0-9]{64}\Z')
FIELDS = ('revenue','operatingIncome','netIncome','operatingCashFlow','ppePayments')
TAGS = ('Revenues','OperatingIncomeLoss','NetIncomeLoss','NetCashProvidedByUsedInOperatingActivities','PaymentsToAcquirePropertyPlantAndEquipment')
BAL = ('cash','currentLongTermDebt','noncurrentLongTermDebt','equity')
BTAGS = ('CashAndCashEquivalentsAtCarryingValue','LongTermDebtCurrent','LongTermDebtNoncurrent','StockholdersEquity')


def require(ok, reason):
    if not ok:
        raise ValueError(reason)


def canonical(obj):
    return json.dumps(obj, sort_keys=True, ensure_ascii=True, allow_nan=False, separators=(',',':')).encode()


def sha(raw):
    return hashlib.sha256(raw).hexdigest()


def blob(raw):
    return hashlib.sha1(f'blob {len(raw)}\0'.encode()+raw).hexdigest()


def parse(raw):
    require(type(raw) is bytes and 0 < len(raw) <= 4_000_000, 'invalid_bytes')
    def pairs(items):
        d = dict(items)
        require(len(d)==len(items),'duplicate_json_key')
        return d
    def bad(_):
        raise ValueError('nonfinite_json')
    return json.loads(raw, object_pairs_hook=pairs, parse_constant=bad)


def day(s):
    d = date.fromisoformat(s)
    require(str(d)==s,'noncanonical_date')
    return d


def clock(s):
    require(type(s) is str and re.fullmatch(r'\d{4}-\d\d-\d\dT\d\d:\d\d:\d\dZ',s), 'invalid_clock')
    return datetime.fromisoformat(s.replace('Z','+00:00'))


def same(actual, expected):
    if expected is None:
        require(actual is None,'missing_value_not_null')
    else:
        require(type(actual) in (int,float) and math.isfinite(actual) and actual==expected,'reported_value_mismatch')


def ratio(actual, expected):
    if expected is None:
        same(actual,None)
    else:
        require(type(actual) in (int,float) and math.isfinite(actual) and math.isclose(actual,expected,rel_tol=1e-12,abs_tol=1e-12),'derived_value_mismatch')


def review(n48_raw, packet_raw, inventory_raw, sources, pins):
    """pins are independently trusted inputs; source bytes keyed by CIK; no live or historical first-seen claim."""
    try:
        require(type(pins) is dict and set(pins)=={'asOf','n48Sha256','packetBlob','inventoryBlob','stage','n48ArtifactSha256','n48Run','n48Attempt','maxSourceAgeDays'},'invalid_pins')
        asof=day(pins['asOf'])
        require(type(pins['maxSourceAgeDays']) is int and 0<=pins['maxSourceAgeDays']<=7,'invalid_age_policy')
        require(all(type(pins[k]) is int and pins[k]>0 for k in ('n48Run','n48Attempt')) and HEX.fullmatch(pins['n48ArtifactSha256']),'invalid_artifact_identity')
        require(sha(n48_raw)==pins['n48Sha256'] and blob(packet_raw)==pins['packetBlob'] and blob(inventory_raw)==pins['inventoryBlob'],'input_pin_mismatch')
        n,p,i=map(parse,(n48_raw,packet_raw,inventory_raw))
        end=asof-timedelta(days=asof.weekday()+1);start=end-timedelta(days=6)
        require(n['schemaVersion']==1 and n['publication']=='review_candidate_only' and n['asOf']==str(asof) and n['daily']['date']==str(asof) and (n['weekly']['start'],n['weekly']['end'])==(str(start),str(end)), 'n48_scope_or_period')
        require('financialIntelligence' not in n['daily'] and 'financialIntelligence' not in n['weekly'] and 'financialReviewEdition' not in n,'already_composed')
        require(p['schemaVersion']==1 and p['kind']=='retained_as_filed_performance_research' and p['asOf']==str(asof) and p['stage']==i['stage']==pins['stage'] and p['inventoryBlob']==pins['inventoryBlob'] and p['taxonomy']=='us-gaap' and p['currency']=='USD','packet_scope')
        require(all(p[k] is False for k in ('productionAuthorized','publicationAuthorized','valuationAuthorized')) and all(i[k] is False for k in ('productionAuthorized','publicationAuthorized')),'authority_flag')
        require(i['schemaVersion']==1 and i['kind']=='retained_sec_filing_inventory_full_cohort' and i['reviewDate']==str(asof) and i['completedWeek']==[str(start),str(end)] and i['currentWeekThroughReview']==[str(end+timedelta(days=1)),str(asof)] and i['newlyAcquired'] is None and i['financialEvents'] is None,'inventory_scope')
        index={r['cik']:r for r in i['issuers']}
        require(len(index)==len(i['issuers'])==i['totals']['issuers'] and set(sources)==set(index),'incomplete_or_duplicate_sources')
        totals=dict(issuers=len(index),records=0,accessions=0,sourceBytes=0,completedWeekMatches=0,currentWeekMatches=0)
        records={}
        for cik,r in index.items():
            require(re.fullmatch(r'\d{10}',cik) and r['path']==f'data/sec-companyfacts/{cik}.json','source_identity')
            raw=sources[cik];require(blob(raw)==r['blob'] and len(raw)==r['bytes'],'source_blob_mismatch')
            s=parse(raw);require(s['cik']==cik and s['taxonomy']=='us-gaap' and s['lastSuccess']==r['sourceClock'],'source_metadata')
            observed=clock(s['lastSuccess']).date();require(timedelta(0)<=asof-observed<=timedelta(days=pins['maxSourceAgeDays']),'source_stale_or_future')
            rows=s['records'];require(type(rows) is dict and len(rows)==r['records'],'source_count')
            groups={}
            for f in rows.values():
                require(day(f['filed'])<=observed and day(f['end'])<=day(f['filed']) and (f['start'] is None or day(f['start'])<=day(f['end'])),'fact_period')
                require(type(f['value']) in (int,float) and math.isfinite(f['value']),'invalid_fact_value')
                a=f['accession'];require(re.fullmatch(r'\d{10}-\d{2}-\d{6}',a),'accession')
                url=f'https://www.sec.gov/Archives/edgar/data/{int(cik)}/{a.replace("-", "")}/{a}-index.htm'
                require(f['sourceUrl']==url,'source_url')
                g=groups.setdefault(a,dict(accession=a,filed=f['filed'],form=f['form'],facts=0,sourceUrl=url))
                require((g['filed'],g['form'])==(f['filed'],f['form']),'conflicting_accession')
                g['facts']+=1
            gs=sorted(groups.values(),key=lambda x:(x['filed'],x['accession']))
            latest=max(g['filed'] for g in gs)
            cw=[g for g in gs if str(start)<=g['filed']<=str(end)];partial=[g for g in gs if str(end)<g['filed']<=str(asof)]
            require(r['latest']==[g for g in gs if g['filed']==latest] and r['completedWeek']==cw and r['currentWeekThroughReview']==partial and r['accessions']==len(gs),'inventory_reconciliation')
            for k,v in [('records',len(rows)),('accessions',len(gs)),('sourceBytes',len(raw)),('completedWeekMatches',len(cw)),('currentWeekMatches',len(partial))]:totals[k]+=v
            records[cik]=list(rows.values())
        require(totals==i['totals'],'inventory_totals')
        companies=[];seen=set()
        for c in p['companies']:
            cik,a=c['cik'],c['accession'];require(cik in index and cik not in seen,'duplicate_company');seen.add(cik)
            r=index[cik];src=c['source'];require(c['ticker'] in [x.split(':')[-1] for x in r['listingIds']] and src['blob']==r['blob'] and src['path']==r['path'] and src['sourceClock']==r['sourceClock'],'company_identity')
            actual=[f for f in records[cik] if f['accession']==a]
            require(actual and c['facts']==actual and all(f['filed']==src['filed'] and f['sourceUrl']==src['sourceUrl'] and f['form']=='10-Q' for f in actual),'fact_provenance')
            require(str(start)<=src['filed']<=str(asof),'filing_outside_review_window')
            lookup={}
            for f in actual:
                if f['unit']=='USD':
                    key=(f['tag'],f['start'],f['end']);require(key not in lookup,'duplicate_financial_fact');lookup[key]=f['value']
            clean=dict(ticker=c['ticker'],cik=cik,accession=a,source=copy.deepcopy(src),factCount=len(actual))
            for name in ('q','pq','y','py'):
                v=c[name];a0,b=day(v['start']),day(v['end']);days=(b-a0).days+1
                require((75<=days<=105 if name in ('q','pq') else 240<=days<=300) and b<=day(src['filed']),'unsupported_duration')
                vals={k:lookup.get((t,v['start'],v['end'])) for k,t in zip(FIELDS,TAGS)}
                for k,x in vals.items():same(v[k],x)
                ocf,ppe=vals['operatingCashFlow'],vals['ppePayments'];require(ppe is None or ppe>=0,'negative_ppe_payments')
                fcf=ocf-ppe if ocf is not None and ppe is not None else None;same(v['simpleFreeCashFlow'],fcf)
                rev,op=vals['revenue'],vals['operatingIncome'];margin=op/rev*100 if rev is not None and rev>0 and op is not None else None;ratio(v['operatingMarginPct'],margin)
                clean[name]=dict(start=str(a0),end=str(b),**vals,simpleFreeCashFlow=fcf,operatingMarginPct=margin)
            require(clean['q']['end']==clean['y']['end'] and clean['pq']['end']==clean['py']['end'] and day(clean['pq']['end'])<day(clean['q']['start']) and day(clean['py']['start'])<day(clean['y']['start']),'period_alignment')
            for name in ('balance','priorBalance'):
                v=c[name];day(v['end']);vals={k:lookup.get((t,None,v['end'])) for k,t in zip(BAL,BTAGS)}
                for k,x in vals.items():same(v[k],x)
                a1,b1=vals['currentLongTermDebt'],vals['noncurrentLongTermDebt'];debt=a1+b1 if a1 is not None and b1 is not None else None;same(v['combinedLongTermDebt'],debt)
                clean[name]=dict(end=v['end'],**vals,combinedLongTermDebt=debt)
            # Do not emit B04 comparative arithmetic: accounting scope remains unapproved.
            clean['comparisonAuthorized']=False;companies.append(clean)
        require(companies,'no_company_data')
        require({(c['cik'],c['accession']) for c in companies}=={(cik,g['accession']) for cik,r in index.items() for g in r['completedWeek']+r['currentWeekThroughReview']},'packet_cohort_mismatch')
        provenance=dict(policy=POLICY,asOf=str(asof),n48Sha256=sha(n48_raw),n48ArtifactSha256=pins['n48ArtifactSha256'],n48Run=pins['n48Run'],n48Attempt=pins['n48Attempt'],packetBlob=blob(packet_raw),inventoryBlob=blob(inventory_raw),stage=pins['stage'],maxSourceAgeDays=pins['maxSourceAgeDays'],sourceBlobs={k:r['blob'] for k,r in sorted(index.items())})
        edition=sha(canonical(provenance));slot=f'N48-financial-review:{asof}'
        out=copy.deepcopy(n);out['financialReviewEdition']=dict(id=edition,slot=slot,provenance=provenance,**AUTH)
        out['daily']['financialIntelligence']=dict(scope='retained_as_filed_research_not_accounting_certified',companies=companies,totals=totals,limitations=['Filing date is not first observation; current retained source bytes only.','Quarter and nine-month values are not TTM; simple FCF is OCF less tagged PPE payments; combined long-term debt is not total debt.','Missing facts remain null. No comparative, EPS, valuation, causal or publication authorization.'],**AUTH)
        out['weekly']['financialIntelligence']=dict(scope='retrospective_filing_dates_not_historical_edition',start=str(start),end=str(end),matchedAccessions=totals['completedWeekMatches'],weeklyPerformance=None,newlyAcquired=None,**AUTH)
        return dict(decision='review_candidate',slot=slot,editionId=edition,briefing=out,**AUTH)
    except (ValueError,TypeError,KeyError,AttributeError,OverflowError,RecursionError) as e:
        return dict(decision='hold',reason=str(e) if type(e) is ValueError else 'invalid_or_missing_input',**AUTH)


def initialize(path):
    """Explicit local review receipt setup only; no automatic creation on missing store."""
    with Path(path).open('xb'):pass
    with closing(sqlite3.connect(path)) as db:
        db.execute('CREATE TABLE editions(slot TEXT PRIMARY KEY, edition TEXT NOT NULL UNIQUE, digest TEXT NOT NULL, payload BLOB NOT NULL)')
        db.commit()


def _after_commit():
    """Crash-test seam; no external effect."""


def record(path, result):
    """One atomic receipt+review payload; trusted local caller/store only, not rollback-proof."""
    try:
        require(result['decision']=='review_candidate' and all(result[k] is False for k in AUTH),'not_review_candidate')
        d=result['briefing'];e=d['financialReviewEdition'];require(d['publication']=='review_candidate_only' and all(e[k] is False for k in AUTH) and e['id']==result['editionId']==sha(canonical(e['provenance'])) and e['slot']==result['slot']==f'N48-financial-review:{d["asOf"]}','invalid_edition')
        raw=canonical(d);digest=sha(raw)
        with closing(sqlite3.connect(Path(path).resolve().as_uri()+'?mode=rw',uri=True,isolation_level=None,timeout=3)) as db:
            db.execute('PRAGMA synchronous=FULL');db.execute('BEGIN IMMEDIATE')
            prev=db.execute('SELECT edition,digest,payload FROM editions WHERE slot=?',(result['slot'],)).fetchone()
            if prev:
                decision='duplicate_edition_hold' if prev==(result['editionId'],digest,raw) else 'conflicting_receipt_hold'
            else:
                db.execute('INSERT INTO editions VALUES (?,?,?,?)',(result['slot'],result['editionId'],digest,raw));decision='recorded_review'
            db.execute('COMMIT');_after_commit()
        return dict(decision=decision,digest=digest,**AUTH)
    except (sqlite3.Error,OSError,ValueError,TypeError,KeyError,AttributeError,OverflowError,RecursionError):
        return dict(decision='receipt_unavailable_or_unknown_hold',**AUTH)
