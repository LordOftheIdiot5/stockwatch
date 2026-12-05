"""Review-only exact listing identifiers and candidate aliases for Radar.
No fuzzy names, automatic merges, inferred issuer exposure or price activation.
"""
import json,re
from collections import defaultdict
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1]
def valid_isin(s):
    if not isinstance(s,str) or not re.fullmatch(r"[A-Z]{2}[A-Z0-9]{9}[0-9]",s):return False
    digits="".join(str(ord(c)-55) if c.isalpha() else c for c in s)
    return sum(int(c)*(1 if i%2==0 else 2)//10+int(c)*(1 if i%2==0 else 2)%10 for i,c in enumerate(reversed(digits)))%10==0
def qualified_key(r):
    mic=r.get("mic")
    if not isinstance(mic,str) or not re.fullmatch(r"[A-Z0-9]{4}",mic):return None
    symbol=r.get("symbol")
    if not symbol:
        parts=r["id"].split(":")
        if len(parts)>=2 and parts[-2]==mic:symbol=parts[-1]
    if not isinstance(symbol,str) or not re.fullmatch(r"[A-Z0-9][A-Z0-9.\-]{0,19}",symbol):return None
    return mic+":"+symbol
def review(sources,profiles):
    rows={}
    for source,records in sources:
        if len(records)>2000:raise ValueError("inventory bound")
        for r in records:
            ident=r.get("id")
            if not isinstance(ident,str) or not ident or not isinstance(r.get("name"),str):raise ValueError("identity")
            rows.setdefault(ident,[]).append((source,r))
    isin=defaultdict(set);symbols=defaultdict(set);invalid=[];conflicts=[]
    for ident,entries in rows.items():
        seen_keys=set()
        for source,r in entries:
            mic=r.get("mic");i=r.get("isin");k=qualified_key(r)
            if i and not valid_isin(i):invalid.append({"id":ident,"source":source})
            if valid_isin(i) and isinstance(mic,str) and re.fullmatch(r"[A-Z0-9]{4}",mic):
                isin[(mic,i)].add(ident);seen_keys.add((mic,i))
            if k:symbols[k].add(ident)
        if len(seen_keys)>1:conflicts.append(ident)
    def groups(index):
        return [{"key":":".join(k) if isinstance(k,tuple) else k,"ids":sorted(v)} for k,v in sorted(index.items()) if len(v)>1]
    aliases=[]
    for ident in sorted(profiles):
        if ident in rows:continue
        targets=sorted(symbols.get(ident,set()))
        aliases.append({"evidenceId":ident,"candidateListingIds":targets,"status":"review_required" if len(targets)==1 else "unresolved"})
    return {"schemaVersion":1,"inventoryReferences":len(rows),"sourceCounts":{name:len(rs) for name,rs in sources},"exactIdOverlaps":[{"id":k,"sources":[x[0] for x in v]} for k,v in sorted(rows.items()) if len(v)>1],"exactMicIsinCandidateGroups":groups(isin),"micSymbolCandidateGroups":groups(symbols),"invalidIsinSyntaxOrChecksum":invalid,"conflictingIdentity":sorted(conflicts),"unmatchedEvidenceAliases":aliases,"automaticallyMerged":0,"publicPublication":False}
def main():
    def read(name):return json.loads((ROOT/"data"/name).read_text(encoding="utf-8"))
    d=review([(label,read(name)["records"]) for label,name in [("baseline","listing-coverage-v1.json"),("grid","grid-listing-expansion-v1.json"),("us","us-equity-seed.json")]],read("company-driver-profiles-v1.json")["profiles"])
    Path("n100-identity-review.json").write_text(json.dumps(d,indent=2,ensure_ascii=True)+"\n")
    print("N100_IDENTITY_REVIEW "+json.dumps(d,ensure_ascii=True),flush=True)
if __name__=="__main__":main()
