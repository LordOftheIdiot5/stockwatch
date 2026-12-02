"""Build the Nordl daily and completed-week briefing from existing datasets.
Public-review candidate contains aggregate catalogue metrics and attributed open
NVE/USDA observations only. No raw quotes, private profiles or new rankings.
"""
from __future__ import annotations
import argparse,json,math
from datetime import date,datetime,timedelta,timezone
from html import escape
from pathlib import Path
from intelligence_n46 import history,day,weekly_freight
from intelligence_energy_n46 import reservoirs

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

def coverage(doc,as_of):
    stamp=datetime.fromisoformat(doc["generated"].replace("Z","+00:00"))
    if stamp.tzinfo is None or stamp.astimezone(timezone.utc).date()>as_of:raise ValueError("future or undated inventory")
    rows=doc["records"];s=doc["summary"]
    if len({r["id"] for r in rows})!=len(rows):raise ValueError("duplicate listing")
    n=checked_int(s["listings"]);p=checked_int(s["priced"]);m=checked_int(s["missingPrice"])
    if n!=len(rows) or n!=p+m or sum(bool(r.get("priceDate")) for r in rows)!=p:raise ValueError("coverage mismatch")
    sector=checked_int(s["sector"]);editorial=checked_int(s.get("sectorEditorialCandidates",0))
    if not editorial<=sector<=n:raise ValueError("sector mismatch")
    if not 0<=checked_int(s["fundamentals"])<=n:raise ValueError("fundamental coverage")
    return {"source":STOCKS,"snapshot":doc["generated"],"listings":n,"datedPrices":p,"missingPrices":m,"sectors":sector,"provisionalSectors":editorial,"publicFundamentals":s["fundamentals"]}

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

def build(stock,freight,energy,leivro,as_of):
    start,end=complete_week(as_of);errors={}
    def safe(name,fn,default):
        try:return fn()
        except (ValueError,TypeError,KeyError,AttributeError,OverflowError) as e:
            errors[name]=type(e).__name__;return default
    daily={"date":str(as_of),"stockwatch":safe("stockwatch",lambda:coverage(stock,as_of),None),
           "leivro":safe("leivro",lambda:product_coverage(leivro),None)}
    hydro=safe("reservoirs",lambda:reservoirs(energy,as_of),[])
    daily["reservoirContext"]=[{**r,"source":ENERGY,"attribution":"NVE; Nordl processing"} for r in hydro]
    latest=safe("freight_context",lambda:weekly_freight(freight,as_of),[])
    daily["freightContext"]=latest
    weekly={"start":str(start),"end":str(end),"freight":safe("freight_week",lambda:freight_week(freight,as_of,start,end),[]),
            "reservoirs":[r for r in daily["reservoirContext"] if start<=day(r["date"])<=end],
            "stockwatch":"Weekly price-performance archive not connected; no inferred returns.",
            "leivro":"Historical catalogue revisions not yet supplied; no inferred changes.",
            "notice":"Completed ISO week. Weekly observations only; not a replay of every daily report."}
    return {"schemaVersion":1,"publication":"review_candidate_only","asOf":str(as_of),"daily":daily,"weekly":weekly,"themes":[grid_theme(as_of,start,end)],"unavailable":errors}

def render(d):
    e=lambda v:escape(str(v),quote=True)
    daily,week=d["daily"],d["weekly"]
    stock=daily["stockwatch"];products=daily["leivro"]
    cards=""
    if stock:
        for label,value,sub in (("Stockwatch dated prices",f'{stock["datedPrices"]}/{stock["listings"]}',stock["snapshot"]),("Sector categories",f'{stock["sectors"]}/{stock["listings"]}',f'{stock["provisionalSectors"]} provisional editorial'),("Public fundamentals",stock["publicFundamentals"],"Not private issuer-profile coverage")):
            cards+=f'<article><small>{e(label)}</small><strong>{e(value)}</strong><p>{e(sub)}</p></article>'
    if products:cards+=f'<article><small>Leivro source entries</small><strong>{e(products["sourceEntries"])}</strong><p>{e(products["collections"])} validated collections; possible overlap</p></article>'
    h="".join(f'<tr><th>{e(r["series"].split(":")[-1])}</th><td>{e(r["date"])}</td><td>{e(r["value"])}%</td><td>{e(r["baseline"])}%</td><td>{e(r["changePp"])} pp</td></tr>' for r in week["reservoirs"])
    f="".join(f'<tr><th>{e(r["route"])}</th><td>{e(r["date"])}</td><td>{e(r["value"])}</td><td>{e(r["changePct"] if r["changePct"] is not None else "Unavailable")}%</td></tr>' for r in week["freight"])
    gaps="".join(f'<li>{e(k)}: unavailable or invalid</li>' for k in d["unavailable"])
    return f"""<!doctype html><html lang="en"><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1"><meta name="robots" content="noindex"><title>Nordl Intelligence Briefing — preview</title><style>
    *{{box-sizing:border-box}}body{{margin:0;background:#101722;color:#edf4fb;font:16px/1.55 system-ui}}main{{max-width:1120px;margin:auto;padding:28px}}header{{border-bottom:1px solid #3b5064;padding-bottom:24px}}small,p{{color:#becbd9}}h1{{font-size:clamp(28px,5vw,46px);margin:8px 0}}h2{{margin-top:32px}}nav{{display:flex;gap:20px;flex-wrap:wrap}}a{{color:#9ce0ed}}.grid{{display:grid;grid-template-columns:repeat(auto-fit,minmax(210px,1fr));gap:12px}}article{{background:#1b2939;border:1px solid #3b5064;border-radius:12px;padding:18px}}article strong{{font-size:34px;display:block;margin:8px 0}}.scroll{{overflow:auto}}table{{border-collapse:collapse;width:100%;text-align:left}}td,th{{padding:10px;border-bottom:1px solid #3b5064}}footer{{border-top:1px solid #3b5064;margin-top:24px;padding-top:16px}}:focus-visible{{outline:3px solid #9ce0ed}}</style><main><header><small>NORDL / INTELLIGENCE · REVIEW CANDIDATE</small><h1>What the data tells us</h1><p>Briefing date {e(d["asOf"])}. Current catalogue coverage and latest completed-week evidence. Not investment advice or live quotes.</p><nav><a href="#daily">Daily overview</a><a href="#weekly">Weekly report</a><a href="#grid">Grid equipment</a><a href="#gaps">Data gaps</a></nav></header><section id="daily"><h2>Daily overview</h2><div class="grid">{cards}</div><p><a href="{STOCKS}">Stockwatch coverage</a> · <a href="{LEIVRO}">Leivro dataset catalogue</a></p></section><section id="weekly"><h2>Completed week · {e(week["start"])} to {e(week["end"])}</h2><h3>Reservoir deviations from seasonal normal</h3><div class="scroll"><table><thead><tr><th>Zone</th><th>Week ending</th><th>Fill</th><th>Normal</th><th>Deviation</th></tr></thead><tbody>{h or '<tr><td colspan="5">No eligible observations for this week</td></tr>'}</tbody></table></div><p><a href="{ENERGY}">NVE hydropower statistics</a> · NVE attribution; Nordl processing. Significant deviations only, not a generation forecast.</p><h3>Ocean grain cost indices</h3><div class="scroll"><table><thead><tr><th>Route</th><th>Period</th><th>Index</th><th>Week change</th></tr></thead><tbody>{f or '<tr><td colspan="4">No eligible observations for this week</td></tr>'}</tbody></table></div><p><a href="{FREIGHT}">USDA AMS source</a> · 2017=100, not executable freight prices.</p><p>{e(week["stockwatch"])}</p><p>{e(week["leivro"])}</p></section>{render_grid(d["themes"][0])}<section id="gaps"><h2>Data gaps and next research</h2><ul>{gaps}<li>Daily share-price coverage and annual financial histories.</li><li>Energy demand, generation, inflow and outage history.</li><li>Verified product identities, price quotes and compatibility.</li><li>Port waiting times, bunker costs and vessel supply.</li></ul></section><footer>Preview only · source-dated facts; no automatic conclusions about causation or investment returns.</footer></main></html>"""

def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--as-of",required=True,type=day);p.add_argument("--energy-file",required=True,type=Path)
    p.add_argument("--leivro-file",required=True,type=Path);p.add_argument("--out",required=True,type=Path)
    a=p.parse_args()
    d=build(load(ROOT/"data/listing-coverage-v1.json"),load(ROOT/"data/shipping-open.json"),load(a.energy_file),load(a.leivro_file),a.as_of)
    a.out.mkdir(parents=True,exist_ok=True)
    (a.out/"briefing.json").write_text(json.dumps(d,indent=2,allow_nan=False)+"\n",encoding="utf-8")
    (a.out/"briefing.html").write_text(render(d),encoding="utf-8")
    print("NORDL_BRIEFING "+json.dumps({"date":d["asOf"],"week":d["weekly"]["start"],"weeklyFreight":len(d["weekly"]["freight"]),"weeklyReservoirs":len(d["weekly"]["reservoirs"]),"unavailable":d["unavailable"],"publication":d["publication"]}))
if __name__=="__main__":main()
