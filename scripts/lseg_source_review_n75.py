"""Bounded review of official LSEG public delayed post-trade minute files.
No price output, signed URL logging, raw persistence, publication, or new schedule.
"""
import csv,io,json,re
from datetime import datetime,timezone,timedelta
from decimal import Decimal, InvalidOperation
from pathlib import Path
from urllib.parse import urlsplit,urlencode,unquote
from urllib.request import Request,build_opener,HTTPRedirectHandler
from urllib.error import HTTPError
ROOT=Path(__file__).resolve().parents[1]
API="https://dmd.lseg.com/api/web/"
class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self,*args,**kwargs):return None
def read(url,limit):
    with build_opener(NoRedirect()).open(Request(url,headers={"User-Agent":"Nordl Stockwatch source review (+https://stocks.nordl.dev/)","Accept-Encoding":"identity"}),timeout=30) as r:
        if r.status!=200 or r.geturl()!=url:raise ValueError("unexpected source response")
        raw=r.read(limit+1)
    if not 0<len(raw)<=limit:raise ValueError("source size")
    return raw
def safe_signed(url):
    u=urlsplit(url)
    if u.scheme!="https" or not u.hostname or not (u.hostname.endswith(".amazonaws.com") or u.hostname=="dmd.lseg.com") or u.username or u.password or u.port or u.fragment:raise ValueError("download host")
    return url
def choose(doc,now):
    rows=doc["result"]["initialPayloadResponse"]["fileDetails"]["LSE Post-Trade Documents"]
    if not isinstance(rows,list) or len(rows)>10000:raise ValueError("file inventory")
    candidates={}
    for row in rows:
        name=row["fileName"];match=re.fullmatch(r"XLON-post-(\d{4}-\d{2}-\d{2})T(\d{2})_(\d{2})\.csv",name)
        if not match:continue
        t=datetime.fromisoformat(match[1]+"T"+match[2]+":"+match[3]+":00+00:00")
        if t>now-timedelta(minutes=16) or t<now-timedelta(days=4):continue
        if t.hour!=16 or not 25<=t.minute<=40:continue
        key=unquote(row["fileKey"])
        if not key or len(key)>1024 or any(ord(x)<32 for x in key):raise ValueError("file key")
        if name in candidates and candidates[name]!=key:raise ValueError("ambiguous file")
        candidates[name]=key
    if not candidates:raise ValueError("no offered closing-period files")
    latest=max(x[10:20] for x in candidates)
    # Six files near the close, only from the most recent offered session.
    return sorted(((n,k) for n,k in candidates.items() if n[10:20]==latest),key=lambda x:(abs(int(x[0].removesuffix(".csv").rsplit("_",1)[1])-30),x[0]))[:6]
def valid_isin(code):
    if not re.fullmatch(r"[A-Z]{2}[A-Z0-9]{9}[0-9]",code):return False
    digits="".join(str(ord(c)-55) if c.isalpha() else c for c in code)
    total=0
    for i,d in enumerate(reversed(digits)):
        n=int(d)*(2 if i%2 else 1);total+=n//10+n%10
    return total%10==0
def positive_price(value):
    try:
        if not re.fullmatch(r"[0-9]{1,18}(?:\.[0-9]{1,13})?",value.strip()):return False
        return Decimal(value.strip())>0
    except InvalidOperation:return False
def metadata_code(value,pattern):
    if not value:return "blank"
    return value if re.fullmatch(pattern,value) else "other"
def inspect(raw,targets):
    reader=csv.DictReader(io.StringIO(raw.decode("utf-8-sig")),delimiter=";")
    if not reader.fieldnames or len(set(reader.fieldnames))!=len(reader.fieldnames):raise ValueError("source headers")
    norm={re.sub(r"[^a-z0-9]","",x.lower()):x for x in reader.fieldnames}
    if len(norm)!=len(reader.fieldnames):raise ValueError("ambiguous normalized headers")
    def field(names):
        hits=[norm[x] for x in names if x in norm]
        if len(hits)!=1:raise ValueError("source schema")
        return hits[0]
    # The internal instrumentId and regulatory identification code coexist.
    # Only the latter is an ISIN; never join using the exchange internal ID.
    print("N75_LSEG_FIELDS "+json.dumps(sorted(norm)),flush=True)
    isin=field(("instrumentidentificationcode","isin"))
    price=field(("mifidprice","price","tradeprice"))
    venue=field(("venueofexecution","executionvenue"))
    unit=field(("pricecurrency","currency"))
    code_type=norm.get("instrumentidentificationcodetype")
    rows=0;matched=set();identity_hits=set();venue_hits=set();unit_hits=set();blank_type_hits=set();explicit_type_hits=set();types={};venues={};units={};notations={};trade_types={};flags={};valid_timestamps=set()
    for r in reader:
        rows+=1
        if rows>300000 or None in r or any(v is None for v in r.values()):raise ValueError("row bounds")
        code=r[isin].strip()
        if code not in targets or not valid_isin(code):continue
        ident=targets[code];identity_hits.add(ident)
        typ=r[code_type].strip() if code_type else "absent"
        mic=r[venue].strip();currency=r[unit].strip()
        # Metadata only: do not log row values or transaction IDs.
        for value,counts,pattern in ((typ,types,r"[A-Za-z0-9_]{1,24}"),(mic,venues,r"[A-Z0-9]{4}"),(currency,units,r"[A-Za-z]{3}")):
            key=metadata_code(value,pattern)
            counts[key]=counts.get(key,0)+1
        if mic!="XLON":continue
        venue_hits.add(ident)
        if currency not in {"GBP","GBX","GBp"}:continue
        unit_hits.add(ident)
        # XLON equity files can leave the generic identifier-type field blank.
        # This is review-only: exact registered ISIN + checksum + MIC + currency
        # are required; never accept an explicitly conflicting identifier type.
        if typ not in {"","ISIN","ISIN_CODE"}:continue
        (blank_type_hits if typ=="" else explicit_type_hits).add(ident)
        for key,counts in (("pricenotation",notations),("type",trade_types)):
            if key in norm:
                value=metadata_code(r[norm[key]].strip(),r"[A-Za-z0-9_]{1,24}")
                counts[value]=counts.get(value,0)+1
        if "mifidflags" in norm:
            for flag in r[norm["mifidflags"]].split(","):
                flag=metadata_code(flag.strip(),r"[A-Z0-9]{1,8}")
                flags[flag]=flags.get(flag,0)+1
        if "tradingdateandtime" in norm and "publicationdateandtime" in norm:
            try:
                traded=datetime.fromisoformat(r[norm["tradingdateandtime"]].strip().replace("Z","+00:00"))
                published=datetime.fromisoformat(r[norm["publicationdateandtime"]].strip().replace("Z","+00:00"))
                if traded.tzinfo and published.tzinfo and traded<=published:valid_timestamps.add(ident)
            except ValueError:pass
        if positive_price(r[price]):matched.add(ident)
    return {"rows":rows,"matched":matched,"fields":list(norm),"identityMatches":sorted(identity_hits),"venueMatches":sorted(venue_hits),"currencyMatches":sorted(unit_hits),"identifierTypes":types,"executionMics":venues,"currencyUnits":units,"blankTypeMatches":sorted(blank_type_hits),"explicitTypeMatches":sorted(explicit_type_hits),"priceNotations":notations,"tradeTypes":trade_types,"tradeFlags":flags,"validTimestampMatches":sorted(valid_timestamps)}
def main():
    inv=json.loads((ROOT/"data/listing-coverage-v1.json").read_text())["records"]
    targets={r["isin"]:r["id"] for r in inv if r.get("mic")=="XLON" and not r.get("priceDate")}
    if len(targets)!=6 or any(not valid_isin(i) for i in targets):raise ValueError("London cohort changed")
    doc=json.loads(read(API+"files",16*1024*1024))
    offered=doc["result"]["initialPayloadResponse"]["fileDetails"]["LSE Post-Trade Documents"]
    names=[x["fileName"] for x in offered if isinstance(x.get("fileName"),str) and re.fullmatch(r"XLON-post-\d{4}-\d{2}-\d{2}T\d{2}_\d{2}\.csv",x["fileName"])]
    print("N75_LSEG_INVENTORY "+json.dumps({"offered":len(offered),"recognized":len(names),"first":min(names,default=None),"last":max(names,default=None)}),flush=True)
    files=choose(doc,datetime.now(timezone.utc))
    matched=set();reports=[]
    for name,key in files:
        signed=json.loads(read(API+"download?"+urlencode({"fileName":key}),65536))["result"]["preSignedUrl"]
        result=inspect(read(safe_signed(signed),32*1024*1024),targets)
        matched.update(result["matched"]);reports.append({"file":name,"rows":result["rows"],"matched":len(result["matched"]),"fieldNames":result["fields"],**{k:result[k] for k in ("identityMatches","venueMatches","currencyMatches","identifierTypes","executionMics","currencyUnits","blankTypeMatches","explicitTypeMatches","priceNotations","tradeTypes","tradeFlags","validTimestampMatches")}})
        # Inspect all six selected files for metadata variation even after matching all targets.
    print("N75_LSEG_REVIEW "+json.dumps({"targets":len(targets),"files":reports,"matchedListings":sorted(matched),"candidateCount":len(matched),"pricesPublished":0,"rawRowsRetained":0,"notice":"Exact registered ISIN and positive numeric price presence only; blank type is separately reported. Corrections, trade eligibility, source rights, timestamps and freshness remain before publication."}),flush=True)
if __name__=="__main__":
    try:main()
    except HTTPError as e:
        print("N75_LSEG_HTTP "+str(e.code),flush=True);raise SystemExit(1)
    except (OSError,ValueError,TypeError,KeyError) as e:
        labels={"unexpected source response","source size","download host","file inventory","file key","ambiguous file","no offered closing-period files","source headers","ambiguous normalized headers","source schema","row bounds","London cohort changed"}
        reason=str(e) if type(e) is ValueError and str(e) in labels else "unclassified"
        print("N75_LSEG_FAILURE "+json.dumps({"type":type(e).__name__,"reason":reason}),flush=True);raise SystemExit(1)
