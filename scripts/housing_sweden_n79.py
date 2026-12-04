"""Review Statistics Sweden TAB1169 official annual municipal house purchases by property type.
Keep original source units and labels. Do not equate metro regions and municipalities.
"""
import csv,hashlib,io,json,re,zipfile,unicodedata
from collections import Counter
from decimal import Decimal,InvalidOperation
from urllib.request import Request,urlopen
URL="https://www.statistikdatabasen.scb.se/Resources/PX/bulk/ssd/en/TAB1169_en.zip"
PAGE="https://www.statistikdatabasen.scb.se/pxweb/en/ssd/START__BO__BO0501__BO0501B/FastprisSHRegionAr/"
TARGET={"0180":"Stockholm","1480":"Göteborg","1280":"Malmö","0380":"Uppsala","0580":"Linköping","1880":"Örebro","1980":"Västerås","1283":"Helsingborg","0680":"Jönköping","2480":"Umeå","0581":"Norrköping","2281":"Sundsvall","2580":"Luleå","0980":"Gotland","1281":"Lund"}
MAX=16*1024*1024
def extract(raw):
    with zipfile.ZipFile(io.BytesIO(raw)) as z:
        files=[f for f in z.infolist() if not f.is_dir()]
        if not 1<=len(files)<=10 or sum(f.file_size for f in files)>64*1024*1024:raise ValueError("archive bound")
        candidates=[f for f in files if f.filename.lower().endswith(".csv")]
        if len(candidates)!=1:raise ValueError("CSV identity")
        return z.read(candidates[0])
def normalize(raw):
    for enc in ("utf-8-sig","cp1252"):
        try:s=raw.decode(enc);break
        except UnicodeDecodeError:continue
    else:raise ValueError("encoding")
    dialect=csv.Sniffer().sniff(s[:8192],delimiters=";,\t")
    r=csv.DictReader(io.StringIO(s),dialect=dialect,strict=True)
    fields=r.fieldnames or []
    print("N79_SCB_FIELDS "+json.dumps(fields,ensure_ascii=True),flush=True)
    if not 3<=len(fields)<=150 or len(set(fields))!=len(fields):raise ValueError("schema")
    region=[f for f in fields if f.strip().lower()=="region"]
    year=[f for f in fields if f.strip().lower()=="year"]
    obs=[f for f in fields if f.strip().lower() in {"observations","observation","contents"}]
    segment=[f for f in fields if f.strip().lower()=="type of real estate"]
    if len(region)!=1 or len(segment)>1:raise ValueError("region/property dimension")
    segments=set()
    regions=set();counts=Counter();examples=[];rows=0;observations=[];source_labels=set();metric_labels=set();seen=set()
    for row in r:
        rows+=1
        if rows>200000 or None in row or any(v is None for v in row.values()):raise ValueError("row bounds")
        label=row[region[0]].strip()
        if len(source_labels)<500:source_labels.add(label)
        if len(obs)==1:metric_labels.add(row[obs[0]].strip())
        property_type=row[segment[0]].strip() if segment else "unspecified fixture"
        segments.add(property_type)
        match=re.fullmatch(r"(\d{4})\s+(.+)",label)
        if match:code,name=match.groups()
        else:
            # Exact official English/Swedish municipality labels when bulk data omits codes.
            aliases={"gothenburg":"1480","malmo":"1280","orebro":"1880","vasteras":"1980","jonkoping":"0680","umea":"2480","lulea":"2580","linkoping":"0580","norrkoping":"0581"}
            lookup={v.casefold():k for k,v in TARGET.items()}|aliases
            code=lookup.get(unicodedata.normalize("NFC",label).casefold());name=TARGET.get(code,"")
        if code not in TARGET:continue
        allowed={TARGET[code].casefold()}
        allowed.update({"1480":{"gothenburg"},"1280":{"malmo"}}.get(code,set()))
        if unicodedata.normalize("NFC",name).casefold() not in allowed:raise ValueError("municipality name conflict")
        regions.add(code)
        if len(examples)<5:examples.append({k:row[k] for k in fields[:12]})
        # The bulk format can encode years in columns. Review only exact annual,
        # purchase-count and purchase-price metrics, preserving raw values.
        if len(obs)==1:
            metric=row[obs[0]].strip()
            if metric not in {"Number","Purchase price, average in 1 000 SEK"}:continue
            columns=[(row[year[0]],f) for f in fields if f.strip().lower() in {"value","values","sold one- and two-dwelling buildings"} or f not in region+year+obs+segment and len(fields)==5] if len(year)==1 else [(f,f) for f in fields if re.fullmatch(r"20\d\d",f)]
            for yr,col in columns:
                if not "2020"<=yr<="2025":continue
                value=row[col].strip()
                try:v=Decimal(value.replace(" ","").replace(",","."))
                except InvalidOperation:counts["withheldOrMissing"]+=1;continue
                if not v.is_finite() or v<0 or (metric!="Number" and v<=0):raise ValueError("value")
                key=(code,yr,metric,property_type)
                if key in seen:raise ValueError("duplicate observation")
                seen.add(key)
                observations.append({"municipalityCode":code,"label":name,"year":yr,"metric":metric,"propertyType":property_type,"rawValue":value})
    print("N79_SCB_LABELS "+json.dumps({"regionExamples":sorted(source_labels)[:60],"targetLabels":[x for x in sorted(source_labels) if any(v.casefold() in x.casefold() for v in TARGET.values())][:50],"metrics":sorted(metric_labels),"propertyTypes":sorted(segments)},ensure_ascii=True),flush=True)
    if not regions:raise ValueError("no target geography")
    if not observations:raise ValueError("no supported numeric observations")
    print("N79_SCB_FORMAT "+json.dumps({"rows":rows,"targetCodes":sorted(regions),"examples":examples,"encoding":enc,"delimiter":dialect.delimiter},ensure_ascii=True),flush=True)
    return {"source":"Statistics Sweden TAB1169","sourceUrl":PAGE,"license":"CC0-1.0","sourceRows":rows,"municipalityCodes":sorted(regions),"numericReviewed":len(observations),"missingOrWithheld":counts["withheldOrMissing"],"observations":observations,"published":False}
def main():
    with urlopen(Request(URL,headers={"User-Agent":"Nordl public statistics research","Accept-Encoding":"identity"}),timeout=60) as r:
        if r.status!=200 or r.geturl()!=URL:raise ValueError("source response")
        raw=r.read(MAX+1)
    if not 0<len(raw)<=MAX:raise ValueError("download bound")
    d=normalize(extract(raw))
    if any(x["propertyType"]=="unspecified fixture" for x in d["observations"]):raise ValueError("property type required")
    d["sha256"]=hashlib.sha256(raw).hexdigest()
    print("N79_SCB_RESULT "+json.dumps(d,ensure_ascii=True),flush=True)
if __name__=="__main__":main()
