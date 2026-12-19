"""Aquis UK public previous-day source review for ten existing London/Swiss IDs.
No quote storage, publication, currency conversion or new source rights.
"""
import csv,io,json,re
from collections import Counter
from datetime import datetime,timezone,date
from html.parser import HTMLParser
from urllib.request import Request,urlopen
from urllib.parse import urlsplit
from aquis_daily_recovery import ROOT,MAX_BYTES,MAX_ROWS,native_fields,native_timestamp,schema,clean,stamp
from exchange_identity import valid_isin
PAGE="https://www.aquis.eu/markets/statistics"
HOST="aquis-public-files.s3.eu-west-2.amazonaws.com"
PATTERN=re.compile(r"/market_data/production/UK_POST_(\d{4}-\d{2}-\d{2})\.csv")
class Links(HTMLParser):
    def __init__(self):super().__init__(convert_charrefs=True);self.urls=[]
    def handle_starttag(self,tag,attrs):
        if tag=="a":
            href=dict(attrs).get("href","")
            if href:self.urls.append(href)
def discover(html,today):
    p=Links();p.feed(html);found={}
    for url in p.urls:
        u=urlsplit(url);m=PATTERN.fullmatch(u.path)
        if u.scheme!="https" or u.netloc!=HOST or u.query or u.fragment or not m:continue
        d=date.fromisoformat(m[1])
        if 1<=(today-d).days<=7:found[d]=url
    if not found:raise ValueError("official previous-day UK source link absent")
    return found[max(found)]
def fetch(url,cap):
    with urlopen(Request(url,headers={"User-Agent":"Nordl Stockwatch research (+https://stocks.nordl.dev/)","Accept-Encoding":"identity"}),timeout=90) as r:
        if r.status!=200 or r.geturl()!=url:raise ValueError("source response")
        raw=r.read(cap+1)
    if not 0<len(raw)<=cap:raise ValueError("source bound")
    return raw
def targets(inv):
    out={}
    for r in inv:
        if r.get("mic") not in {"XLON","XSWX"} or r.get("priceDate"):continue
        isin=r.get("isin")
        if not valid_isin(isin) or isin in out:raise ValueError("invalid or duplicate identity")
        out[isin]=r["mic"]
    if len(out)!=10:raise ValueError("target denominator changed; review")
    return out
def permitted_units(mic):
    return {"GBP","GBX","GBp"} if mic=="XLON" else {"CHF"}
def inspect(raw,mapping,expected):
    counts=Counter();matched=set();units=Counter()
    first=raw.split(b"\n",1)[0].decode("utf-8-sig")
    if raw.lstrip().startswith(b"{{") or "msgtype" in first.lower():
        defs={};ambiguous=set();trades=Counter()
        for n,line in enumerate(io.BytesIO(raw),1):
            if n>MAX_ROWS:raise ValueError("row cap")
            r=native_fields(line.decode("utf-8-sig"));counts["sourceRows"]+=1
            msg=r["msgtype"];sid=r.get("securityid","")
            if not sid.isdigit():raise ValueError("native security ID")
            if msg=="8":
                i=r.get("isin");mic=r.get("mic");unit=r.get("currency")
                if i not in mapping or mapping[i]!=mic or unit not in permitted_units(mic):continue
                if r.get("teststock") not in {"0","False","false"} or r.get("ispricedasrate") not in {"0","False","false"} or r.get("tradeable") not in {"1","True","true"}:continue
                identity=(i,mic,unit)
                if sid in defs and defs[sid]!=identity:ambiguous.add(sid)
                defs[sid]=identity
            elif msg=="5" and r.get("mic")=="AQXE" and r.get("tradetype") in {"1","2"}:
                t=native_timestamp(r.get("timestamp",""));pub=native_timestamp(r.get("pubtimestamp",""))
                if t.date()==expected and pub>=t:trades[sid]+=1
            elif msg=="6":counts["bustMessages"]+=1
        for sid,(i,mic,unit) in defs.items():
            if sid not in ambiguous and trades[sid]:
                matched.add(i);units[unit]+=1
        fmt="native identity/trade presence"
    else:
        delim,width,idx=schema(first)
        stream=io.StringIO(raw.decode("utf-8-sig"));stream.readline()
        for n,row in enumerate(csv.reader(stream,delimiter=delim,strict=True,skipinitialspace=True),1):
            if n>MAX_ROWS or len(row)!=width:raise ValueError("row bound or width")
            counts["sourceRows"]+=1
            get=lambda k:clean(row[idx[k]])
            i=get("isin")
            if i not in mapping or get("venue")!="AQXE" or get("currency") not in permitted_units(mapping[i]):continue
            t=stamp(get("trade"));p=stamp(get("publication"))
            if t.date()!=expected or p<t:continue
            matched.add(i);units[get("currency")]+=1
        fmt="CSV trade presence"
    return {"format":fmt,"sourceRows":counts["sourceRows"],"candidateListings":len(matched),"byPrimaryMic":dict(Counter(mapping[i] for i in matched)),"observedUnitCounts":dict(units),"tradeDate":str(expected),"pricePublication":False,"rawRetention":False,"notice":"Trade presence only; cancellation, correction, scale and reuse checks remain before price acceptance."}
def main():
    now=datetime.now(timezone.utc)
    url=discover(fetch(PAGE,4*1024*1024).decode("utf-8"),now.date())
    expected=date.fromisoformat(PATTERN.fullmatch(urlsplit(url).path)[1])
    inv=json.loads((ROOT/"data/listing-coverage-v1.json").read_text())["records"]
    mapping=targets(inv)
    raw=fetch(url,MAX_BYTES)
    print("AQUIS_UK_SOURCE "+json.dumps({"sourceDate":str(expected),"bytes":len(raw),"targetListings":len(mapping)}),flush=True)
    d=inspect(raw,mapping,expected);print("AQUIS_UK_REVIEW "+json.dumps(d,sort_keys=True),flush=True)
    if not d["candidateListings"]:raise ValueError("no exact matched trade presence")
if __name__=="__main__":main()
