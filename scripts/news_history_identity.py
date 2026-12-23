"""Offline historical identity routing. Review leads are never admissions."""
from collections import defaultdict
import re

def norm(value):
    return re.sub(r"[^a-z0-9]", "", str(value or "").lower())

def resolver(companies):
    exact,aliases,names=defaultdict(set),defaultdict(set),defaultdict(set)
    for c in companies:
        for key in [c["id"],*c.get("listingIds",[])]: exact[key].add(c["id"])
        for key in c.get("selectionAliases",[]): aliases[key].add(c["id"])
        for name in [c["name"],*c.get("aliases",[])]:
            if norm(name): names[norm(name)].add(c["id"])
    def resolve(record):
        key=record.get("ticker"); a=exact.get(key,set()); b=aliases.get(key,set()); candidates=a|b
        if len(candidates)>1: status="identity_conflict"
        elif len(candidates)==1: status="exact" if a else "historical_alias"
        else:
            candidates=names.get(norm(record.get("name")),set());status="name_review" if candidates else "unresolved"
        return {"status":status,"originalTicker":key,"companyId":next(iter(candidates)) if status in ("exact","historical_alias") else None,"candidates":sorted(candidates)}
    return resolve


def review_candidates(sources, resolve):
    """Private review plan only; no automatic admission or publication."""
    groups={}
    for sha,source in sources.items():
        for obs in source["observations"]:
            row=obs["record"]; result=resolve(row)
            if result["companyId"] is not None: continue
            key=(result["originalTicker"] or "",norm(row.get("name")),result["status"])
            group=groups.setdefault(key,{"ticker":key[0],"name":row.get("name"),"status":key[2],"candidates":result["candidates"],"sources":set(),"observations":0})
            group["sources"].add(sha);group["observations"]+=1
    return [{**g,"sources":sorted(g["sources"]),"admissionAllowed":False} for _,g in sorted(groups.items())]


def persist_identities(db,sources,directory):
    resolve=resolver(directory["companies"]); generation=directory["generation"]; digest=directory["payloadHash"]
    rows=set()
    for source in sources.values():
        for obs in source["observations"]:
            record=obs["record"]; result=resolve(record)
            rows.add((record.get("ticker") or "",record.get("name") or "",generation,digest,result["companyId"],result["status"]))
    with db:
        db.executemany("INSERT OR IGNORE INTO news_history_identity VALUES (?,?,?,?,?,?)",sorted(rows,key=lambda r:r[:4]))
    return len(rows)

def canonical_history(db,company_id,generation,digest,limit=100):
    import json
    if not 1<=limit<=500: raise ValueError("Invalid limit")
    return [json.loads(row[0]) for row in db.execute("SELECT o.record FROM news_history_identity i JOIN news_history_observations o ON o.ticker=i.ticker AND coalesce(json_extract(o.record,'$.name'),'')=i.name WHERE i.company_id=? AND i.generation=? AND i.payload_hash=? ORDER BY o.month DESC,o.ordinal DESC,o.sha,o.record_sha LIMIT ?",(company_id,generation,digest,limit))]
