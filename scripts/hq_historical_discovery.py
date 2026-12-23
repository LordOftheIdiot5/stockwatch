"""Offline HQ historical discovery adapter. No network, admission or publication."""
import hashlib,json
from pathlib import Path
from news_archive_index import build
from news_history_identity import resolver,review_candidates

def plan(root):
    root=Path(root)
    directory=json.loads((root/"data/company-directory-v1.json").read_text(encoding="utf-8"))
    groups=review_candidates(build(root),resolver(directory["companies"]))
    items=[]
    for group in groups:
        key=json.dumps([group["ticker"],group["name"],group["status"]],ensure_ascii=False,separators=(",",":"))
        items.append({"id":"historical:"+hashlib.sha256(key.encode()).hexdigest(),"channel":"Historical news","route":"identity_reconciliation" if group["status"]=="name_review" else "quarantine" if group["status"]=="identity_conflict" else "company_discovery",**group,"identityStatus":group["status"],"status":"needs_human","independentProofRequired":True})
    return {"schema":1,"directoryGeneration":directory["generation"],"directoryPayloadHash":directory["payloadHash"],"publicPublication":False,"items":items}

if __name__=="__main__":
    from collections import Counter
    p=plan(Path.cwd());print(json.dumps({"items":len(p["items"]),"routes":dict(Counter(x["route"] for x in p["items"])),"observations":sum(x["observations"] for x in p["items"])}))
