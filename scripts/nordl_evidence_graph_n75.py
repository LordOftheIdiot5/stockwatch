"""N75d: first review-only evidence graph, using existing reviewed grid registries.
No raw quotes, fuzzy identity matching, network calls or automatic public publication.
"""
from __future__ import annotations
import argparse,json,re
from datetime import date
from pathlib import Path
from urllib.parse import urlsplit
from nordl_briefing_n48 import grid_theme,complete_week,day
ROOT=Path(__file__).resolve().parents[1]
PILOTS=("astor-us-contract","siemens-us-capex","hitachi-ms","nkt-north-america","infineon-dg-matrix")
DIRECT={"astor-us-contract":"grid:XIST:ASTOR","siemens-us-capex":"grid:XETR:ENR"}
CANDIDATES={"nkt-north-america":"NKT.CO","infineon-dg-matrix":"IFX.DE"}
def https(url):
    p=urlsplit(url)
    if p.scheme!="https" or not p.hostname or p.username or p.password or p.fragment:raise ValueError("invalid source URL")
    return url
def index(rows):
    out={}
    for row in rows:
        k=row["id"]
        if not isinstance(k,str) or not k or k in out:raise ValueError("duplicate or invalid ID")
        out[k]=row
    return out
def graph(registry,expansion,baseline,as_of):
    if registry["schemaVersion"]!=1 or expansion["schemaVersion"]!=1:raise ValueError("unsupported schema")
    if day(registry["reviewed"])>as_of or day(expansion["reviewed"])>as_of:raise ValueError("future registry")
    regs=index(registry["records"]); ops=index(registry["operatingEntities"]); listings=index(expansion["records"]); old=index(baseline["records"])
    if set(listings)&set(old) or set(ops)&set(regs):raise ValueError("overlapping entity IDs")
    start,end=complete_week(as_of)
    events=index(grid_theme(as_of,start,end)["evidence"])
    nodes={};edges=[];stories=[]
    def node(k,kind,name,**extra):
        n={"id":k,"kind":kind,"name":name,**extra}
        if k in nodes and nodes[k]!=n:raise ValueError("inconsistent node")
        nodes[k]=n
        return k
    def edge(a,b,kind,source,source_date,reviewed,limitation):
        https(source)
        if a not in nodes or b not in nodes or day(source_date)>as_of or day(reviewed)>as_of:raise ValueError("edge contract")
        edges.append({"from":a,"to":b,"kind":kind,"source":source,"sourceDate":source_date,"reviewedOn":reviewed,"limitation":limitation})
    def listing(k):
        ref=regs[k];row=listings[k]
        if ref["name"]!=row["name"] or not k.startswith("grid:") or k!=f'grid:{row["mic"]}:{row["symbol"]}':raise ValueError("listing identity mismatch")
        if not re.fullmatch(r"[A-Z]{2}[A-Z0-9]{9}[0-9]",row["isin"] or ""):raise ValueError("missing ISIN reference")
        if row.get("isinReviewed") and day(row["isinReviewed"])>as_of:raise ValueError("future ISIN reference")
        url=https(row["listingSource"])
        if url not in [x["url"] for x in ref["links"]]:raise ValueError("registry listing source mismatch")
        return node(k,"listing_reference",row["name"],mic=row["mic"],symbol=row["symbol"],isin=row["isin"],identityStatus=row["identityStatus"],listingSource=url,isinSource=https(row["isinSource"]) if row.get("isinSource") else None)
    for k in PILOTS:
        if k not in events:continue
        r=events[k]; source=https(r["source"]);event=node("event:"+k,"documented_event",r["title"],eventDate=r.get("eventDate"),publishedOn=r["date"],source=source)
        story={"eventId":event,"title":r["title"],"fact":r["fact"],"interpretation":r["interpretation"],"nextResearch":r["next"],"source":source,"publishedOn":r["date"],"reviewedOn":r["reviewedOn"],"linkStatus":"unresolved","candidateReference":None}
        for eq in r["equipment"]:
            eqnode=node("equipment:"+eq,"equipment_category",eq.replace("_"," "))
            edge(event,eqnode,"documented_equipment_topic",source,r["date"],r["reviewedOn"],"Topic in reviewed source; not a quantity, order or exclusive exposure.")
        if k in DIRECT:
            ident=DIRECT[k];ref=regs[ident];row=listings[ident]
            if source!=row["exposureSource"] or source not in [x["url"] for x in ref["links"]] or len(r["entities"])!=1 or r["entities"][0]["name"]!=row["name"]:raise ValueError("event exposure evidence mismatch")
            target=listing(ident)
            edge(event,target,"issuer_disclosed_event",source,r["date"],registry["reviewed"],"Documented issuer event and reviewed listing reference; not realized revenue, profit or a price prediction.")
            story["linkStatus"]="source_linked_listing_reference"
        elif k=="hitachi-ms":
            op=ops["grid:hitachi-energy"];parent="grid:XTKS:6501"
            if op["parentId"]!=parent or op["relationship"]!="operating_subsidiary" or op["source"]!=listings[parent]["exposureSource"] or op["source"] not in [x["url"] for x in regs[parent]["links"]] or [x["name"] for x in r["entities"]]!=[op["name"],regs[parent]["name"]]:raise ValueError("operating entity relationship mismatch")
            operating=node(op["id"],"operating_entity",op["name"])
            edge(event,operating,"operating_entity_announced_investment",source,r["date"],r["reviewedOn"],"Announced investment, not operating capacity or a parent-level order.")
            edge(operating,listing(parent),"documented_operating_subsidiary",op["source"],registry["reviewed"],registry["reviewed"],"Date is registry review, not acquisition date. Parent exposure only; no separate parent contract.")
            story["linkStatus"]="source_linked_operating_entity_and_parent_reference"
        elif k in CANDIDATES:
            ident=CANDIDATES[k]
            if ident not in old or ident not in regs:raise ValueError("missing reviewed candidate")
            story["candidateReference"]={"id":ident,"identityStatus":old[ident]["identityStatus"],"reason":"Existing registry candidate; exact current listing evidence not sufficient for graph edge."}
        stories.append(story)
    keys={(e["from"],e["to"],e["kind"]) for e in edges}
    if len(keys)!=len(edges):raise ValueError("duplicate graph edge")
    return {"schemaVersion":1,"asOf":str(as_of),"publication":"review_candidate_only","notice":"Existing reviewed source snapshots; no new source acquisition or certified market quotes. Listing references are not verified corporate identity equivalences. No inferred causation or earnings.","nodes":sorted(nodes.values(),key=lambda x:x["id"]),"edges":sorted(edges,key=lambda x:(x["from"],x["to"],x["kind"])),"stories":stories,"summary":{"stories":len(stories),"linkedStories":sum(s["linkStatus"]!="unresolved" for s in stories),"unresolvedStories":sum(s["linkStatus"]=="unresolved" for s in stories),"nodes":len(nodes),"edges":len(edges)}}
# Explicitly reviewed public facts already in the public briefing; do not
# automatically promote every linked story or copy internal listing metadata.
PUBLIC_PATHS={
    "event:astor-us-contract":(("grid:XIST:ASTOR","issuer_disclosed_event","https://www.kap.org.tr/tr/Bildirim/1575359"),),
    "event:siemens-us-capex":(("grid:XETR:ENR","issuer_disclosed_event","https://www.siemens-energy.com/global/en/home/press-releases/siemens-energy-is-investing--1-billion-and-creating-highly-skill.html"),),
    "event:hitachi-ms":(("grid:hitachi-energy","operating_entity_announced_investment","https://www.hitachienergy.com/news-and-events/press-releases/2026/09/hitachi-deepens-commitment-to-u-s-manufacturing-with-528-million-mississippi-transformer-factory"),("grid:XTKS:6501","documented_operating_subsidiary","https://www.hitachienergy.com/company/company-profile")),
}
PUBLIC_NAMES={"grid:XIST:ASTOR":"Astor Enerji","grid:XETR:ENR":"Siemens Energy","grid:hitachi-energy":"Hitachi Energy","grid:XTKS:6501":"Hitachi Ltd."}
PUBLIC_LABELS={"issuer_disclosed_event":"Issuer disclosed event · listing reference","operating_entity_announced_investment":"Operating company announced investment","documented_operating_subsidiary":"Documented operating subsidiary → listed parent reference"}
def public_projection(g,as_of):
    """Allowlisted evidence paths, not the underlying review graph or raw prices."""
    if g["publication"]!="review_candidate_only" or day(g["asOf"])!=as_of:raise ValueError("graph date/scope")
    nodes=index(g["nodes"])
    stories={s["eventId"]:s for s in g["stories"]}
    if len(stories)!=len(g["stories"]):raise ValueError("duplicate story")
    rows=[]
    for event,approved in PUBLIC_PATHS.items():
        s=stories.get(event)
        if not s:continue
        if s["linkStatus"]=="unresolved":continue
        if day(s["publishedOn"])>as_of or day(s["reviewedOn"])>as_of:raise ValueError("future public story")
        origin=event;steps=[]
        for target,kind,source in approved:
            hits=[x for x in g["edges"] if (x["from"],x["to"],x["kind"],x["source"])==(origin,target,kind,source)]
            if len(hits)!=1 or nodes[target]["name"]!=PUBLIC_NAMES[target]:raise ValueError("public path evidence changed")
            edge=hits[0]
            if day(edge["sourceDate"])>as_of or day(edge["reviewedOn"])>as_of:raise ValueError("future edge")
            steps.append({"name":PUBLIC_NAMES[target],"relationship":PUBLIC_LABELS[kind],"source":https(source),"referenceDate":edge["sourceDate"],"reviewedOn":edge["reviewedOn"]})
            origin=target
        if s["source"]!=approved[0][2] or nodes[event]["source"]!=s["source"] or nodes[event]["name"]!=s["title"]:raise ValueError("public event changed")
        rows.append({"title":s["title"],"publishedOn":s["publishedOn"],"source":s["source"],"steps":steps})
    return {"schemaVersion":1,"publication":"public_evidence_paths_noindex","asOf":str(as_of),"stories":rows,"notice":"Editorial evidence paths from the existing public grid briefing; listing references are not proof of realized revenue, earnings or price impact. Announced investments are not operating capacity. Reference dates for corporate relationships are review dates."}
def main():
    p=argparse.ArgumentParser();p.add_argument("--as-of",required=True,type=day);p.add_argument("--data-dir",type=Path,default=ROOT/"data");p.add_argument("--out",required=True,type=Path);a=p.parse_args()
    docs=[json.loads((a.data_dir/name).read_text(encoding="utf-8")) for name in ("grid-evidence-registry-v1.json","grid-listing-expansion-v1.json","listing-coverage-v1.json")]
    d=graph(*docs,a.as_of);a.out.parent.mkdir(parents=True,exist_ok=True);a.out.write_text(json.dumps(d,ensure_ascii=False,indent=2,allow_nan=False)+"\n",encoding="utf-8")
    print("N75_GRAPH "+json.dumps(d["summary"]),flush=True)
if __name__=="__main__":main()
