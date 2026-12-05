"""H125: compact attributable count series from exact H124-verified acquisitions."""
import argparse,hashlib,json
from collections import defaultdict
from pathlib import Path
from housing_completions_archive_h124 import load,RECEIPTS
POLICY={
"FI":{"source":"Statistics Finland","license":"CC BY 4.0","terms":"https://stat.fi/en/services/statistical-data-services/open-data-and-interfaces","frequency":"monthly","scope":"New permanent-residence dwelling counts, completion stage; 2026 region classification. Registry additions and revisions possible. Regions are not cities.","geo":"alue_23_20260101","time":"timeperiod_m","building":"rakennus_6_20180101","count":3840},
"NO":{"source":"Statistics Norway","license":"CC BY 4.0","terms":"https://www.ssb.no/en/api","frequency":"annual","scope":"Registered completed dwellings, including extensions, national only. Building types remain separate. Municipal data withheld pending boundary continuity review.","geo":"Region","time":"Tid","building":"Byggeareal","count":336},
"SE":{"source":"Statistics Sweden","license":"CC0","terms":"https://www.scb.se/en/services/open-data-api/","frequency":"annual","scope":"Completed dwellings in newly constructed buildings. Multi-dwelling includes special housing. Late reports may be attributed to another year; 2024 Gothenburg multi-dwelling correction -389 units. Source-defined geographic series, no harmonized boundaries.","geo":"Region","time":"Tid","building":"Hustyp","count":128}}
def project(root):
    for country,kind,_,raw in load(root):
        if kind!="normalized":continue
        d=json.loads(raw);p=POLICY[country];groups=defaultdict(list);labels={}
        for row in d["rows"]:
            dims=row["dimensions"];g=dims[p["geo"]];b=dims[p["building"]];t=dims[p["time"]]["code"]
            if country=="NO" and g["code"]!="0":continue
            key=(g["code"],b["code"])
            label=(g["label"].strip(),b["label"].strip())
            if key in labels and labels[key]!=label:raise ValueError("label mismatch")
            labels[key]=label
            groups[key].append([t,row["count"],row["flag"]])
        series=[]
        for (g,b),rows in sorted(groups.items()):
            rows.sort(key=lambda r:r[0])
            if len(set(r[0] for r in rows))!=len(rows):raise ValueError("duplicate period")
            geo,building=labels[(g,b)]
            series.append({"geo":g,"geoName":geo,"building":b,"buildingName":building,"observations":rows})
        count=sum(len(x["observations"]) for x in series)
        if count!=p["count"]:raise ValueError("projection count")
        out={"schemaVersion":1,"country":country,"source":p["source"],"sourceTitle":d["sourceTitle"],"sourceUrl":d["sourceUrl"],"license":p["license"],"terms":p["terms"],"frequency":p["frequency"],"scope":p["scope"],"retrievedAt":d["retrievedAt"],"sourceSha256":RECEIPTS[country][2],"metadataSha256":RECEIPTS[country][1],"normalizedSha256":RECEIPTS[country][3],"publication":"public_statistical_projection","unit":"dwellings","observationCount":count,"sourceObservationCount":d["observationCount"],"excludedObservationCount":d["observationCount"]-count,"modifications":"Nordl selected and normalized source-defined geography and building categories. No aggregate counts inferred.","series":series}
        encoded=(json.dumps(out,ensure_ascii=True,separators=(",",":"),allow_nan=False)+"\n").encode()
        yield country,out,encoded
def main():
    a=argparse.ArgumentParser();a.add_argument("root",type=Path);a.add_argument("--check",action="store_true");args=a.parse_args()
    for country,d,raw in project(args.root):
        path=Path("data/housing-completions-"+country.lower()+"-h125.json")
        if args.check:
            if path.read_bytes()!=raw:raise ValueError("committed projection mismatch")
        else:
            text=raw.decode()
            for offset in range(0,len(text),4000):
                print("H125_CHUNK "+json.dumps({"country":country,"offset":offset,"content":text[offset:offset+4000]},ensure_ascii=True),flush=True)
        print("H125_PROJECTION "+json.dumps({"country":country,"rows":d["observationCount"],"series":len(d["series"]),"excluded":d["excludedObservationCount"],"sha256":hashlib.sha256(raw).hexdigest()}),flush=True)
if __name__=="__main__":main()
