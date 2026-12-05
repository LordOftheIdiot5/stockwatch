"""Archive only reviewed open statistical snapshots, not exchange prices.
Content-addressed immutable normalized snapshots; no claim of raw source or D1 ingestion.
"""
import json,hashlib,math,re
from pathlib import Path
HOUSING={
 "housing-n77.json":{"FI":("Statistics Finland, StatFin 15iq","CC BY 4.0"),"EU":("Eurostat prc_hpi_cap_a","Eurostat reuse policy; attribution required")},
 "housing-norway-n77.json":{"NO":("Statistics Norway, StatBank 14310","CC BY 4.0")},
 "housing-uk-h93-compact.json":{"UK":("UK House Price Index, September 2026 release","OGL v3.0")},
 "housing-sweden-n79.json":{"SE":("Statistics Sweden TAB1169","CC0-1.0")},
 "housing-denmark-n80.json":{"DK":("Finans Danmark, Boligmarkedsstatistikken BM010","Attribution required")},
 "housing-netherlands-n85.json":{"NL":("Statistics Netherlands, CBS StatLine 83625ENG","Reproduction permitted with Statistics Netherlands attribution")},
}
LONG_HOUSING={
 "housing-history-h109.json":("housing-history-h109-v1",9912,369,{"DK":("Finans Danmark, Boligmarkedsstatistikken BM010","Attribution required",5289),"NOI":("Statistics Norway, StatBank 07221","CC BY 4.0",2820),"NOFQ":("Statistics Norway, StatBank 05963","CC BY 4.0",1200),"NOFA":("Statistics Norway, StatBank 06035","CC BY 4.0",603)}),
 "housing-finland-h110.json":("housing-history-h110-v1",3414,201,{"FII":("Statistics Finland, StatFin 15it","CC BY 4.0",2820),"FIA":("Statistics Finland, StatFin 13mx","CC BY 4.0",594)})
}
MORTGAGE={
 "housing-mortgage-h113.json":("ECB MFI interest rate statistics (MIR)",3994,21,"6e10df6620da8fe82ea13156426d9a9b19435bd71fc902900f7aee49ccf00eb9"),
 "housing-mortgage-h114.json":("Statistics Norway StatBank 10729",465,3,"b4db83f381480b3f633f347afe65b8896bc00e08b2487226e48a8472f37007bf")
}
OTHER={
 "housing-geography-n77.json":("Natural Earth 1:10m populated places simple, v5.1.2","Public domain"),
 "materials-n77.json":("USGS Mineral Commodity Summaries 2026","CC0-1.0"),
 "mineral-facility-summary-n78.json":("https://www.usgs.gov/data/mines-smelters-refineries-and-recycling-facilities-united-states","CC0-1.0"),
 "mineral-geography-n82.json":("USGS PP1802 global critical mineral geography","CC0-1.0"),
}
def verify(filename,d):
    if d.get("schemaVersion")!=1:raise ValueError("schema")
    if filename in MORTGAGE:
        source,n,g,digest=MORTGAGE[filename]
        if d.get("source")!=source or d.get("sourceSha256")!=digest or d.get("observationCount")!=n or len(d.get("groups",[]))!=g or d.get("retrievedAt")!="2026-12-05":raise ValueError("mortgage receipt")
        ecb=filename=="housing-mortgage-h113.json"
        if ecb:
            keys=set("U2 AT BE CY DE EE ES FI FR GR HR IE IT LT LU LV MT NL PT SI SK".split())
            if d.get("unit")!="percent per annum" or d.get("terms")!="https://www.ecb.europa.eu/services/using-our-site/disclaimer/html/index.en.html" or d.get("attribution")!="Source: ECB statistics, MFI interest rate statistics (MIR)." or not d.get("sourceUrl","").startswith("https://data-api.ecb.europa.eu/service/data/MIR/M.") or d.get("missingCells")!=225:raise ValueError("ECB source scope")
            pattern=r"20\d\d-(0[1-9]|1[0-2])";first,last="2010-01","2026-10"
        else:
            keys={("Households",x,"Interest rates on new loans") for x in ("Credit lines, secured on dwellings","Loans secured on dwellings in total","Repayment loans secured on dwellings")}
            if d.get("license")!="CC BY 4.0" or d.get("metadataSha256")!="0a9dd803a7832a578b302c93f665ae4c33e7e105669378e0ccfd7e143a28b4ae" or d.get("sourceUrl")!="https://www.ssb.no/en/statbank/table/10729" or d.get("missingCells")!=0:raise ValueError("SSB source scope")
            pattern=r"20\d\dM(0[1-9]|1[0-2])";first,last="2013M12","2026M10"
        seen=set();series=set()
        for key,rows in d["groups"]:
            key=key if ecb else tuple(key)
            if key not in keys or key in series or not rows or len(rows)>(202 if ecb else 155):raise ValueError("mortgage series")
            series.add(key)
            for period,value,flag in rows:
                if not re.fullmatch(pattern,period) or not first<=period<=last or (key,period) in seen or type(value) not in (int,float) or not math.isfinite(value) or not -5<=value<=40 or not isinstance(flag,str):raise ValueError("mortgage observation")
                seen.add((key,period))
        if series!=keys or len(seen)!=n:raise ValueError("mortgage coverage")
        return n
    if filename in LONG_HOUSING:
        from collections import Counter
        schema,n,g,sources=LONG_HOUSING[filename]
        if d.get("compactSchema")!=schema or d.get("observationCount")!=n or len(d.get("groups",[]))!=g or set(d.get("sources",{}))!=set(sources):raise ValueError("history schema")
        for code,(name,license,count) in sources.items():
            meta=d["sources"][code]
            if (meta.get("name"),meta.get("license"))!=(name,license) or any(not re.fullmatch(r"[a-f0-9]{64}",meta.get(k,"")) for k in ("sha256","metadataSha256")):raise ValueError("history lineage")
        seen=set();counts=Counter()
        for key,values in d["groups"]:
            if len(key)!=8 or not all(isinstance(k,str) for k in key) or key[0] not in sources or not 0<len(values)<=47:raise ValueError("history group")
            for p,v in values:
                ident=(key[0],key[1],key[4],p,key[5])
                if ident in seen or not re.fullmatch(r"20\d\d(?:Q[1-4])?",p) or type(v) not in (int,float) or not math.isfinite(v) or v<0:raise ValueError("history observation")
                seen.add(ident);counts[key[0]]+=1
        if len(seen)!=n or dict(counts)!={k:v[2] for k,v in sources.items()}:raise ValueError("history coverage")
        return n
    if filename in HOUSING:
        sources=HOUSING[filename]
        if set(d.get("sources",{}))!=set(sources):raise ValueError("source scope")
        for code,(name,license) in sources.items():
            s=d["sources"][code]
            if (s.get("name"),s.get("license"))!=(name,license):raise ValueError("source rights")
            if code=="NL":
                hashes=s.get("sourceHashes",{})
                if set(hashes)!={"Regions","Periods","DataProperties","TableInfos","GM0363","GM0599","GM0518","GM0344","GM0772","GM0014","GM0855","GM0758","GM0202","GM0268","GM0392","GM0546","GM0935","GM0193","GM0307"} or any(not re.fullmatch(r"[a-f0-9]{64}",v) for v in hashes.values()):raise ValueError("CBS lineage")
            elif not re.fullmatch(r"[a-f0-9]{64}",s.get("sha256","")):raise ValueError("source lineage")
        rows=d.get("rows",[])
        if filename=="housing-uk-h93-compact.json":
            if d.get("compactSchema")!="housing-series-v1" or d.get("observationCount")!=16900 or d.get("rowSuffix")!=["","revision possible"] or len(d.get("groups",[]))!=140 or d["sources"]["UK"]["sha256"]!="bce65a8a366038b1568affc7f94819e491d31a5faeebf280941d6cbb5ddf2dc9":raise ValueError("compact history")
            rows=[]
            for key,values in d["groups"]:
                if len(key)!=6 or key[0]!="UK" or key[5] not in {"price-gbp","index-uk","sales"} or not 0<len(values)<=121:raise ValueError("compact series")
                for period,value in values:
                    if not re.fullmatch(r"20\d\d-(0[1-9]|1[0-2])",period) or not "2016-09"<=period<="2026-09":raise ValueError("compact period")
                    rows.append([*key[:5],period,key[5],value,*d["rowSuffix"]])
            if len(rows)!=16900:raise ValueError("compact count")
        if d.get("fields")!=["source","geoCode","geography","geoType","segment","period","metric","value","flag","periodStatus"] or not 0<len(rows)<=20000 or any(len(r)!=10 or r[0] not in sources or type(r[7]) not in (int,float) or not math.isfinite(r[7]) for r in rows):raise ValueError("housing rows")
        if len({(r[0],r[1],r[4],r[5],r[6]) for r in rows})!=len(rows):raise ValueError("duplicate observation")
        return len(rows)
    if filename not in OTHER or (d.get("source"),d.get("license"))!=OTHER[filename]:raise ValueError("unreviewed dataset")
    if not re.fullmatch(r"[a-f0-9]{64}",d.get("archiveSha256",d.get("sha256",""))):raise ValueError("source hash")
    if filename=="mineral-facility-summary-n78.json":
        n=d.get("uniqueFacilityIds")
        if type(n)!=int or not 0<n<=20000:raise ValueError("facility count")
        return n
    rows=d.get("rows",[])
    if not 0<len(rows)<=20000:raise ValueError("rows")
    if filename=="mineral-geography-n82.json" and (d.get("counts")!={"POINT":2121,"POLYGON":4} or len(rows)!=2125 or d.get("archiveSha256")!="441b009107c1e7f32529026d04c996c4fc1d0db5faeec7068f3aeb89ed5bebdc"):raise ValueError("geometry receipt")
    return len(rows)
def snapshots(root):
    for filename in [*HOUSING,*LONG_HOUSING,*MORTGAGE,*OTHER]:
        raw=(root/"data"/filename).read_bytes()
        if not 0<len(raw)<=8*1024*1024:raise ValueError("size")
        n=verify(filename,json.loads(raw))
        digest=hashlib.sha256(raw).hexdigest()
        yield filename,n,raw,digest
def archive(client,root,verified_put):
    results=[]
    for filename,n,raw,digest in snapshots(root):
        ident=filename.removesuffix(".json")
        key=f"official-statistics/v1/{ident}/objects/{digest}.json"
        status=verified_put(client,raw,key,{"dataset":ident,"publicpublication":"false"},"application/json")
        results.append({"dataset":ident,"records":n,"bytes":len(raw),"sha256":digest,"storageStatus":status,"readbackVerified":True,"publicPublication":False})
    return results

def main():
    import os,sys
    import boto3
    from botocore.config import Config
    from private_r2_archive import configuration
    from private_observation_archive import verified_put
    account=configuration(os.environ,smoke_only=True)
    client=boto3.client("s3",endpoint_url=f"https://{account}.r2.cloudflarestorage.com",region_name="auto",aws_access_key_id=os.environ["STOCKWATCH_R2_ACCESS_KEY_ID"],aws_secret_access_key=os.environ["STOCKWATCH_R2_SECRET_ACCESS_KEY"],config=Config(signature_version="s3v4",connect_timeout=15,read_timeout=60,retries={"max_attempts":3,"mode":"standard"}))
    for result in archive(client,Path(__file__).resolve().parents[1],verified_put):print("N85_STAT_ARCHIVE "+json.dumps(result),flush=True)
if __name__=="__main__":main()
