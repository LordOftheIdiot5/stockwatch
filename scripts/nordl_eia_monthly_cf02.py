"""CF02a: official EIA monthly spot price history, independent source review."""
import hashlib,json,math,re,sys
from datetime import date,datetime,timezone
from urllib.request import Request,build_opener,HTTPRedirectHandler
from economic_feeds import HistoryRows
SOURCES={
 "brent":("https://www.eia.gov/dnav/pet/hist/leafhandler.ashx?f=m&n=pet&s=rbrte","Europe Brent Spot Price FOB","Dollars per Barrel","USD/barrel"),
 "wti":("https://www.eia.gov/dnav/pet/hist/leafhandler.ashx?f=m&n=pet&s=rwtc","Cushing, OK WTI Spot Price FOB","Dollars per Barrel","USD/barrel"),
 "henry_hub":("https://www.eia.gov/dnav/ng/hist/rngwhhdm.htm","Henry Hub Natural Gas Spot Price","Dollars per Million Btu","USD/MMBtu")}
TERMS="https://www.eia.gov/about/copyrights_reuse.php"
UPSTREAM_EVIDENCE="https://www.eia.gov/outlooks/steo/archives/nov25.pdf#page=33"
MONTHS="Jan Feb Mar Apr May Jun Jul Aug Sep Oct Nov Dec".split()
class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self,*args,**kwargs):return None
def parse(raw,key,today):
    if not 0<len(raw)<=2_000_000:raise ValueError("response bound")
    url,title,source_unit,unit=SOURCES[key]
    parser=HistoryRows();parser.feed(raw.decode("utf-8",errors="strict"))
    page=" ".join(" ".join(parser.title_text).split())
    # EIA typography may differ across its petroleum and gas templates.
    # Require the full benchmark title and unit; only case is normalized.
    title_ok=title.casefold() in page.casefold()
    unit_ok=source_unit.casefold() in page.casefold()
    if not title_ok or not unit_ok:
        print("CF02_EIA_IDENTITY_DIAGNOSTIC "+json.dumps({"series":key,"titleMatched":title_ok,"unitMatched":unit_ok,"responseBytes":len(raw),"sha256":hashlib.sha256(raw).hexdigest()},sort_keys=True),flush=True)
        raise ValueError("series identity")
    release=re.search(r"Release Date:\s*(\d{1,2}/\d{1,2}/\d{4})",page)
    if not release:raise ValueError("release date")
    released=datetime.strptime(release.group(1),"%m/%d/%Y").date()
    if released>today:raise ValueError("future release")
    header=False;points={};years=set()
    for row in parser.rows:
        if [c.lower() for c in row[:13]]==["year",*[m.lower() for m in MONTHS]]:
            header=True;continue
        if not header or not row or not re.fullmatch(r"\d{4}",row[0]):continue
        y=int(row[0])
        if len(row)!=13 or not 1900<=y<=today.year or y in years:raise ValueError("year row")
        years.add(y)
        for month,cell in enumerate(row[1:],1):
            if cell in ("","-","--","NA","W"):continue
            if not re.fullmatch(r"-?\d+(?:\.\d+)?",cell):raise ValueError("numeric cell")
            value=float(cell)
            if not math.isfinite(value) or abs(value)>10000:raise ValueError("value bound")
            if date(y,month,1)>=date(released.year,released.month,1):raise ValueError("incomplete or future month")
            points[f"{y:04d}-{month:02d}"]=value
    if not header:raise ValueError("month header")
    if not 240<=len(points)<=1600:raise ValueError("historical coverage")
    periods=sorted(points)
    def idx(p):return int(p[:4])*12+int(p[-2:])-1
    return {"id":key,"source":"U.S. Energy Information Administration","sourceUrl":url,"sourceReleaseDate":released.isoformat(),
            "attribution":"Source: U.S. Energy Information Administration ("+released.isoformat()+").",
            "reuseTerms":TERMS,"upstreamProviderEvidence":"Refinitiv (LSEG) via EIA; STEO Table 2",
            "upstreamEvidenceUrl":UPSTREAM_EVIDENCE,"rightsStatus":"third_party_permission_unverified",
            "retentionApproved":False,"publicationApproved":False,"archiveWritten":False,"publicPublication":False,
            "unit":unit,"frequency":"monthly","kind":"official_spot_price",
            "sourceSha256":hashlib.sha256(raw).hexdigest(),"history":[[p,points[p]] for p in periods],
            "firstPeriod":periods[0],"lastPeriod":periods[-1],"records":len(points),
            "internalMissingMonths":idx(periods[-1])-idx(periods[0])+1-len(points)}
def acquire(key,today):
    url=SOURCES[key][0]
    with build_opener(NoRedirect()).open(Request(url,headers={"User-Agent":"Nordl public statistics research","Accept":"text/html"}),timeout=45) as response:
        if response.status!=200 or response.geturl()!=url:raise ValueError("response scope")
        raw=response.read(2_000_001)
    return parse(raw,key,today)
def main():
    today=datetime.now(timezone.utc).date()
    failures=0
    for key in SOURCES:
        try:
            item=acquire(key,today)
            # Do not publish, persist or emit source price values in review.
            print("CF02_EIA_MONTHLY "+json.dumps({k:v for k,v in item.items() if k!="history"},sort_keys=True),flush=True)
        except Exception as exc:
            reasons={"response bound","series identity","release date","future release","year row","numeric cell","value bound","incomplete or future month","month header","historical coverage","response scope"}
            reason=str(exc) if isinstance(exc,ValueError) and str(exc) in reasons else type(exc).__name__
            print("CF02_EIA_MONTHLY_FAILED "+json.dumps({"series":key,"reason":reason}),flush=True)
            failures+=1
    if failures:raise ValueError("incomplete source review")
if __name__=="__main__":
    try:main()
    except Exception:sys.exit(1)
