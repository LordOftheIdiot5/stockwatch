"""CF01t: offline, pinned cross-project discovery registry. No external fetch or export."""
import argparse,json,re
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1]
REGISTRY=ROOT/"docs/nordl-catalogue-v1.json"
PROJECTS={"stockwatch":"stockwatch","energy":"energy","crypto":"nordl-crypto","sentinel":"nordl-sentinel","leivro":"models"}
KINDS={"catalogue","archive_index","health_contract","storage_contract","research_contract"}
SCOPES={"source_specific","private_metadata","private_review_only","metadata_only"}
METRICS={"entries","partitions","partitionRows"}
def check(doc):
    if not isinstance(doc,dict) or set(doc)!={"schemaVersion","scope","publicPublication","notice","projects","sharedSeries"} or doc["schemaVersion"]!=1 or doc["scope"]!="internal_discovery_only" or doc["publicPublication"] is not False:raise ValueError("registry scope")
    projects=doc["projects"]
    if not isinstance(projects,list) or len(projects)!=5:raise ValueError("project count")
    ids=set();keys=set()
    for project in projects:
        if set(project)!={"id","repository","revision","contracts"}:raise ValueError("project schema")
        ident=project["id"]
        if ident not in PROJECTS or ident in ids or project["repository"]!="LordOfTheIdiot5/"+PROJECTS[ident] or not re.fullmatch(r"[a-f0-9]{40}",project["revision"]):raise ValueError("project identity")
        ids.add(ident)
        contracts=project["contracts"]
        if not isinstance(contracts,list) or not 1<=len(contracts)<=30:raise ValueError("contract bound")
        for entry in contracts:
            if set(entry)-{"id","path","kind","scope","topics","notes","metrics"} or not {"id","path","kind","scope","topics","notes"}<=set(entry):raise ValueError("contract fields")
            key=(ident,entry["id"])
            if key in keys or not re.fullmatch(r"[a-z0-9-]{1,80}",entry["id"]):raise ValueError("duplicate or invalid contract")
            keys.add(key)
            path=entry["path"]
            if not isinstance(path,str) or len(path)>240 or not re.fullmatch(r"[a-zA-Z0-9_./-]+",path) or path.startswith("/") or any(x in {"",".",".."} for x in path.split("/")):raise ValueError("path")
            if entry["kind"] not in KINDS or entry["scope"] not in SCOPES or not isinstance(entry["notes"],str) or not 0<len(entry["notes"])<=500:raise ValueError("contract policy")
            topics=entry["topics"]
            if not isinstance(topics,list) or not 1<=len(topics)<=12 or len(set(topics))!=len(topics) or any(not re.fullmatch(r"[a-z0-9-]{1,60}",x) for x in topics):raise ValueError("topics")
            metrics=entry.get("metrics",{})
            if not isinstance(metrics,dict) or set(metrics)-METRICS or any(type(v) is not int or not 0<=v<=100000000 for v in metrics.values()):raise ValueError("metrics")
    if ids!=set(PROJECTS):raise ValueError("project coverage")
    shared=doc["sharedSeries"]
    if not isinstance(shared,list) or len(shared)>20:raise ValueError("shared series bound")
    seen=set()
    for row in shared:
        if set(row)!={"id","projects","rule"} or row["id"] in seen or len(row["projects"])<2 or len(set(row["projects"]))!=len(row["projects"]) or not set(row["projects"])<=ids or not isinstance(row["rule"],str) or not row["rule"]:raise ValueError("shared series")
        seen.add(row["id"])
    return doc
def discover(doc,topic=None,project=None):
    rows=[]
    for p in check(doc)["projects"]:
        if project and p["id"]!=project:continue
        for e in p["contracts"]:
            if topic and topic not in e["topics"]:continue
            rows.append({"project":p["id"],**e,"evidence":"https://github.com/"+p["repository"]+"/blob/"+p["revision"]+"/"+e["path"],"evidenceType":"pinned_repository_contract","liveAvailability":"not_established_by_registry","publicPublication":False})
    return rows
def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--project",choices=sorted(PROJECTS))
    parser.add_argument("--topic")
    args=parser.parse_args()
    raw=REGISTRY.read_bytes()
    if len(raw)>65536:raise ValueError("registry size")
    print(json.dumps({"scope":"internal_discovery_only","publicPublication":False,"contracts":discover(json.loads(raw),args.topic,args.project)},indent=2))
if __name__=="__main__":main()
