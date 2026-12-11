// Read-only approved factual projection; no collector, admission or comparison backend.
const root=document.getElementById("sector-expansion");
const countries={DE:"Germany",SE:"Sweden",DK:"Denmark",FI:"Finland",GB:"United Kingdom",EU:"European Union",PL:"Poland",FR:"France",HR:"Croatia",CDG:"Paris Charles de Gaulle",AMS:"Amsterdam Schiphol",MAD:"Madrid",FRA:"Frankfurt",BCN:"Barcelona"};
const text=(v)=>v===null||v===undefined?"Not reported":typeof v==="number"?v.toLocaleString("en-GB",{maximumFractionDigits:20}):String(v);
const node=(tag,value,cls)=>{const e=document.createElement(tag);if(value!==undefined)e.textContent=value;if(cls)e.className=cls;return e;};
const country=v=>countries[v]??v;
const code=document.body.dataset.publicSector==="road"?"road_rail":document.body.dataset.publicSector;
const sector=code==="medicine"||code==="road_rail"?code:"aviation";
const fmtAmount=(v,c)=>v==null?"Not reported":text(v)+" "+text(c);
function link(url,label){const a=node("a",label);const u=new URL(url);if(u.protocol!=="https:")throw Error("Invalid source URL");a.href=u.href;return a;}
function select(id,values,labels=x=>x){const s=root.querySelector("#"+id);s.replaceChildren(new Option("All","all"),...values.map(v=>new Option(labels(v),v)));return s;}
function field(dl,label,value){dl.append(node("dt",label),node("dd",text(value)));}
function sourcesFor(ids,byId){const d=node("details");d.append(node("summary","Sources and reuse"));for(const id of ids){const s=byId.get(id);if(!s)throw Error("Unresolved source");const p=node("p");p.append(link(s.url,s.attribution),document.createTextNode(" · Published: "+text(s.published)+" · "+text(s.locator)+" · "),link(s.policy,s.licence));if(s.url.includes("eurostat"))p.append(document.createTextNode(" · Nordl selected and normalized the reported values; Eurostat is not responsible for this adaptation."));else p.append(document.createTextNode(" · Contains public sector information licensed under the Open Government Licence v3."));d.append(p);}return d;}
// A03-13: explanatory labels for the four existing approved Road & Rail projects; no inferred joins or new facts.
const roadJourney={
  "project:GB:transpennine-upgrade": [
    "Delivery milestone",
    "Reported opened electrified section; wider programme still in construction.",
    "Supplier award, delivery acceptance and issuer financial evidence not reported."
  ],
  "project:GB:east-west-rail": [
    "Planned investment / delivery milestone",
    "Spending review commitment is for central/eastern sections; phase 1 works and operations are separately reported, with passenger start delayed.",
    "No contract award, supplier allocation or recognised revenue established."
  ],
  "project:GB:hs2": [
    "Planned investment / delivery milestone",
    "Programme cost estimate and nominal expenditure are different bases; tunnelling milestone does not establish completion or revenue.",
    "No matched contract award, supplier revenue or margin; service date is a target."
  ],
  "project:GB:lower-thames-crossing": [
    "Planning / consent",
    "Development consent is not financing, tender, award or construction completion.",
    "No amount, award, supplier or issuer financial result reported."
  ]
};
function project(r,byId){const article=node("article",undefined,"sp-compare sp-project");article.dataset.recordId=r.id;article.append(node("h3",r.name),node("p",country(r.country)+(r.city?" · "+r.city:""),"nk-source"),node("p",r.stage??r.status));const dl=node("dl",undefined,"sp-evidence-fields");if("stageAsOf"in r)field(dl,"Stage as of",r.stageAsOf);if("costBasis"in r){field(dl,"Estimated cost lower bound",fmtAmount(r.costEstimateLow,r.currency));field(dl,"Estimated cost upper bound",fmtAmount(r.costEstimateHigh,r.currency));field(dl,"Basis",r.costBasis);field(dl,"Planned construction start",r.plannedConstructionStart);}else{field(dl,"Reported amount",fmtAmount(r.amount,r.currency));if("amountBasis"in r)field(dl,"Amount basis",r.amountBasis);for(const [k,label] of [["estimateLow","Estimate lower bound (2025 prices)"],["estimateHigh","Estimate upper bound (2025 prices)"],["spentNominalAsOf20260331","Nominal spend as of 31 March 2026"]])if(k in r)field(dl,label,fmtAmount(r[k],r.currency));for(const [k,label] of [["routeMiles","Route miles"],["routeElectrifiedPct","Route electrified (%)"],["firstServiceTarget","First service target"],["capacityBaseline","Capacity baseline"],["capacityTarget","Capacity target"],["capacityUnit","Capacity definition"]])if(k in r)field(dl,label,r[k]);}const evidence=roadJourney[r.id];if(r.sector==="road_rail"&&evidence){const context=node("section",undefined,"sp-insight");context.append(node("h4","Research stage · "+evidence[0]),node("p",evidence[1]),node("p",evidence[2],"nk-source"));article.append(context);}field(dl,"Evidence observed",r.observedOn);article.append(dl,sourcesFor(r.sourceIds??[r.sourceId],byId));return article;}
function obsRow(r,byId){const tr=node("tr");tr.dataset.recordId=r.id;const first=node("th",country(r.geo));first.scope="row";tr.append(first);for(const v of [r.metric,r.period,text(r.value)+" "+r.unit,r.scope,r.precision,r.vintage??"See source publication",r.sourceFlag??"Not reported"])tr.append(node("td",text(v)));const td=node("td");td.append(sourcesFor([r.sourceId],byId));if(r.limitation)td.append(node("p",r.limitation,"nk-source"));tr.append(td);return tr;}
async function init(){const res=await fetch("data/sector-expansion-a0305.json");if(!res.ok)throw Error("Unavailable");const d=await res.json();if(d.schemaVersion!==1||!Array.isArray(d.groups)||!Array.isArray(d.sources))throw Error("Invalid data");const all=d.groups.flatMap(g=>g.rows);if(all.length!==53||new Set(all.map(r=>r.id)).size!==53)throw Error("Invalid count");const observations=all.filter(r=>r.metric&&(r.sector??"medicine")===sector);const projects=all.filter(r=>r.name&&r.sector===sector);const expected={medicine:[12,6],road_rail:[9,4],aviation:[20,2]}[sector];if(observations.length!==expected[0]||projects.length!==expected[1]||observations.some(r=>r.comparisonEligible!==false||!Number.isFinite(r.value)))throw Error("Unexpected observation scope");const byId=new Map(d.sources.map(s=>[s.id,s]));const unique=a=>[...new Set(a)].sort();const geo=select("sx-geo",unique(observations.map(r=>r.geo)),country),metric=select("sx-metric",unique(observations.map(r=>r.metric))),period=select("sx-period",unique(observations.map(r=>r.period))),stage=select("sx-stage",unique(projects.map(r=>r.stage??r.status)));const search=root.querySelector("#sx-project-search");root.querySelector("#sx-note").textContent=d.notes[sector];const render=()=>{const obs=observations.filter(r=>(geo.value==="all"||r.geo===geo.value)&&(metric.value==="all"||r.metric===metric.value)&&(period.value==="all"||r.period===period.value));const pr=projects.filter(r=>(stage.value==="all"||(r.stage??r.status)===stage.value)&&r.name.toLowerCase().includes(search.value.trim().toLowerCase()));root.querySelector("#sx-rows").replaceChildren(...obs.map(r=>obsRow(r,byId)));root.querySelector("#sx-projects").replaceChildren(...pr.map(r=>project(r,byId)));root.querySelector("#sx-count").textContent=obs.length+" / "+observations.length+" observations";root.querySelector("#sx-project-count").textContent=pr.length+" / "+projects.length+" projects";root.querySelector("#sx-obs-empty").hidden=obs.length!==0;root.querySelector("#sx-project-empty").hidden=pr.length!==0;};for(const x of [geo,metric,period,stage])x.addEventListener("change",render);search.addEventListener("input",render);render();root.querySelector("#sx-status").textContent="Approved factual evidence · "+d.asOf+" · no automatic cross-vintage comparisons";root.querySelector("#sx-content").hidden=false;}
if(root)init().catch(()=>{root.querySelector("#sx-content").hidden=true;root.querySelector("#sx-status").textContent="Approved expansion evidence unavailable.";});
