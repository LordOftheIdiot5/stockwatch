"""H119: reproducible public projection from exact H118-reviewed artifacts."""
import argparse,json,hashlib
from pathlib import Path
from housing_supply_archive_h118 import load, RECEIPTS
EU_EFTA=set("AT BE BG CH CY CZ DE DK EE EL ES FI FR HR HU IE IS IT LI LT LU LV MT NL NO PL PT RO SE SI SK".split())
def project(root):
    objects=load(root)
    for name,kind,count,raw in objects:
        if kind!="normalized":continue
        d=json.loads(raw)
        if any(s["geo"] not in EU_EFTA for s in d["series"]):raise ValueError("unapproved geographic rights")
        d["publication"]="public_statistical_projection"
        d["attribution"]="Source: Eurostat, "+d["dataset"]+", accessed 2026-12-05."
        d["modifications"]="Nordl selected national series, normalized the original response and retained source flags. Eurostat is not responsible for this adaptation."
        d["normalizedSha256"]=RECEIPTS[name][1]
        d["sourceDataBrowser"]="https://ec.europa.eu/eurostat/databrowser/view/"+d["dataset"]+"/default/table?lang=en"
        yield name,(json.dumps(d,ensure_ascii=True,separators=(",",":"),allow_nan=False)+"\n").encode("utf-8")
def main():
    p=argparse.ArgumentParser();p.add_argument("root",type=Path);p.add_argument("--check",action="store_true");a=p.parse_args()
    for name,raw in project(a.root):
        path=Path("data/housing-"+name+"-h119.json")
        if a.check:
            if path.read_bytes()!=raw:raise ValueError("committed projection differs")
        else:
            text=raw.decode()
            for offset in range(0,len(text),4000):
                print("H119_CHUNK "+json.dumps({"name":name,"offset":offset,"content":text[offset:offset+4000]},ensure_ascii=True),flush=True)
        print("H119_PROJECTION "+json.dumps({"name":name,"bytes":len(raw),"sha256":hashlib.sha256(raw).hexdigest()}),flush=True)
if __name__=="__main__":main()
