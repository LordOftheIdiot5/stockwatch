"""H122 public statistical projection of exact reviewed H121 snapshots."""
import argparse,hashlib,json
from pathlib import Path
from housing_income_archive_h121 import load, RECEIPTS
APPROVED=set("AT BE BG CH CY CZ DE DK EE EL ES FI FR HR HU IE IS IT LI LT LU LV MT NL NO PL PT RO SE SI SK".split())
def project(root):
    for name,kind,count,raw in load(root):
        if kind!="normalized":continue
        d=json.loads(raw)
        d["series"]=[s for s in d["series"] if s["geo"] in APPROVED]
        d["observationCount"]=sum(len(s["observations"]) for s in d["series"])
        d["publication"]="public_statistical_projection"
        d["normalizedSha256"]=RECEIPTS[name][1]
        d["attribution"]="Source: Eurostat, "+d["dataset"]+", accessed 2026-12-05."
        d["modifications"]="Nordl selected EU/EFTA national series, normalized the original response and retained source flags. Eurostat is not responsible for this adaptation."
        d["sourceDataBrowser"]="https://ec.europa.eu/eurostat/databrowser/view/"+d["dataset"]+"/default/table?lang=en"
        d["excludedFromProjection"]=["UK"]
        d["missingCountries"]=sorted(APPROVED-{s["geo"] for s in d["series"]})
        d.pop("missingCells",None) # Original response included UK; do not misstate projection gaps.
        yield name,d,(json.dumps(d,ensure_ascii=True,separators=(",",":"),allow_nan=False)+"\n").encode()
def main():
    p=argparse.ArgumentParser();p.add_argument("root",type=Path);p.add_argument("--check",action="store_true");a=p.parse_args()
    for name,d,raw in project(a.root):
        path=Path("data/housing-"+name+"-h122.json")
        if a.check:
            if path.read_bytes()!=raw:raise ValueError("projection mismatch")
        else:
            text=raw.decode()
            for offset in range(0,len(text),4000):
                print("H122_CHUNK "+json.dumps({"name":name,"offset":offset,"content":text[offset:offset+4000]},ensure_ascii=True),flush=True)
        print("H122_PROJECTION "+json.dumps({"name":name,"rows":d["observationCount"],"countries":len(d["series"]),"sha256":hashlib.sha256(raw).hexdigest()}),flush=True)
if __name__=="__main__":main()
