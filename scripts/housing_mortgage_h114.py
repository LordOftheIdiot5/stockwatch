"""Statistics Norway 10729: acquire monthly interest rate source cells, exact labels preserved."""
import json,re,math,hashlib
from pathlib import Path
from urllib.request import Request,urlopen
from collections import defaultdict
URL="https://data.ssb.no/api/v0/en/table/10729"
def get(body=None):
    req=Request(URL,data=None if body is None else json.dumps(body).encode(),headers={"Content-Type":"application/json","User-Agent":"Nordl public statistics research"})
    with urlopen(req,timeout=60) as r:
        if r.status!=200 or r.geturl()!=URL:raise ValueError("response")
        raw=r.read(8*1024*1024+1)
    if not 0<len(raw)<=8*1024*1024:raise ValueError("size")
    return raw
def main():
    m=get();meta=json.loads(m);q=[];labels={};roles={}
    for v in meta["variables"]:
        c=v["code"];keys=v["values"];names=v["valueTexts"]
        if len(keys)!=len(names) or len(set(keys))!=len(keys):raise ValueError("metadata")
        labels[c]=dict(zip(keys,names))
        if v.get("time") or c.lower()=="tid":
            role="time";chosen=[k for k in keys if re.fullmatch(r"20\d\dM(0[1-9]|1[0-2])",k) and "2013M12"<=k<="2026M12"]
        elif c.lower()=="contentscode":role="metric";chosen=keys
        elif any("household" in n.lower() for n in names):
            role="sector";chosen=[k for k,n in labels[c].items() if "household" in n.lower() and "non-financial" not in n.lower()]
        elif any("dwelling" in n.lower() for n in names):
            role="loan";chosen=[k for k,n in labels[c].items() if "dwelling" in n.lower()]
        else:raise ValueError("unrecognized dimension "+c+" "+str(names[:8]))
        if role in roles or not chosen:raise ValueError("selection")
        roles[role]=c;q.append({"code":c,"selection":{"filter":"item","values":chosen}})
    if set(roles)!={"time","metric","sector","loan"} or math.prod(len(x["selection"]["values"]) for x in q)>10000:raise ValueError("scope")
    raw=get({"query":q,"response":{"format":"json-stat2"}});d=json.loads(raw);dims=d["id"];sizes=d["size"]
    if set(dims)!=set(roles.values()) or math.prod(sizes)>10000:raise ValueError("response dimensions")
    cats={}
    for c,n in zip(dims,sizes):
        ix=d["dimension"][c]["category"]["index"];ks=ix if isinstance(ix,list) else [k for k,v in sorted(ix.items(),key=lambda x:x[1])]
        if len(ks)!=n or any(k not in labels[c] for k in ks):raise ValueError("category")
        cats[c]=ks
    groups=defaultdict(list);seen=set()
    vals=d["value"];items=vals.items() if isinstance(vals,dict) else enumerate(vals);status=d.get("status",{})
    for pos,value in items:
        i=int(pos)
        if not 0<=i<math.prod(sizes):raise ValueError("position")
        if value is None:continue
        if type(value) not in (int,float) or not math.isfinite(value) or not -5<=value<=40:raise ValueError("rate")
        coords={}
        for c,n in reversed(list(zip(dims,sizes))):coords[c]=cats[c][i%n];i//=n
        key=tuple(labels[roles[r]][coords[roles[r]]] for r in ("sector","loan","metric"));p=coords[roles["time"]]
        if (key,p) in seen:raise ValueError("duplicate")
        seen.add((key,p));flag=status.get(str(pos),"") if isinstance(status,dict) else status[int(pos)] if isinstance(status,list) and int(pos)<len(status) else ""
        groups[key].append([p,value,flag])
    if not seen:raise ValueError("empty")
    out={"schemaVersion":1,"source":"Statistics Norway StatBank 10729","sourceUrl":"https://www.ssb.no/en/statbank/table/10729","license":"CC BY 4.0","metadataSha256":hashlib.sha256(m).hexdigest(),"sourceSha256":hashlib.sha256(raw).hexdigest(),"observationCount":len(seen),"groups":[[list(k),sorted(v)] for k,v in sorted(groups.items())],"missingCells":math.prod(sizes)-len(seen),"scope":"Sample of banks and mortgage companies, interest rates on new loans, percent; original source sector and loan categories retained"}
    path=Path("h114-norway-review");path.mkdir(exist_ok=True);s=json.dumps(out,ensure_ascii=True,separators=(",",":"),allow_nan=False);(path/"mortgage.json").write_text(s+"\n");(path/"source.json").write_bytes(raw);(path/"metadata.json").write_bytes(m)
    print("H114_ACQUIRED "+json.dumps({"rows":len(seen),"sha256":out["sourceSha256"],"metadataSha256":out["metadataSha256"],"coverage":[{"series":k,"count":len(v),"first":min(v),"last":max(v)} for k,v in groups.items()]}),flush=True)
    for i in range(0,len(s),6000):print("H114_CHUNK "+json.dumps({"offset":i,"content":s[i:i+6000]}),flush=True)
if __name__=="__main__":main()
