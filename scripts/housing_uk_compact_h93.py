"""Lossless compact UK history for public integration after review."""
import json,hashlib
from pathlib import Path
from collections import defaultdict
from housing_uk_history_h93 import main as acquire
EXPECTED="bce65a8a366038b1568affc7f94819e491d31a5faeebf280941d6cbb5ddf2dc9"
def compact(d):
    groups=defaultdict(list)
    for row in d["rows"]:
        if len(row)!=10 or row[0]!="UK" or row[8:]!=["","revision possible"]:raise ValueError("unexpected row metadata")
        groups[tuple(row[:5]+[row[6]])].append(row[5:6]+row[7:8])
    result={k:v for k,v in d.items() if k!="rows"}
    result["compactSchema"]="housing-series-v1"
    result["rowSuffix"]=["","revision possible"]
    result["groups"]=[[list(key),sorted(values)] for key,values in sorted(groups.items())]
    restored=[[ *key[:5],p,key[5],v,*result["rowSuffix"]] for key,values in result["groups"] for p,v in values]
    if sorted(restored)!=sorted(d["rows"]) or len(set(tuple(row[:7]) for row in restored))!=len(restored):raise ValueError("round trip")
    result["observationCount"]=len(restored)
    return result
def main():
    acquire()
    d=json.loads(Path("housing-uk-h93-review.json").read_text())
    if d["sources"]["UK"]["sha256"]!=EXPECTED or len(d["rows"])!=16900:raise ValueError("reviewed vintage changed")
    result=compact(d)
    s=json.dumps(result,ensure_ascii=True,separators=(",",":"),allow_nan=False)
    if len(s)>750000:raise ValueError("compact snapshot bound")
    Path("housing-uk-h93-compact.json").write_text(s+"\n",encoding="utf-8")
    print("H93_UK_COMPACT "+json.dumps({"rows":result["observationCount"],"groups":len(result["groups"]),"bytes":len(s),"sha256":hashlib.sha256(s.encode()).hexdigest(),"published":False}),flush=True)
    for i in range(0,len(s),6000):print("H93_UK_COMPACT_CHUNK "+json.dumps({"offset":i,"content":s[i:i+6000]}),flush=True)
if __name__=="__main__":main()
