"""Official FRED/EIA series importer; credentials from GitHub Actions only."""
import json,math,os,re,urllib.parse,urllib.request,urllib.error,time
from datetime import date,datetime,timedelta,timezone
from html.parser import HTMLParser
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1]
FRED={'PCU483111483111':('US deep sea freight transportation producer price index','index Jun 1988=100'),'DGS2':('US 2-year Treasury yield','percent'),'DGS10':('US 10-year Treasury yield','percent'),'DFF':('US effective federal funds rate','percent'),'UNRATE':('US unemployment rate','percent'),'CPIAUCSL':('US consumer price index','index 1982-84=100'),'INDPRO':('US industrial production','index 2017=100'),'M2SL':('US M2 money stock','billion USD')}
BLS_PPI={'PCU483111483111','WPU301301','WPU301302','WPU1017','WPU0652'}
FRED.update({'WPU301301':('US deep sea water freight PPI','index Dec 2008=100'),'WPU301302':('US coastal and intercoastal water freight PPI','index Dec 2008=100'),'WPU1017':('US steel mill products PPI','index 1982=100'),'WPU0652':('US fertilizer materials PPI','index 1982=100')})
EIA={'RBRTE':('Brent crude spot price','USD/barrel'),'RWTC':('WTI Cushing crude spot price','USD/barrel')}
EIA.update({'RNGWHHD':('Henry Hub natural gas spot price','USD/MMBtu'),
            'EER_EPD2F_PF4_Y35NY_DPG':('New York Harbor No. 2 heating oil spot price','USD/gallon'),
            'EER_EPMRU_PF4_Y35NY_DPG':('New York Harbor conventional regular gasoline spot price','USD/gallon')})
# EIA API v2 route per series (verified against api.eia.gov 2026-12-13).
EIA_ROUTE={'RBRTE':'petroleum/pri/spt','RWTC':'petroleum/pri/spt','RNGWHHD':'natural-gas/pri/fut',
           'EER_EPD2F_PF4_Y35NY_DPG':'petroleum/pri/spt','EER_EPMRU_PF4_Y35NY_DPG':'petroleum/pri/spt'}
UA='StockwatchResearch/1.0 (+https://stocks.nordl.dev)'
def timestamp():
    return datetime.now(timezone.utc).isoformat(timespec='seconds').replace('+00:00','Z')
def request(url,timeout=22,attempts=1):
    """Retry only temporary transport/API failures; never disclose token URLs."""
    req=urllib.request.Request(url,headers={'User-Agent':UA,'Accept':'application/json'})
    for attempt in range(attempts):
        try:
            with urllib.request.urlopen(req,timeout=timeout) as response:
                raw=response.read(2000001)
                if len(raw)>2000000: raise ValueError('too_many_bytes')
            return json.loads(raw)
        except urllib.error.HTTPError as err:
            if attempt==attempts-1 or err.code not in (429,500,502,503,504):raise
        except (TimeoutError,urllib.error.URLError):
            if attempt==attempts-1:raise
        time.sleep(2*(attempt+1))
def number(value):
    try:
        n=float(value)
        return round(n,6) if math.isfinite(n) else None
    except (ValueError,TypeError): return None
def history(rows, date_field, val_field):
    points={}
    for row in rows:
        d=str(row.get(date_field) or '')
        n=number(row.get(val_field))
        if re.fullmatch(r'20\d\d-\d\d-\d\d',d) and n is not None: points[d]=n
    return [{'date':d,'value':n} for d,n in sorted(points.items())[-370:]]
def fred(key,series_id):
    params=urllib.parse.urlencode({'series_id':series_id,'api_key':key,'file_type':'json','limit':370,'sort_order':'desc'})
    data=request('https://api.stlouisfed.org/fred/series/observations?'+params)
    if not isinstance(data.get('observations'),list):raise ValueError('invalid_fred_response')
    rows=history(data['observations'],'date','value')
    if not rows:raise ValueError('empty_fred_response')
    item=observation('fred',series_id,*FRED[series_id],rows,'US','https://fred.stlouisfed.org/series/'+series_id,
        'FRED: source US Treasury/Federal Reserve/BLS; attribute and verify per-series use rights')
    if series_id in BLS_PPI:
        item.update(frequency='monthly',license='U.S. Bureau of Labor Statistics via FRED; public domain, citation requested')
    return item
def eia(key,series_id):
    params=urllib.parse.urlencode([('api_key',key),('frequency','daily'),('data[0]','value'),('facets[series][]',series_id),('sort[0][column]','period'),('sort[0][direction]','desc'),('length','370')])
    data=request('https://api.eia.gov/v2/'+EIA_ROUTE[series_id]+'/data/?'+params,timeout=60,attempts=2)
    raw=data.get('response',{}).get('data')
    if not isinstance(raw,list):raise ValueError('invalid_eia_response')
    # Do not let an impossible or conflicting date advance the freshness clock.
    values={}
    today=datetime.now(timezone.utc).date()
    for r in raw:
        if r.get('series')!=series_id:continue
        value=number(r.get('value'))
        if value is None:continue
        period=r.get('period')
        if not isinstance(period,str) or not re.fullmatch(r'20\d\d-\d\d-\d\d',period) or date.fromisoformat(period)>today:
            raise ValueError('invalid_eia_day')
        if period in values and values[period]!=value:raise ValueError('conflicting_eia_day')
        values[period]=value
    rows=[{'date':d,'value':values[d]} for d in sorted(values)[-370:]]
    if not rows:raise ValueError('empty_eia_response')
    return observation('eia',series_id,*EIA[series_id],rows,'Global','https://www.eia.gov/opendata/',
        'Source: U.S. Energy Information Administration (EIA); attribution required')
EIA_HISTORY={"RBRTE":("https://www.eia.gov/dnav/pet/hist/RBRTED.htm","Europe Brent Spot Price FOB"),
             "RWTC":("https://www.eia.gov/dnav/pet/hist/RWTCD.htm","Cushing, OK WTI Spot Price FOB"),
             "RNGWHHD":("https://www.eia.gov/dnav/ng/hist/rngwhhdD.htm","Henry Hub Natural Gas Spot Price"),
             "EER_EPD2F_PF4_Y35NY_DPG":("https://www.eia.gov/dnav/pet/hist/EER_EPD2F_PF4_Y35NY_DPGD.htm","New York Harbor No. 2 Heating Oil Spot Price FOB"),
             "EER_EPMRU_PF4_Y35NY_DPG":("https://www.eia.gov/dnav/pet/hist/EER_EPMRU_PF4_Y35NY_DPGD.htm","New York Harbor Conventional Gasoline Regular Spot Price FOB")}
# Unit phrase the official history page must show for the series.
EIA_HISTORY_UNIT={"USD/barrel":"Dollars per Barrel","USD/MMBtu":"Dollars per Million Btu","USD/gallon":"Dollars per Gallon"}
class HistoryRows(HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=True);self.row=None;self.cell=None;self.rows=[];self.title_text=[]
    def handle_starttag(self,tag,attrs):
        if tag=="tr":self.row=[];self.cell=None
        elif tag in ("td","th") and self.row is not None:self.cell=[]
    def handle_data(self,data):
        if self.cell is not None:self.cell.append(data)
        if len(self.title_text)<100000:self.title_text.append(data)
    def handle_endtag(self,tag):
        if tag in ("td","th") and self.cell is not None and self.row is not None:
            self.row.append(" ".join("".join(self.cell).split()));self.cell=None
        elif tag=="tr" and self.row is not None:
            self.rows.append(self.row);self.row=None;self.cell=None
def parse_eia_history(html,series_id,today=None):
    today=today or datetime.now(timezone.utc).date()
    _,title=EIA_HISTORY[series_id]
    parser=HistoryRows();parser.feed(html)
    page=" ".join(" ".join(parser.title_text).split())
    if title not in page or EIA_HISTORY_UNIT[EIA[series_id][1]] not in page:raise ValueError("history_series_identity")
    release=re.search(r"Release Date:\s*(\d{1,2}/\d{1,2}/\d{4})",page)
    if not release:raise ValueError("history_release_missing")
    released=datetime.strptime(release.group(1),"%m/%d/%Y").date()
    if released>today:raise ValueError("history_future_release")
    points={}
    for row in parser.rows:
        if len(row)<6 or any(row[6:]):continue
        match=re.fullmatch(r"(\d{4}) ([A-Za-z]{3})-\s*(\d{1,2}) to ([A-Za-z]{3})-\s*(\d{1,2})",row[0])
        if not match:continue
        y,month,day,endmonth,endday=match.groups()
        start=datetime.strptime(f"{y} {month} {day}","%Y %b %d").date()
        end=start+timedelta(days=4)
        if start.weekday()!=0 or end.strftime("%b")!=endmonth or end.day!=int(endday):raise ValueError("history_week_alignment")
        for i,cell in enumerate(row[1:]):
            if cell in ("","-","--","NA","W"):continue
            if not re.fullmatch(r"-?\d+(?:\.\d+)?",cell):raise ValueError("history_numeric_cell")
            observed=start+timedelta(days=i)
            if observed>min(today,released):raise ValueError("history_future_observation")
            value=number(cell)
            if value is None:raise ValueError("history_nonfinite")
            day=observed.isoformat()
            if day in points and points[day]!=value:raise ValueError("history_duplicate_conflict")
            points[day]=value
    if len(points)<20:raise ValueError("history_incomplete_table")
    return [{"date":d,"value":points[d]} for d in sorted(points)[-370:]],released.isoformat()
def eia_history(series_id):
    url,_=EIA_HISTORY[series_id]
    req=urllib.request.Request(url,headers={"User-Agent":UA,"Accept":"text/html"})
    with urllib.request.urlopen(req,timeout=30) as response:
        if response.geturl()!=url:raise ValueError("history_unexpected_redirect")
        raw=response.read(5000001)
    if len(raw)>5000000:raise ValueError("history_response_limit")
    rows,released=parse_eia_history(raw.decode("utf-8",errors="replace"),series_id)
    item=observation("eia",series_id,*EIA[series_id],rows,"Global",url,
        "Source: U.S. Energy Information Administration (EIA); attribution required")
    item.update(sourceReleaseDate=released,acquisition="official_daily_history")
    return item
EIA_CHECK_HISTORY_DAYS=7
# EIA publishes these daily prices once a week, on Wednesday through Tuesday.
# Just before a release the newest price is 8 days old, or 9 when the release
# is picked up after midnight UTC. Only older readings are really behind.
EIA_STALE_AFTER_DAYS=9
def eia_age(period):
    # A trading day is dated at midnight UTC in the dashboard.
    return (datetime.now(timezone.utc).date()-date.fromisoformat(period)).days


def newest_eia(key,series_id,prior=None):
    try:
        item=eia(key,series_id)
    except (TimeoutError,urllib.error.URLError) as err:
        # Only transport failures and temporary server faults. Never retry
        # through a different path after denial, throttling or a schema error.
        if isinstance(err,urllib.error.HTTPError) and err.code not in (500,502,503,504):raise
        item=eia_history(series_id)
        item["freshnessCheck"]={"status":"history_after_transport_error","errorType":type(err).__name__}
    else:
        if eia_age(item["period"])>=EIA_CHECK_HISTORY_DAYS:
            try:
                fallback=eia_history(series_id)
                if fallback["period"]>item["period"]:
                    item=fallback
                else:
                    item["freshnessCheck"]={"status":"history_not_newer","historyPeriod":fallback["period"],
                                            "historyRelease":fallback.get("sourceReleaseDate")}
            except Exception as err:
                # Do not log provider messages or secret-bearing request URLs.
                item["freshnessCheck"]={"status":"history_unavailable","errorType":type(err).__name__}
    if prior and prior.get("period","")>item["period"]:
        return {**prior,"freshnessCheck":{"status":"retained_newer_observation","candidatePeriod":item["period"]}}
    return item

def observation(provider,code,label,unit,rows,country,source,license):
    return {'key':provider+':'+code,'provider':provider,'label':label,'unit':unit,'country':country,
            'frequency':'business_day' if provider=='eia' else 'official_series',
            'period':rows[-1]['date'],'value':rows[-1]['value'],'history':rows,
            'sourceUrl':source,'license':license,'observedAt':timestamp()}
def build(root=ROOT):
    path=root/'data/economic-feeds.json'
    try: old=json.loads(path.read_text(encoding='utf8'))
    except (OSError,ValueError): old={}
    stored={s['key']:s for s in old.get('series',[]) if isinstance(s,dict) and s.get('key')}
    statuses={}
    for name,env,series,collector in [('fred','STOCKWATCH_FRED_API_KEY',FRED,fred),('eia','STOCKWATCH_EIA_API_KEY',EIA,eia)]:
        key=os.getenv(env,'').strip()
        prior=(old.get('sources') or {}).get(name,{})
        source='https://fred.stlouisfed.org/' if name=='fred' else 'https://www.eia.gov/opendata/'
        if not key:
            statuses[name]={'status':'awaiting_key','lastSuccessAt':prior.get('lastSuccessAt'),'sourceUrl':source}
            continue
        count,errors=0,[]
        for code in series:
            try:
                item=newest_eia(key,code,stored.get('eia:'+code)) if name=='eia' else collector(key,code)
                stored[item['key']]=item
                count+=1
            except Exception as err:
                issue={'series':code,'errorType':type(err).__name__}
                if isinstance(err,urllib.error.HTTPError):issue['httpStatus']=int(err.code)
                errors.append(issue) # Never serialize errors or request URLs containing keys
        statuses[name]={'status':'ok' if count==len(series) else 'partial_error' if count else 'error',
                       'records':count,'expected':len(series),'errors':errors,'sourceUrl':source,
                       'lastSuccessAt':timestamp() if count else prior.get('lastSuccessAt')}
        if name=='eia':
            # Successful requests and recent observations are separate facts.
            # Preserve the last successful retrieval time even on a stale run.
            stale=[]
            for code in sorted(EIA):
                record=stored.get('eia:'+code)
                if record is None:continue
                try:
                    if eia_age(record['period'])>EIA_STALE_AFTER_DAYS:stale.append(code)
                except (KeyError,ValueError,TypeError):
                    stale.append(code)
            if stale:
                print('EIA stale observations: '+', '.join(stale))
            statuses[name]['staleSeries']=stale
            if stale and statuses[name]['status']=='ok':
                statuses[name]['status']='stale'
    output={'generated':timestamp(),'notice':'Official dated observations, not tradable quotes; per-series reuse rights apply.',
            'series':sorted(stored.values(),key=lambda s:s['key']),'sources':statuses}
    path.parent.mkdir(parents=True,exist_ok=True)
    path.write_text(json.dumps(output,indent=2,ensure_ascii=False)+'\n',encoding='utf8')
    print('Economic sources: '+', '.join(k+'='+v['status'] for k,v in statuses.items())+'; series='+str(len(stored)))
    return output
if __name__=='__main__':build()
