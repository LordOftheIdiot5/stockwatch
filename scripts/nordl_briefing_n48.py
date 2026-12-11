"""Build the Nordl daily and completed-week briefing from existing datasets.
Public-review candidate contains aggregate catalogue metrics and attributed open
NVE/USDA observations only. No raw quotes, private profiles or new rankings.
"""
from __future__ import annotations
import argparse,json,math,re
from datetime import date,datetime,timedelta,timezone
from html import escape
from pathlib import Path
from urllib.request import Request,urlopen
from html.parser import HTMLParser
from live_coverage_readback_n51 import COVERAGE_HEADLINE
from intelligence_n46 import history,day,weekly_freight
from intelligence_energy_n46 import reservoirs
from nordl_briefing_coverage import collect as collect_intelligence_coverage, render as render_intelligence_coverage

ROOT=Path(__file__).resolve().parents[1]
STOCKS="https://github.com/LordOftheIdiot5/stockwatch/blob/main/data/listing-coverage-v1.json"
ENERGY="https://api.nve.no/doc/magasinstatistikk/"
LEIVRO="https://leivro.com/datasets/"
FREIGHT="https://agtransport.usda.gov/Transportation-Costs/Grain-Transportation-Cost-Indicators/8uye-ieij"

# Editorial evidence snapshot; not a live feed or an identity join.
GRID_SEED=json.loads("[{\"id\":\"us-doe-distribution\",\"date\":\"2026-12-01\",\"kind\":\"official_assessment\",\"title\":\"US distribution transformer supply remains constrained\",\"fact\":\"DOE reports approximately half of US distribution transformer demand is met by imports; import volume has increased 330% since 2020.\",\"source\":\"https://www.energy.gov/oe/articles/insights-secure-distribution-transformer-supply-chains\",\"equipment\":[\"distribution_transformers\"],\"entities\":[],\"interpretation\":\"Import exposure and US capacity additions merit research; no individual supplier order is inferred.\",\"next\":\"Measure monthly imports by origin and transformer type; compare with domestic capacity.\"},{\"id\":\"eu-entsoe-grid\",\"date\":\"2026-11-03\",\"kind\":\"official_assessment\",\"title\":\"European transmission investment requirements through 2035\",\"fact\":\"ENTSO-E identifies upcoming demand across power transformers, switchgear, cables and HVDC converters.\",\"source\":\"https://www.entsoe.eu/news/2026/11/03/entso-e-report-sets-out-europe-s-transmission-investment-needs-to-2035/\",\"equipment\":[\"power_transformers\",\"hvdc_converters\",\"switchgear\",\"cables\"],\"entities\":[],\"interpretation\":\"Concurrent US and European procurement could compete for factory capacity; US converter-specific shortage is not established by this European report.\",\"next\":\"Track actual converter awards, factory slots and project delays separately from transformer observations.\"},{\"id\":\"astor-us-contract\",\"date\":\"2026-03-25\",\"kind\":\"issuer_contract\",\"title\":\"Astor Enerji discloses US transformer orders\",\"fact\":\"Four US customer agreements signed March 24 and disclosed March 25 total USD 768,864,700 for 60–300 MVA transformers. The issuer reports this equals 96.4% of its 2025 revenue, with deliveries scheduled through Q3 2028.\",\"source\":\"https://www.kap.org.tr/tr/Bildirim/1575359\",\"equipment\":[\"power_transformers\"],\"entities\":[{\"name\":\"Astor Enerji\",\"listingHint\":\"BIST:ASTOR\",\"relation\":\"disclosed US orders\"}],\"interpretation\":\"Direct contractual exposure; contract value is neither realized revenue nor profit.\",\"next\":\"Verify delivery schedule, revenue recognition, customer concentration, working capital and margins.\",\"eventDate\":\"2026-03-24\"},{\"id\":\"siemens-us-capex\",\"date\":\"2026-02-03\",\"kind\":\"issuer_investment\",\"title\":\"Siemens Energy announces US manufacturing expansion\",\"fact\":\"USD 1 billion announced program includes transformers, other grid equipment and gas turbines.\",\"source\":\"https://www.siemens-energy.com/global/en/home/press-releases/siemens-energy-is-investing--1-billion-and-creating-highly-skill.html\",\"equipment\":[\"power_transformers\",\"grid_components\",\"gas_turbines\"],\"entities\":[{\"name\":\"Siemens Energy\",\"listingHint\":\"XETRA:ENR\",\"relation\":\"US manufacturing investment\"}],\"interpretation\":\"Evidence of capacity response, not an order or transformer-only investment amount.\",\"next\":\"Track capacity commissioning, utilization, segment order intake and investment execution.\"},{\"id\":\"hitachi-ms\",\"date\":\"2026-09-15\",\"kind\":\"issuer_investment\",\"title\":\"Hitachi Energy announces Mississippi transformer factory\",\"fact\":\"USD 528 million announced investment in Mississippi; the company also reports a separate USD 457 million Virginia expansion.\",\"source\":\"https://www.hitachienergy.com/news-and-events/press-releases/2026/09/hitachi-deepens-commitment-to-u-s-manufacturing-with-528-million-mississippi-transformer-factory\",\"equipment\":[\"power_transformers\"],\"entities\":[{\"name\":\"Hitachi Energy\",\"listingHint\":null,\"relation\":\"operating subsidiary\"},{\"name\":\"Hitachi Ltd.\",\"listingHint\":\"TSE:6501\",\"relation\":\"listed parent\"}],\"interpretation\":\"Track the operating company and listed parent separately; announced capacity is not current output.\",\"next\":\"Verify plant milestones, commissioning and consolidated segment exposure.\"},{\"id\":\"nkt-north-america\",\"date\":\"2026-05-05\",\"kind\":\"issuer_product\",\"title\":\"NKT launches North American medium-voltage cable accessory\",\"fact\":\"NKT announced an IEEE-qualified medium-voltage splice for North America.\",\"source\":\"https://www.nkt.com/news-press-releases/nkt-launches-ieeequalified-medium-voltage-splice-for-the-north-american-market\",\"equipment\":[\"cables\",\"cable_accessories\"],\"entities\":[{\"name\":\"NKT\",\"listingHint\":\"XCSE:NKT\",\"relation\":\"North American product offering\"}],\"interpretation\":\"Evidence of market presence, not a disclosed order or transformer exposure.\",\"next\":\"Find contract awards, cable capacity and geographic sales.\"},{\"id\":\"infineon-dg-matrix\",\"date\":\"2026-03-24\",\"kind\":\"issuer_partnership\",\"title\":\"Infineon and DG Matrix collaborate on solid-state transformers\",\"fact\":\"Infineon announced a collaboration involving silicon carbide devices for AI data center and industrial power conversion.\",\"source\":\"https://www.infineon.com/press-release/2026/infgip202603-075\",\"equipment\":[\"solid_state_transformers\",\"power_semiconductors\"],\"entities\":[{\"name\":\"Infineon\",\"listingHint\":\"XETRA:IFX\",\"relation\":\"technology supplier\"},{\"name\":\"DG Matrix\",\"listingHint\":null,\"relation\":\"technology partner\"}],\"interpretation\":\"Technology exposure differs from conventional large power transformers and HVDC converter contracts.\",\"next\":\"Check production readiness, commercial deployments and segment revenue.\"},{\"id\":\"schneider-wartsila-us\",\"date\":\"2026-09-30\",\"kind\":\"issuer_partnership\",\"title\":\"Schneider Electric and Wärtsilä connect US data center power delivery\",\"fact\":\"Schneider Electric, Wärtsilä and Stanley Consultants announced a coordinated approach combining on-site generation, electrical distribution and engineering.\",\"source\":\"https://www.se.com/us/en/about-us/newsroom/news/press-releases/Schneider-Electric-W%C3%A4rtsil%C3%A4-and-Stanley-Consultants-launch-coordinated-approach-for-faster-U-S-data-center-power-delivery-6abd4b475b7ed7308c085a71/\",\"equipment\":[\"on_site_generation\",\"electrical_distribution\"],\"entities\":[{\"name\":\"Schneider Electric\",\"listingHint\":\"XPAR:SU\",\"relation\":\"electrical infrastructure partner\"},{\"name\":\"Wärtsilä\",\"listingHint\":\"XHEL:WRT1V\",\"relation\":\"generation partner\"},{\"name\":\"Stanley Consultants\",\"listingHint\":null,\"relation\":\"engineering partner\"}],\"interpretation\":\"A commercial collaboration addressing grid connection delays; no contract amount or realized earnings inferred.\",\"next\":\"Identify named projects, equipment orders, delivery schedules and segment financials.\"}]")
GRID_REVIEW_DATE=date(2026,12,2)

def grid_theme(as_of,start,end):
    seen=set(); eligible=[]
    for r in GRID_SEED:
        if r["id"] in seen:raise ValueError("duplicate grid evidence")
        seen.add(r["id"])
        observed=day(r["date"])
        if not r["source"].startswith("https://"):raise ValueError("invalid source")
        if observed<=as_of and GRID_REVIEW_DATE<=as_of:eligible.append({**r,"dateBasis":"publication","reviewedOn":str(GRID_REVIEW_DATE),"identityStatus":"candidate_not_joined"})
    eligible.sort(key=lambda r:(r["date"],r["id"]),reverse=True)
    return {"id":"us_grid_equipment","status":"editorial_snapshot_not_live","reviewedOn":str(GRID_REVIEW_DATE) if as_of>=GRID_REVIEW_DATE else None,
            "evidence":eligible,"completedWeekEvidence":[r for r in eligible if start<=day(r["date"])<=end],
            "notice":"Dated source evidence and separate interpretations; listing hints require exact identity validation. No price impact or ranking inferred. No weekly coverage-completeness claim."}

def render_grid(theme):
    e=lambda v:escape(str(v),quote=True)
    items=""
    for r in theme["evidence"]:
        names=", ".join(x["name"] for x in r["entities"])
        items+=f'<article><small>{e(r["date"])} · {e(r["kind"])} · {e(names or "Sector evidence")}</small><h3>{e(r["title"])}</h3><p>{e(r["fact"])}</p><p><b>Interpretation:</b> {e(r["interpretation"])}</p><p><b>Next evidence:</b> {e(r["next"])}</p><a href="{e(r["source"])}">Original source</a></article>'
    return f'<section id="grid"><h2>Structural theme · US grid equipment</h2><p>{e(theme["notice"])} Reviewed {e(theme["reviewedOn"] or "Unavailable")}.</p><div class="grid">{items or "<p>No eligible reviewed evidence.</p>"}</div><p>Completed-week publication matches in this editorial snapshot: {len(theme["completedWeekEvidence"])}. Zero matches does not imply no events.</p></section>'

def load(p):
    return json.loads(p.read_text(encoding="utf-8"))

def checked_int(x):
    if type(x) is not int or x<0:raise ValueError("invalid count")
    return x

def complete_week(as_of):
    end=as_of-timedelta(days=as_of.weekday()+1)
    return end-timedelta(days=6),end

def coverage(doc,as_of,expansion=None):
    stamp=datetime.fromisoformat(doc["generated"].replace("Z","+00:00"))
    if stamp.tzinfo is None or stamp.astimezone(timezone.utc).date()>as_of:raise ValueError("future or undated inventory")
    rows=doc["records"];s=doc["summary"]
    if len({r["id"] for r in rows})!=len(rows):raise ValueError("duplicate listing")
    n=checked_int(s["listings"]);p=checked_int(s["priced"]);m=checked_int(s["missingPrice"])
    if n!=len(rows) or n!=p+m or sum(bool(r.get("priceDate")) for r in rows)!=p:raise ValueError("coverage mismatch")
    sector=checked_int(s["sector"]);editorial=checked_int(s.get("sectorEditorialCandidates",0))
    if not editorial<=sector<=n:raise ValueError("sector mismatch")
    if not 0<=checked_int(s["fundamentals"])<=n:raise ValueError("fundamental coverage")
    original={"listings":n,"datedPrices":p,"missingPrices":m}
    added=0
    if expansion is not None:
        if expansion.get("schemaVersion")!=1 or expansion.get("baselineCount")!=n or day(expansion["reviewed"])>as_of:raise ValueError("expansion scope")
        ids={r["id"] for r in rows}
        for r in expansion["records"]:
            if r["id"] in ids or r.get("baselineMember") is not False or r.get("priceDate") is not None or r.get("priceStatus")!="not_connected":raise ValueError("invalid expansion")
            ids.add(r["id"]);added+=1
        n+=added;m+=added
    return {"source":STOCKS,"snapshot":doc["generated"],"listings":n,"datedPrices":p,"missingPrices":m,"sectors":sector,"provisionalSectors":editorial,"publicFundamentals":s["fundamentals"],"originalInventory":original,"expandedReferenceListings":added,"sectorScope":"original inventory only"}

def product_coverage(doc):
    if doc.get("schema_version")!=1:raise ValueError("coverage schema")
    rows=doc["collections"]
    if len({r["id"] for r in rows})!=len(rows):raise ValueError("duplicate collection")
    valid=[r for r in rows if r["status"]=="validated_published_snapshot"]
    count=sum(checked_int(r["record_count"]) for r in valid)
    k=checked_int(doc["equipment_source_categories_completed"]);n=checked_int(doc["equipment_source_records"])
    if k>8:raise ValueError("unexpected kitchen scope")
    rights=doc["commercial_readiness"]
    return {"source":LEIVRO,"collections":len(valid)+k,"sourceEntries":count+n,"kitchenCategories":k,
        "verifiedCrossSourceSkus":checked_int(doc["identity_summary"]["verified_cross_source_skus"]),
        "approvedPricePolicyProducts":checked_int(rights["approved_price_policy_products"]),
        "notice":"Current retrieved catalogue counts, not unique products, source change dates or retailer offers."}

def freight_week(doc,as_of,start,end):
    if doc.get("source",{}).get("status")!="ok":raise ValueError("freight source unavailable")
    out=[]
    for s in doc["series"]:
        if s.get("frequency")!="weekly" or s.get("unit")!="index, 2017 = 100":raise ValueError("freight unit")
        rows=history(s["history"],as_of)
        if not rows or rows[-1]!=(day(s["period"]),s["value"]):raise ValueError("freight summary mismatch")
        current=[r for r in rows if start<=r[0]<=end]
        if len(current)>1:raise ValueError("multiple weekly values")
        if not current:continue
        d,v=current[0];prior=dict(rows).get(d-timedelta(days=7))
        out.append({"series":s["key"],"route":s["route"],"date":str(d),"value":v,"unit":s["unit"],
            "baselineDate":str(d-timedelta(days=7)) if prior is not None else None,"baseline":prior,
            "changePct":round((v/prior-1)*100,4) if prior is not None else None,"source":FREIGHT,
            "notice":"USDA ocean grain freight cost index, not a quoted freight rate."})
    return out


LIVE_COVERAGE="https://stockwatch-nasdaq-display.gauchovidar.workers.dev/coverage-expanded"
US_GRID="https://energy.nordl.dev/data/us-grid-v1.json"
EIA_METHOD="https://www.eia.gov/electricity/930-content/about.html"
EIA_RIGHTS="https://www.eia.gov/about/copyrights_reuse.php"
def get_public(url,limit):
    with urlopen(Request(url,headers={"User-Agent":"Nordl aggregate briefing (+https://nordl.dev/intelligence/)","Accept-Encoding":"identity"}),timeout=15) as r:
        if r.status!=200 or r.geturl()!=url:raise ValueError("unexpected public source response")
        raw=r.read(limit+1)
    if not 0<len(raw)<=limit:raise ValueError("source size")
    return raw
class CoverageParagraph(HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=True);self.paragraph=False;self.parts=[];self.matches=[]
    def handle_starttag(self,tag,attrs):
        if tag=="p":self.paragraph=True;self.parts=[]
    def handle_data(self,data):
        if self.paragraph:self.parts.append(data)
    def handle_endtag(self,tag):
        if tag=="p" and self.paragraph:
            line=" ".join("".join(self.parts).split())
            m=COVERAGE_HEADLINE.fullmatch(line)
            if m:self.matches.append(tuple(map(int,m.groups())))
            self.paragraph=False;self.parts=[]
def current_coverage(html,baseline,as_of,observed_at):
    p=CoverageParagraph();p.feed(html);p.close()
    if len(p.matches)!=1:raise ValueError("coverage page contract")
    total,universe,added,existing=p.matches[0]
    stamp=datetime.fromisoformat(observed_at)
    if stamp.tzinfo is None or stamp.astimezone(timezone.utc).date()!=as_of or universe!=baseline["listings"] or existing!=baseline["datedPrices"] or total!=existing+added or not 0<=existing<=total<=universe:raise ValueError("coverage scope")
    return {"source":LIVE_COVERAGE,"observedAt":observed_at,"combined":total,"additional":added,"baseline":existing,"universe":universe,
            "notice":"Observed current-only display coverage, not archived history or a completed-session count. Exchange snapshots can expire. Open the live page for current coverage."}
def price_recovery_brief(html,stock,expansion,live):
    """Reuse the already fetched expanded coverage page. Review-only aggregates."""
    from expanded_price_recovery_n75 import parse
    try:
        report=parse(html,stock,expansion,as_of=datetime.fromisoformat(live["observedAt"]).astimezone(timezone.utc).date())
    except OSError as exc:
        raise ValueError("coverage identity overlay unavailable") from exc
    if any(report[k]!=live[v] for k,v in (("covered","combined"),("universe","universe"),("baseline","baseline"),("additional","additional"))):
        raise ValueError("briefing coverage reconciliation")
    venues=[{k:r[k] for k in ("mic","remaining","mapped","unmapped")} for r in report["byVenue"] if r["remaining"]]
    if any(not re.fullmatch(r"[A-Z0-9]{4}",r["mic"]) for r in venues):
        raise ValueError("venue identity")
    return {"scope":"review_only_price_recovery_aggregates","observedAt":live["observedAt"],"source":LIVE_COVERAGE,
            "remaining":report["remaining"],"byCohort":report["byCohort"],"byVenue":venues,
            "mappingAvailable":sum(r["mapped"] for r in venues),"mappingNeeded":sum(r["unmapped"] for r in venues),
            "notice":"Mapping availability is not source entitlement. A missing mapping is a public coverage state; private references may already exist. No price history, provider outage or collection authorization inferred."}

def render_price_recovery(data):
    e=lambda v:escape(str(v),quote=True)
    if not data:return '<section id="price-recovery"><h2>Price recovery priorities</h2><p>Verified recovery breakdown unavailable; use the <a href="https://stockwatch-nasdaq-display.gauchovidar.workers.dev/coverage-expanded">live coverage page</a>.</p></section>'
    rows="".join(f'<tr><th scope="row">{e(r["mic"])}</th><td>{r["remaining"]}</td><td>{r["mapped"]}</td><td>{r["unmapped"]}</td></tr>' for r in data["byVenue"])
    cohorts=data["byCohort"]
    return f'<section id="price-recovery"><h2>Price recovery priorities</h2><p>{data["remaining"]} missing dated listings: {cohorts["original"]["remaining"]} original inventory and {cohorts["expansion"]["remaining"]} expansion. Observed {e(data["observedAt"])}.</p><p>{data["mappingAvailable"]} with public mapping available: review permitted price sources and observation dates. {data["mappingNeeded"]} need mapping review: reconcile existing private references before searching for new identities.</p><div class="scroll" tabindex="0" role="region" aria-label="Source-dated observations; scroll horizontally"><table><caption>Remaining listings by primary market</caption><thead><tr><th scope="col">Market MIC</th><th scope="col">Missing</th><th scope="col">Mapping available</th><th scope="col">Mapping needed</th></tr></thead><tbody>{rows or "<tr><td colspan=4>No missing listings in this scope</td></tr>"}</tbody></table></div><p>{e(data["notice"])} <a href="{LIVE_COVERAGE}">Live coverage evidence</a></p></section>'

def us_grid_summary(doc,as_of):
    if (doc.get("schemaVersion")!=1 or doc.get("source")!="U.S. Energy Information Administration, Form EIA-930" or doc.get("dataStatus")!="preliminary_reported_values" or doc.get("methodologyUrl")!=EIA_METHOD or doc.get("rightsUrl")!=EIA_RIGHTS or doc.get("units")!={"hourly":"MW","dailyEnergy":"MWh"}):raise ValueError("US grid provenance")
    d=day(doc["date"])
    if not 1<=(as_of-d).days<=7:raise ValueError("US grid stale/future")
    rows=doc["authorities"];codes={r["code"] for r in rows}
    core={"CISO","ERCO","ISNE","MISO","NYIS","PJM","SWPP"}
    if len(codes)!=len(rows) or doc["authorityCount"]!=len(rows) or not core<=codes or doc["coreCount"]!=7:raise ValueError("US grid coverage")
    out=[]
    for r in rows:
        if r["code"] not in core:continue
        if r["date"]!=doc["date"] or r["hours"]!=24 or r.get("coreMarket") is not True:raise ValueError("US grid day")
        for k in ("peakDemandMW","demandMWh","generationMWh"):
            if type(r[k]) not in (int,float) or not math.isfinite(r[k]) or abs(r[k])>48e6:raise ValueError("US grid measure")
        if r["peakDemandMW"]<=0 or r["demandMWh"]<=0:raise ValueError("US grid demand")
        out.append({k:r[k] for k in ("code","name","peakDemandMW","demandMWh","generationMWh")})
    return {"source":EIA_METHOD,"sourceSnapshot":US_GRID,"date":doc["date"],"retrievedAt":doc["retrievedAt"],"authorityCount":len(rows),
        "core":sorted(out,key=lambda r:r["peakDemandMW"],reverse=True),"notice":"Preliminary EIA reported data; aligned UTC day, individual peaks need not coincide. No national total, cause or reliability inference."}
def render_us_grid(data):
    if not data:return '<section id="us-grid"><h2>US electricity</h2><p>No eligible published EIA grid snapshot available. <a href="https://energy.nordl.dev/us-grid.html">Energy North America</a>.</p></section>'
    e=lambda v:escape(str(v),quote=True)
    rows="".join(f'<tr><th>{e(r["name"])}</th><td>{r["peakDemandMW"]/1000:,.2f}</td><td>{r["demandMWh"]/1000:,.2f}</td><td>{r["generationMWh"]/1000:,.2f}</td></tr>' for r in data["core"])
    return f'<section id="us-grid"><h2>US electricity · {e(data["date"])} UTC</h2><p>{e(data["authorityCount"])} balancing authorities with complete data. {e(data["notice"])}</p><div class="scroll" tabindex="0" role="region" aria-label="Source-dated observations; scroll horizontally"><table><thead><tr><th>Authority</th><th>Peak GW</th><th>Demand GWh</th><th>Generation GWh</th></tr></thead><tbody>{rows}</tbody></table></div><p><a href="{EIA_METHOD}">EIA-930 source</a> · <a href="https://energy.nordl.dev/us-grid.html">Energy North America</a></p></section>'

def build(stock,freight,energy,leivro,as_of,*,live_html=None,observed_at=None,us_grid=None,public_aggregate=False,expansion=None):
    start,end=complete_week(as_of);errors={}
    def safe(name,fn,default):
        try:return fn()
        except (ValueError,TypeError,KeyError,AttributeError,OverflowError) as e:
            errors[name]=type(e).__name__;return default
    daily={"date":str(as_of),"stockwatch":safe("stockwatch",lambda:coverage(stock,as_of,expansion),None),
           "leivro":safe("leivro",lambda:product_coverage(leivro),None)}
    if live_html is not None and daily["stockwatch"]:
        daily["currentPriceCoverage"]=safe("currentPriceCoverage",lambda:current_coverage(live_html,daily["stockwatch"],as_of,observed_at),None)
    else:daily["currentPriceCoverage"]=None
    if not public_aggregate:
        daily["priceRecovery"]=safe("priceRecovery",lambda:price_recovery_brief(live_html,stock,expansion,daily["currentPriceCoverage"]),None) if expansion is not None and daily["currentPriceCoverage"] else None
        if daily["priceRecovery"] is None:errors.setdefault("priceRecovery","Verified recovery breakdown unavailable")
    daily["usGrid"]=safe("usGrid",lambda:us_grid_summary(us_grid,as_of),None) if us_grid is not None else None
    hydro=safe("reservoirs",lambda:reservoirs(energy,as_of),[])
    daily["reservoirContext"]=[{**r,"source":ENERGY,"attribution":"NVE; Nordl processing"} for r in hydro]
    latest=safe("freight_context",lambda:weekly_freight(freight,as_of),[])
    daily["freightContext"]=latest
    weekly={"start":str(start),"end":str(end),"freight":safe("freight_week",lambda:freight_week(freight,as_of,start,end),[]),
            "reservoirs":[r for r in daily["reservoirContext"] if start<=day(r["date"])<=end],
            "stockwatch":"Weekly price-performance archive not connected; no inferred returns.",
            "leivro":"Historical catalogue revisions not yet supplied; no inferred changes.",
            "notice":"Completed ISO week. Weekly observations only; not a replay of every daily report."}
    return {"schemaVersion":1,"publication":"public_aggregate_noindex" if public_aggregate else "review_candidate_only","asOf":str(as_of),"daily":daily,"weekly":weekly,"themes":[grid_theme(as_of,start,end)],"unavailable":errors}

def render_graph_preview(graph):
    """Render only reviewed candidate output, with accessible evidence paths."""
    if not graph:return '<section id="evidence-graph"><h2>Evidence graph · review preview</h2><p>No eligible graph available.</p></section>'
    if graph.get("publication")!="review_candidate_only":raise ValueError("graph publication")
    e=lambda v:escape(str(v),quote=True)
    nodes={n["id"]:n for n in graph["nodes"]};summary=graph["summary"]
    if len(nodes)!=len(graph["nodes"]) or summary["nodes"]!=len(nodes) or summary["edges"]!=len(graph["edges"]) or summary["stories"]!=len(graph["stories"]):raise ValueError("graph counts")
    cards=[]
    for s in graph["stories"]:
        related=[x for x in graph["edges"] if x["from"]==s["eventId"]]
        operating={x["to"] for x in related if x["kind"]=="operating_entity_announced_investment"}
        related.extend(x for x in graph["edges"] if x["from"] in operating and x["kind"]=="documented_operating_subsidiary")
        rows=[]
        for x in related:
            from urllib.parse import urlsplit
            url=urlsplit(x["source"])
            if url.scheme!="https" or not url.hostname or url.username or url.password:raise ValueError("graph source")
            target=nodes[x["to"]];origin=nodes[x["from"]]
            rows.append(f'<li><b>{e(origin["name"])}</b> → {e(x["kind"].replace("_"," "))} → <b>{e(target["name"])}</b> <a href="{e(x["source"])}">Evidence</a><small> · source/reference date {e(x["sourceDate"])} · reviewed {e(x["reviewedOn"])} · {e(x["limitation"])}</small></li>')
        unresolved=s["linkStatus"]=="unresolved"
        status="Identity review required — no listing edge" if unresolved else "Source-linked research reference"
        cards.append(f'<article class="graph-story" data-link-status="{e(s["linkStatus"])}"><small>{e(status)} · published {e(s["publishedOn"])}</small><h3>{e(s["title"])}</h3><p>{e(s["fact"])}</p><p><b>Research interpretation:</b> {e(s["interpretation"])}</p><details><summary>Inspect {len(rows)} evidence relationships</summary><ul class="graph-paths">{"".join(rows)}</ul></details><p><b>Next:</b> {e(s["nextResearch"])}</p></article>')
    return f'<section id="evidence-graph"><h2>Evidence graph · review preview</h2><p>{e(graph["notice"])}</p><p>{e(summary["stories"])} stories · {e(summary["linkedStories"])} source-linked · {e(summary["unresolvedStories"])} unresolved · {e(summary["nodes"])} nodes · {e(summary["edges"])} relationships</p><div class="graph-grid">{"".join(cards) or "<p>No eligible stories.</p>"}</div></section>'

def render_public_paths(d):
    if not d or not d.get("stories"):return ""
    if d["publication"]!="public_evidence_paths_noindex":raise ValueError("public path scope")
    e=lambda v:escape(str(v),quote=True)
    from urllib.parse import urlsplit
    def source(url):
        u=urlsplit(url)
        if u.scheme!="https" or not u.hostname or u.username or u.password:raise ValueError("public source URL")
        return e(url)
    cards=[]
    for story in d["stories"]:
        steps="".join(f'<li><b>{e(x["name"])}</b><small>{e(x["relationship"])} · reference {e(x["referenceDate"])} · reviewed {e(x["reviewedOn"])} · <a href="{source(x["source"])}">Evidence</a></small></li>' for x in story["steps"])
        cards.append(f'<article class="public-path"><small>Published {e(story["publishedOn"])}</small><h3>{e(story["title"])}</h3><ol class="graph-paths">{steps}</ol><p><a href="{source(story["source"])}">Original announcement</a></p></article>')
    return f'<section id="public-evidence-paths"><h2>Company and infrastructure connections</h2><p>{e(d["notice"])}</p><div class="graph-grid">{"".join(cards)}</div><p><a href="#grid">Read the documented developments and limitations</a> · <a href="https://energy.nordl.dev/grid-supply.html">Energy supply-chain research</a> · <a href="https://stocks.nordl.dev/investment-themes.html">Stockwatch investment themes</a></p></section>'

def render(d,*,graph_preview=None,public_paths=None):
    e=lambda v:escape(str(v),quote=True)
    daily,week=d["daily"],d["weekly"]
    stock=daily["stockwatch"];products=daily["leivro"]
    cards=""
    live=daily.get("currentPriceCoverage")
    if live:
        remaining=live["universe"]-live["combined"]
        cards+=f'<article class="coverage-primary"><small>Combined current-only price coverage</small><strong>{e(live["combined"])}/{e(live["universe"])}</strong><p>{e(live["baseline"])} local dated listings + {e(live["additional"])} unique additional source observations · {e(remaining)} still missing</p><p>Observed {e(live["observedAt"])} · {e(live["notice"])}</p><a href="{LIVE_COVERAGE}">Live coverage</a></article>'
    if stock:
        for label,value,sub in (("Stockwatch inventory dated prices",f'{stock["datedPrices"]}/{stock["listings"]}',f'Local inventory subset, not combined coverage · snapshot {stock["snapshot"]}'),("Sector categories",f'{stock["sectors"]}/{stock["originalInventory"]["listings"]}',f'{stock["provisionalSectors"]} provisional editorial · original inventory only'),("Public fundamentals",stock["publicFundamentals"],"Not private issuer-profile coverage")):
            cards+=f'<article><small>{e(label)}</small><strong>{e(value)}</strong><p>{e(sub)}</p></article>'
    if products:cards+=f'<article><small>Leivro source entries</small><strong>{e(products["sourceEntries"])}</strong><p>{e(products["collections"])} validated collections; possible overlap</p></article>'
    h="".join(f'<tr><th>{e(r["series"].split(":")[-1])}</th><td>{e(r["date"])}</td><td>{e(r["value"])}%</td><td>{e(r["baseline"])}%</td><td>{e(r["changePp"])} pp</td></tr>' for r in week["reservoirs"])
    f="".join(f'<tr><th>{e(r["route"])}</th><td>{e(r["date"])}</td><td>{e(r["value"])}</td><td>{e(str(r["changePct"])+"%" if r["changePct"] is not None else "Unavailable — no comparable baseline")}</td></tr>' for r in week["freight"])
    gaps="".join(f'<li>{e(k)}: unavailable or invalid</li>' for k in d["unavailable"])
    public=d["publication"]=="public_aggregate_noindex"
    graph_html=render_public_paths(public_paths) if public else render_graph_preview(graph_preview)
    recovery_html="" if public else render_price_recovery(daily.get("priceRecovery"))
    recovery_nav="" if public else '<a href="#price-recovery">Price recovery</a>'
    intelligence_html="" if public else render_intelligence_coverage(daily.get("sentinelCryptoCoverage"))
    graph_nav=('<a href="#public-evidence-paths">Company connections</a>' if graph_html else "") if public else '<a href="#evidence-graph">Evidence graph</a>'
    edition="SOURCE-LINKED PUBLIC AGGREGATES" if public else "REVIEW CANDIDATE"
    footer="Source-dated public aggregates · no raw quote data or inferred causation." if public else "Preview only · source-dated facts; no automatic conclusions about causation or investment returns."
    return f"""<!doctype html><html lang="en"><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1"><meta name="robots" content="noindex"><title>Nordl Intelligence Briefing</title><style>
    *{{box-sizing:border-box}}body{{margin:0;background:#101722;color:#edf4fb;font:16px/1.55 system-ui}}main{{max-width:1120px;margin:auto;padding:28px}}header{{border-bottom:1px solid #3b5064;padding-bottom:24px}}small,p{{color:#becbd9}}h1{{font-size:clamp(28px,5vw,46px);margin:8px 0}}h2{{margin-top:32px}}nav{{display:flex;gap:20px;flex-wrap:wrap}}a{{color:#9ce0ed}}.grid{{display:grid;grid-template-columns:repeat(auto-fit,minmax(210px,1fr));gap:12px}}article{{background:#1b2939;border:1px solid #3b5064;border-radius:12px;padding:18px}}article strong{{font-size:34px;display:block;margin:8px 0}}.coverage-primary{{border-color:#65a7a5;grid-column:span 2}}@media(max-width:600px){{.coverage-primary{{grid-column:span 1}}}}.graph-grid{{display:grid;grid-template-columns:repeat(auto-fit,minmax(min(100%,360px),1fr));gap:12px}}.graph-paths{{padding-inline-start:20px}}.graph-paths li{{margin:10px 0;overflow-wrap:anywhere}}.graph-paths small{{display:block}}summary{{cursor:pointer;padding:8px 0}}.scroll{{overflow:auto}}table{{border-collapse:collapse;width:100%;text-align:left}}td,th{{padding:10px;border-bottom:1px solid #3b5064}}main,section,article{{min-width:0}}.scroll{{max-width:100%;overflow-x:auto}}.scroll th{{white-space:nowrap}}.scroll td{{min-width:95px}}nav a{{padding:8px 0}}@media(max-width:420px){{main{{padding:16px}}.grid{{grid-template-columns:minmax(0,1fr)}}article{{padding:12px}}}}footer{{border-top:1px solid #3b5064;margin-top:24px;padding-top:16px}}:focus-visible{{outline:3px solid #9ce0ed}}</style><main><header><small>NORDL / INTELLIGENCE · {edition}</small><h1>What the data tells us</h1><p>Briefing date {e(d["asOf"])}. Current catalogue coverage and latest completed-week evidence. Not investment advice or live quotes.</p><nav aria-label="Briefing sections"><a href="https://nordl.dev/">Nordl home</a><a href="#daily">Daily overview</a>{recovery_nav}<a href="#weekly">Weekly report</a><a href="#us-grid">US electricity</a><a href="#grid">Grid equipment</a>{graph_nav}<a href="#gaps">Data gaps</a></nav></header><section id="daily" aria-labelledby="daily-title"><h2 id="daily-title">Daily overview</h2><p>Coverage as observed on {e(d["asOf"])}. Catalogue inventory and dated coverage are not current executable prices. Missing sources remain listed below.</p><div class="grid">{cards or "<p>No eligible daily coverage metrics available.</p>"}</div><p><a href="{STOCKS}">Stockwatch coverage</a> · <a href="{LEIVRO}">Leivro dataset catalogue</a></p></section>{recovery_html}<section id="weekly" aria-labelledby="weekly-title"><h2 id="weekly-title">Completed week · {e(week["start"])} to {e(week["end"])}</h2><p>Only eligible observations within the completed week. Source periods can differ; unavailable baselines are not zero.</p><h3>Reservoir deviations from seasonal normal</h3><div class="scroll" tabindex="0" role="region" aria-label="Source-dated observations; scroll horizontally"><table><thead><tr><th>Zone</th><th>Week ending</th><th>Fill</th><th>Normal</th><th>Deviation</th></tr></thead><tbody>{h or '<tr><td colspan="5">No eligible observations for this week</td></tr>'}</tbody></table></div><p><a href="{ENERGY}">NVE hydropower statistics</a> · NVE attribution; Nordl processing. Significant deviations only, not a generation forecast.</p><h3>Ocean grain cost indices</h3><div class="scroll" tabindex="0" role="region" aria-label="Source-dated observations; scroll horizontally"><table><thead><tr><th>Route</th><th>Period</th><th>Index</th><th>Week change</th></tr></thead><tbody>{f or '<tr><td colspan="4">No eligible observations for this week</td></tr>'}</tbody></table></div><p><a href="{FREIGHT}">USDA AMS source</a> · 2017=100, not executable freight prices.</p><p>{e(week["stockwatch"])}</p><p>{e(week["leivro"])}</p></section>{intelligence_html}{render_us_grid(daily.get("usGrid"))}{render_grid(d["themes"][0])}{graph_html}<section id="gaps" aria-labelledby="gaps-title"><h2 id="gaps-title">Data gaps and next research</h2><p>These are coverage gaps or research questions, not evidence of a zero value or confirmed commercial opportunity.</p><ul>{gaps}<li>Daily share-price coverage and annual financial histories.</li><li>Energy demand, generation, inflow and outage history.</li><li>Verified product identities, price quotes and compatibility.</li><li>Port waiting times, bunker costs and vessel supply.</li></ul></section><footer>{footer}</footer></main></html>"""

def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--as-of",required=True,type=day);p.add_argument("--energy-file",required=True,type=Path)
    p.add_argument("--leivro-file",required=True,type=Path);p.add_argument("--out",required=True,type=Path)
    p.add_argument("--public-aggregate",action="store_true");p.add_argument("--fetch-public-context",action="store_true")
    p.add_argument("--public-evidence-paths",action="store_true")
    a=p.parse_args()
    if a.public_evidence_paths and not a.public_aggregate:p.error("public evidence paths require public aggregate edition")
    live_html=None;us_grid=None;observed_at=None
    if a.fetch_public_context:
        try:
            live_html=get_public(LIVE_COVERAGE,1024*1024).decode("utf-8");observed_at=datetime.now(timezone.utc).isoformat()
        except (OSError,ValueError):pass
        try:us_grid=json.loads(get_public(US_GRID,2*1024*1024))
        except (OSError,ValueError):pass
    d=build(load(ROOT/"data/listing-coverage-v1.json"),load(ROOT/"data/shipping-open.json"),load(a.energy_file),load(a.leivro_file),a.as_of,live_html=live_html,observed_at=observed_at,us_grid=us_grid,public_aggregate=a.public_aggregate,expansion=load(ROOT/"data/grid-listing-expansion-v1.json"))
    if a.fetch_public_context and not a.public_aggregate:
        try:d["daily"]["sentinelCryptoCoverage"]=collect_intelligence_coverage(get_public,a.as_of)
        except (ValueError,OSError):d["unavailable"]["sentinelCryptoCoverage"]="Unavailable for requested date"
    a.out.mkdir(parents=True,exist_ok=True)
    (a.out/"briefing.json").write_text(json.dumps(d,indent=2,allow_nan=False)+"\n",encoding="utf-8")
    graph_preview=None;public_paths=None
    if not a.public_aggregate or a.public_evidence_paths:
        from nordl_evidence_graph_n75 import graph,public_projection
        try:
            candidate=graph(load(ROOT/"data/grid-evidence-registry-v1.json"),load(ROOT/"data/grid-listing-expansion-v1.json"),load(ROOT/"data/listing-coverage-v1.json"),a.as_of)
            if a.public_aggregate:public_paths=public_projection(candidate,a.as_of)
            else:graph_preview=candidate
        except (OSError,ValueError,TypeError,KeyError,AttributeError) as exc:
            print("N75_GRAPH_PREVIEW_UNAVAILABLE "+type(exc).__name__)
    (a.out/"briefing.html").write_text(render(d,graph_preview=graph_preview,public_paths=public_paths),encoding="utf-8")
    print("NORDL_BRIEFING "+json.dumps({"date":d["asOf"],"week":d["weekly"]["start"],"weeklyFreight":len(d["weekly"]["freight"]),"weeklyReservoirs":len(d["weekly"]["reservoirs"]),"unavailable":d["unavailable"],"publication":d["publication"]}))
if __name__=="__main__":main()
