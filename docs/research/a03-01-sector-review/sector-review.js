import {drawer,lineChart,companyUrl} from "../../../sw2/common-v2.js";
import {mountConsolidated} from "./consolidated-view.mjs";
import {groupTransport,selectTransport,projectVersions,priceReferences} from "./review-model.mjs";
import {geoPoints,coordinateLayout,budgetVersions} from "./project-geo.mjs";
import {inputKind,roadProcurement,medicineOverlay} from "./handoff-adapters.mjs";
import {listingIds,existingListing,projectCommercialEvidence,relationshipEvidence,candidateEvidence,findingEvidence} from "./commercial-evidence.mjs";
const $=id=>document.getElementById(id), mode=document.body.dataset.sector, host=$("content");
const localReview=location.protocol==="http:"&&["127.0.0.1","localhost","[::1]"].includes(location.hostname);
const reviewRoot="docs/research/a03-01-sector-review/";
if(localReview){
  const anchor=document.querySelector('.sw2-nav a[href="aviation-v2.html"]');
  if(anchor){
    const links=[["Road & Railroads","road-rail-v2.html","road"],["Medicine","medicine-v2.html","medicine"]];
    let previous=anchor;
    for(const [title,path,kind] of links){
      const existing=document.querySelector('.sw2-nav a[href="'+path+'"]');
      const a=existing||document.createElement("a");a.setAttribute("href",reviewRoot+path);a.textContent=title;
      a.title="Local review only — not a public destination";
      if(kind===mode)a.setAttribute("aria-current","page");
      previous.after(a);previous=a;
    }
  }
}
drawer();
if(!localReview){$("input").disabled=true;$("clear").disabled=true;$("status").textContent="Review disabled outside a loopback HTTP server. No held data can be loaded.";}
const state={road:null,medicine:null,index:null,geo:null,roadNO:null,roadEU:null,medicineOverlay:null};
const label=s=>String(s??"Unavailable").replaceAll("_"," ");
const text=v=>v===null||v===undefined||v===""?"Unavailable":String(v);
function node(tag,value,cls){const n=document.createElement(tag);if(value!==undefined)n.textContent=text(value);if(cls)n.className=cls;return n;}
function add(parent,tag,value,cls){const n=node(tag,value,cls);parent.append(n);return n;}
function link(url,title){try{const u=new URL(url);if(u.protocol!=="https:"||u.username||u.password)throw Error();const a=node("a",title||u.hostname);a.href=u.href;a.target="_blank";a.rel="noopener noreferrer";return a;}catch{return node("span","Source unavailable","sr-meta");}}
function panel(title,description){const s=add(host,"section",undefined,"nk-card sr-panel");add(s,"h2",title);add(s,"p",description);return s;}
function empty(parent,reason){add(parent,"p",reason,"sr-empty");}
function table(parent,headers,rows){if(!rows.length){empty(parent,"No eligible records in this view.");return;}const w=add(parent,"div",undefined,"sr-table");w.tabIndex=0;w.setAttribute("role","region");w.setAttribute("aria-label",headers[0]+" records");const t=add(w,"table"),tr=add(add(t,"thead"),"tr");for(const h of headers){const th=add(tr,"th",h);th.scope="col";}const b=add(t,"tbody");for(const row of rows){const tr=add(b,"tr");row.forEach((v,i)=>{const cell=add(tr,i===0?"th":"td");if(i===0)cell.scope="row";if(v instanceof Node)cell.append(v);else cell.textContent=text(v);});}}
const held=o=>o&&typeof o==="object"&&o.publicationAuthorized===false;
const array=(o,k)=>Array.isArray(o?.[k])?o[k].filter(held):[];
function parseInput(d){
 const extension=inputKind(d);if(extension)return extension;
 if(d?.kind==="a03_project_coordinates_review"&&d.schemaVersion===1&&held(d)&&Array.isArray(d.points)&&d.points.every(held))return "geo";
 if(d?.kind==="norway_road_rail_research_pilot"&&d.schemaVersion===1&&Array.isArray(d.observations)&&d.sources&&d.observations.every(held))return "road";
 if(d?.kind==="cross_sector_research_review_index"&&held(d)&&Array.isArray(d.projects)&&Array.isArray(d.priceRows)&&d.projects.every(p=>held(p)&&Array.isArray(p.versions)&&p.versions.every(v=>held(v.record)))&&d.priceRows.every(held))return "index";
 if(held(d)&&Array.isArray(d.projects)&&Array.isArray(d.prices)&&Array.isArray(d.milestones)&&Array.isArray(d.companies)&&Array.isArray(d.trials)&&[d.projects,d.prices,d.milestones,d.companies,d.trials].every(a=>a.every(held)))return "medicine";
 throw Error("Unrecognized schema or missing research hold flag");
}
function select(parent,title,items,onChange){const l=add(parent,"label");add(l,"span",title);const s=add(l,"select");for(const [v,name] of items){const o=add(s,"option",name);o.value=v;}s.addEventListener("change",onChange);return s;}
function transport(){
 const s=panel("Traffic, freight and investment","Each series is isolated by geography, metric, unit, status, price basis, source and frequency. Plans and proposals are not actual spending.");
 const d=state.road,g=groupTransport(d),rows=[...g.values()].flat();
 if(!rows.length){empty(s,"Norwegian traffic and budget data unavailable until the local baseline is loaded.");return;}
 add(s,"p","Research snapshot: "+text(d.asOf)+" · "+rows.length+" usable observations in loaded file · "+g.size+" separate series · no publication authorization.","nk-source");
 const controls=add(s,"div",undefined,"sr-controls"), output=add(s,"div");let series,range;
 const options=[...g.keys()].sort((a,b)=>g.get(b).length-g.get(a).length||a.localeCompare(b));
 function render(){
  output.replaceChildren();const all=g.get(series.value)||[], result=selectTransport(all,range.value), first=all[0];
  if(!first){empty(output,"Select an available series.");return;}
  add(output,"p",label(first.scope)+" · "+label(first.metric)+" · "+label(first.unit)+" · "+label(first.status)+" · "+label(first.priceBasis),"nk-source");
  if(result.chartable){const chart=add(output,"div",undefined,"sr-chart");lineChart(chart,result.selected.map(o=>({date:o.period,value:o.value})),{unit:first.unit,label:label(first.metric)});}else empty(output,"Chart withheld: this selection is a plan/proposal, has a gap or duplicate, or has fewer than two comparable observed periods.");
  if(result.latest&&first.status==="observed"){
   const kpis=add(output,"div",undefined,"sw2-kpis sr-kpis"),latest=add(kpis,"div",undefined,"sw2-kpi");add(latest,"span","Latest retained observation","nk-label");add(latest,"strong",result.latest.value.toLocaleString("en-GB",{maximumFractionDigits:3}),"nk-value");add(latest,"span",result.latest.period+" · "+label(first.unit),"nk-source");
   const compare=add(kpis,"div",undefined,"sw2-kpi");add(compare,"span","Comparable year-on-year change","nk-label");add(compare,"strong",result.comparison?(result.comparison.percent>0?"+":"")+result.comparison.percent.toFixed(1)+"%":"Unavailable","nk-value");add(compare,"span",result.comparison?result.comparison.period+" → "+result.comparison.latest:"No compatible previous-year observation","nk-source");
   add(output,"p","Why it matters: observed usage can indicate changes in transport demand. This is not a forecast or evidence of a supplier contract.","sr-meta");
  }else add(output,"p","Budget or plan reference only: do not infer actual spending, aggregate overlapping scopes or combine different price bases.","sr-meta");
  table(output,["Period","Value","Unit","Status","Price basis","Source"],result.selected.map(o=>[o.period,o.value,o.unit,label(o.status),o.priceBasis??"Not applicable",link(d.sources[o.source].url,d.sources[o.source].locator||o.source)]));
  const source=d.sources[first.source];add(output,"p",[source.attribution,source.license,source.rights].filter(Boolean).join(" · ")||"Source reuse review pending.","nk-source");
 }
 series=select(controls,"Metric and definition",options.map(k=>[k,JSON.parse(k).map(label).join(" · ")]),render);
 range=select(controls,"Historical period (calendar years)",[["all","All retained"],["1","1 year"],["3","3 years"],["5","5 years"],["10","10 years"]],render);render();
}
function projects(versions,kind){
 const s=panel(kind==="road"?"Infrastructure projects and geography":"Hospital, radiotherapy and medical infrastructure","Stage, dates, cost basis and earlier source versions are preserved. Geography is shown only for eligible source-linked coordinates. No totals across overlapping budgets.");
 const ids=new Set(versions.map(v=>v.record.id));add(s,"p",ids.size+" distinct projects · "+versions.length+" retained source versions · research only.","nk-source");
 const filters=add(s,"div",undefined,"sr-controls");let pick,query;const output=add(s,"div");const stages=[...new Set(versions.map(v=>text(v.record.stage)))].sort();
 function draw(){
  output.replaceChildren();const term=query.value.trim().toLowerCase();const chosen=versions.filter(({record:r})=>(pick.value==="all"||text(r.stage)===pick.value)&&(!term||[r.name,r.id,r.buyer,r.stage].some(v=>String(v??"").toLowerCase().includes(term))));
  geography(output,chosen);investment(output,chosen);projectContracts(output,chosen);
  table(output,["Project / source version","Buyer / operator","Reported stage","Event / disclosed / target","Budget and other observations","Documented contractors / suppliers","Evidence"],chosen.map(({record:r,origin})=>{
   const details=node("div");if(r.budget!=null)add(details,"p",[r.budget,r.currency??"Currency unavailable",r.budgetBasis??"Basis unavailable"].join(" · "));
   for(const o of Array.isArray(r.observations)?r.observations:[])if(Number.isFinite(o.value))add(details,"p",[label(o.metric),o.value,o.unit,o.basis].map(text).join(" · "));
   if(!details.childNodes.length)add(details,"p","Unavailable");
   const suppliers=node("div");for(const c of [...(Array.isArray(r.contractors)?r.contractors:[]),...(Array.isArray(r.equipmentSuppliers)?r.equipmentSuppliers:[]),...(Array.isArray(r.suppliers)?r.suppliers:[])]){if(!c||typeof c!=="object")continue;const line=add(suppliers,"p",text(c.name||c.supplier)+" — "+text(c.role));if(c.source){line.append(document.createTextNode(" · "),link(c.source,"Evidence"));}}
   if(!suppliers.childNodes.length)add(suppliers,"p","Unavailable");
   const title=r.name||(r.id==="project:NO:nykirke-barkaker"?"Nykirke–Barkåker":r.id);
   const dates=[r.eventDate&&"Event: "+r.eventDate,r.disclosed&&"Disclosed: "+r.disclosed,r.completionTarget&&"Completion target: "+r.completionTarget,r.commissioningTarget&&"Commissioning target: "+r.commissioningTarget].filter(Boolean);
   return [title+" · "+origin,r.buyer||r.entityId,label(r.stage),dates.join(" · ")||"Unavailable",details,suppliers,link(r.source,"Original evidence")];
  }));
 }
 pick=select(filters,"Reported stage",[["all","All stages"],...stages.map(v=>[v,v])],draw);
 const field=add(filters,"label");add(field,"span","Search projects");query=add(field,"input");query.type="search";query.addEventListener("input",draw);draw();
}
function geography(parent,versions){
 const section=add(parent,"section",undefined,"sr-geo");
 add(section,"h3","Geographic project overview");
 const points=geoPoints(state.geo,versions),layout=coordinateLayout(points);
 const count=new Set(versions.map(v=>v.record.id)).size;
 add(section,"p",points.length+" / "+count+" project IDs with eligible coordinate records in this review selection.","nk-source");
 if(!layout.length){empty(section,"Coordinate plot unavailable. No eligible, plottable source-linked coordinates in this selection. Use the project register below.");return;}
 add(section,"p","Relative geographic coordinate plot, north up. No basemap or route geometry; municipality and route references are not exact facility locations.","sr-meta");
 const ns="http://www.w3.org/2000/svg",svg=document.createElementNS(ns,"svg");svg.setAttribute("viewBox","0 0 720 400");svg.setAttribute("role","img");svg.setAttribute("aria-label","Relative project coordinate positions; full coordinates and sources follow in a table");svg.classList.add("sr-coordinate-plot");
 const grid=document.createElementNS(ns,"path");grid.setAttribute("d","M40 200H680 M360 40V360");grid.setAttribute("class","sr-geo-grid");svg.append(grid);
 layout.forEach((p,i)=>{const g=document.createElementNS(ns,"g"),circle=document.createElementNS(ns,"circle"),title=document.createElementNS(ns,"title"),number=document.createElementNS(ns,"text");circle.setAttribute("cx",p.x);circle.setAttribute("cy",p.y);circle.setAttribute("r","13");circle.setAttribute("class","sr-geo-dot");title.textContent=p.label+" — "+p.precision;number.setAttribute("x",p.x);number.setAttribute("y",p.y+4);number.setAttribute("text-anchor","middle");number.setAttribute("class","sr-geo-number");number.textContent=String(i+1);g.append(title,circle,number);svg.append(g);});
 section.append(svg);
 table(section,["Project","Precision","Latitude","Longitude","Observed","Evidence"],layout.map((p,i)=>[(i+1)+". "+p.label,label(p.precision),p.lat,p.lon,p.observedOn,link(p.source,"Coordinate evidence")]));
}
function investment(parent,versions){
 const section=add(parent,"section",undefined,"sr-investment");add(section,"h3","Capital investment evidence");
 const rows=budgetVersions(versions);
 add(section,"p","Individual reported budget observations only. Different cost bases and source versions are not added together or interpreted as actual spending.","sr-meta");
 table(section,["Project / version","Reported amount","Currency / unit","Cost basis","Disclosed","Evidence"],rows.map(r=>[r.name+" · "+r.origin,r.value.toLocaleString("en-GB",{maximumFractionDigits:3}),r.unit,r.basis,r.date,link(r.source,"Original evidence")]));
}
function commercialCompany(name,id){
 if(!id)return node("span",name+" · no verified listing link");
 const a=node("a",name+" ("+id+")");a.href=companyUrl(id);return a;
}
function projectContracts(parent,versions){
 const section=add(parent,"section",undefined,"sr-investment");add(section,"h3","Project contractor and equipment evidence");
 const rows=projectCommercialEvidence(versions);
 add(section,"p",rows.length+" distinct project-role-source records. These are reported relationships, not a total of awarded contracts. Contract amounts are unavailable in this register.","nk-source");
 table(section,["Project","Reported category","Company / organization","Evidence role","Retained versions","Source"],rows.map(r=>[r.projectName,r.kind,commercialCompany(r.name,r.listingId),r.role,r.origins.join(", "),link(r.source,"Original evidence")]));
}
function commercialResearch(medicine){
 const section=panel("Commercial relationships and research findings","Reported relationships retain the original role description. Joint ventures, installation updates, financing and supply agreements are not interchangeable with awarded contracts.");
 const rows=relationshipEvidence(medicine),filters=add(section,"div",undefined,"sr-controls"),output=add(section,"div");
 const field=add(filters,"label");add(field,"span","Search reported relationships");const q=add(field,"input");q.type="search";
 function draw(){
  output.replaceChildren();const term=q.value.trim().toLowerCase(),visible=rows.filter(r=>[r.party,r.counterparty,r.role].some(x=>x.toLowerCase().includes(term)));
  add(output,"p",visible.length+" of "+rows.length+" reported relationship records · no disclosed contract amounts in this view.","nk-source");
  table(output,["Reported party","Counterparty","Reported relationship","Source"],visible.map(r=>[commercialCompany(r.party,r.listingId),r.counterparty,r.role,link(r.source,"Evidence")]));
 }
 q.addEventListener("input",draw);draw();
 const candidates=candidateEvidence(medicine);
 add(section,"h3","Company admission candidates");
 add(section,"p","Candidates remain in review. No listing admission, inferred parent-company mapping or supplier status is created here.","sr-meta");
 table(section,["Candidate","Identity / review status","Source"],candidates.map(r=>[r.name,r.status,link(r.source,"Evidence")]));
 add(section,"h3","Research findings and counter-evidence");
 add(section,"p","Held research observations, not investment recommendations. Evidence links are retained; independent verification and publication approval remain outstanding.","sr-meta");
 const findings=findingEvidence(medicine);
 if(!findings.length)empty(section,"No eligible findings loaded.");
 const grid=add(section,"div",undefined,"sr-grid");
 for(const f of findings){
  const card=add(grid,"article",undefined,"nk-card");add(card,"h4",f.name);add(card,"p",f.finding);add(card,"p","Counter-evidence: "+f.counterEvidence,"sr-meta");
  const sources=add(card,"div",undefined,"sr-jump");f.sources.forEach((url,i)=>sources.append(link(url,"Evidence "+(i+1))));
 }
}
const existing=listingIds;
function companies(rows,kind){const s=panel("Company research","Only exact existing listing IDs link to the common company workspace. Candidate admissions remain held. No issuer-specific page or implied supplier relationship.");
 const items=kind==="medicine"?rows.length?rows.map(c=>c.name):Object.keys(existing).concat("Pentixapharm Holding AG"):["Stadler Rail","Bane NOR SF"];
 table(s,["Company","Shared research interface"],items.map(name=>{const id=existingListing(name);if(!id)return [name,"Candidate — identity/admission review required"];const a=node("a","Open common company workspace ("+id+")");a.href=companyUrl(id);return [name,a];}));
}
function evidenceLinks(urls){const div=node("div");urls.forEach((url,i)=>{if(i)div.append(document.createTextNode(" · "));div.append(link(url,"Evidence "+(i+1)));});return div;}
function procurementReview(){const section=panel("Procurement and construction pipeline","Source-reported milestones, not verified revenue. Estimates, signed contracts, reference costs and VAT treatments are not summed.");const rows=roadProcurement([state.roadNO,state.roadEU]),controls=add(section,"div",undefined,"sr-controls"),output=add(section,"div");let country,status;const opts=(values,all)=>[["all",all],...[...new Set(values.filter(Boolean))].sort().map(v=>[v,v])];function draw(){output.replaceChildren();const shown=rows.filter(r=>(country.value==="all"||r.country===country.value)&&(status.value==="all"||r.status===status.value));add(output,"p",shown.length+" of "+rows.length+" procurement records · research only.","nk-source");table(output,["Project / country","Buyer","Reported contractor","Status / date","Amount / classification / VAT","Completion target","Source"],shown.map(r=>[r.project+" · "+text(r.country),r.buyer,Array.isArray(r.contractor)?r.contractor.join("; "):r.contractor,label(r.status)+" · "+text(r.date),r.amount&&Number.isFinite(r.amount.value)?[r.amount.value.toLocaleString("en-GB"),r.amount.currency,r.amount.classification,r.amount.precision,r.amount.vat].map(text).join(" · "):"Unavailable",r.completion,evidenceLinks(r.sources)]));}country=select(controls,"Procurement market",opts(rows.map(r=>r.country),"All markets"),draw);status=select(controls,"Procurement status",opts(rows.map(r=>r.status),"All statuses"),draw);draw();}
function overlayReview(d){const m=medicineOverlay(d);const section=panel("Expanded medicine research","Historical and reported references only. Current price eligibility remains zero. Separate annual cost context, proposed prices and tariff classifications.");const controls=add(section,"div",undefined,"sr-controls"),output=add(section,"div");let market,type;const opts=(values,all)=>[["all",all],...[...new Set(values.filter(Boolean))].sort().map(v=>[v,v])];function draw(){output.replaceChildren();const visible=m.prices.filter(r=>(market.value==="all"||r.market===market.value)&&(type.value==="all"||r.priceType===type.value));table(output,["Product / strength","Market / package","Price classification","Historical reference","Effective period / date basis","Reimbursement context","Source"],visible.map(r=>[r.product+" · "+text(r.strength),r.market+" · "+text(r.pack),r.priceType,r.amount+" "+r.currency+" — not current",[r.effectiveFrom,r.effectiveTo,r.referenceDate,r.dateBasis].filter(Boolean).join(" · ")||"Unavailable",r.reimbursementStatus,link(r.source,"Evidence")]));}market=select(controls,"Historical reference market",opts(m.prices.map(r=>r.market),"All markets"),draw);type=select(controls,"Historical price classification",opts(m.prices.map(r=>r.priceType),"All types"),draw);draw();add(section,"h3","Annual treatment cost references — not package prices");table(section,["Product","Market","Annual cost reference","Date / context","Source"],m.annual.map(r=>[r.product+" · "+text(r.strength),r.market,r.amount+" "+r.currency,r.referenceDate+" · "+text(r.reimbursementStatus),link(r.source,"Evidence")]));add(section,"h3","Reimbursement events");table(section,["Product","Market","Decision","Effective from","Status","Source"],m.reimbursement.map(r=>[r.product,r.market,r.decisionDate,r.effectiveFrom,r.status,link(r.source,"Evidence")]));add(section,"h3","Expanded hospital and proton centre project register");table(section,["Project","Buyer","Stage","Budget / currency / basis","Delivery / commissioning target","Source"],m.projects.map(r=>[r.name||r.id,r.buyer,r.stage,r.budget==null?"Unavailable":[r.budget,r.currency,r.budgetBasis].map(text).join(" · "),[r.completionTarget,r.commissioningTarget].filter(Boolean).join(" · ")||"Unavailable",link(r.source,"Evidence")]));add(section,"h3","Equipment procurement");table(section,["Buyer","Supplier","Scope","Stage","Reported amount / tax basis","Delivery","Source"],m.procurements.map(r=>[r.buyer,r.supplier,r.scope,r.stage,r.amount==null?"Unavailable":[r.amount,r.currency,r.taxBasis].map(text).join(" · "),r.deliveryDate,link(r.source,"Evidence")]));add(section,"h3","Issuer milestones — supplementary source versions");table(section,["Company","Event","Disclosed","Event date","Limitation","Source"],m.events.map(r=>[r.company,r.event,r.disclosed,r.eventDate,r.limitation,link(r.source,"Evidence")]));}
function medicine(){
 const d=state.medicine;projects(projectVersions(state.index,d,"medicine"),"medicine");
 const s=panel("Medicine pricing and historical evidence","Local review of cached package references only. A retrieval date is not an effective price date. No current-price, affordability or purchasing recommendation.");
 const refs=priceReferences(d);const eligible=refs.filter(r=>r.currentPriceEligible).length;
 add(s,"p","Current prices eligible for display: "+eligible+". Historical effective-date series unavailable.","sr-warning");
 const controls=add(s,"div",undefined,"sr-controls");let prod,market,type,strength;const output=add(s,"div");const vals=k=>[...new Set(refs.map(({row,q})=>text(k==="type"?q.type:row[k])))].sort();
 function draw(){output.replaceChildren();const filtered=refs.filter(({row,q})=>(prod.value==="all"||text(row.product)===prod.value)&&(market.value==="all"||text(row.market)===market.value)&&(type.value==="all"||text(q.type)===type.value)&&(strength.value==="all"||text(row.strength)===strength.value));table(output,["Product / ingredient","Strength / form / package","Market","Price type","Cached amount / currency","Effective date","Retrieved date","Reimbursement listing","Source"],filtered.map(({row,q})=>[text(row.product)+" / "+text(row.ingredient),[row.strength,row.form,row.pack].map(text).join(" · "),row.market,label(q.type),text(q.amount)+" "+text(row.currency)+" — research only",row.priceEffectiveDate||"Undated — not current",row.observedOn,row.reimbursementListed===true?"Listed":row.reimbursementListed===false?"Not listed in reference":"Unavailable",link(row.source,"Regulator reference")]));}
 prod=select(controls,"Product",[["all","All products"],...vals("product").map(v=>[v,v])],draw);market=select(controls,"Market",[["all","All markets"],...vals("market").map(v=>[v,v])],draw);type=select(controls,"Price type",[["all","All types"],...vals("type").map(v=>[v,v])],draw);strength=select(controls,"Strength",[["all","All strengths"],...vals("strength").map(v=>[v,v])],draw);draw();
 const timeline=panel("Clinical trials and regulatory milestones","A registration or regulatory event is not proof of clinical efficacy. Trial leads without verified status or results remain incomplete.");
 table(timeline,["Event date","Intervention / sponsor","Jurisdiction","Event","Evidence"],array(d,"milestones").sort((a,b)=>text(a.eventDate).localeCompare(text(b.eventDate))).map(r=>[r.eventDate,text(r.intervention)+" / "+text(r.sponsor),r.jurisdiction,r.event,link(r.source,"Regulator evidence")]));
 table(timeline,["Trial ID","Name","Intervention","Status","Results","Evidence"],array(d,"trials").map(r=>[r.id,r.name,r.intervention,r.status,r.results??"Not verified",link(r.source,"Registry lead")]));
 overlayReview(state.medicineOverlay);
 commercialResearch(d);
 const shortage=panel("Manufacturing and medicine shortages","Reported potential supply problems are not verified actual shortages or facility-level inventories.");
 table(shortage,["Market","Year","Reported metric","Value","Source"],array(d,"shortages").map(r=>[r.market,r.year,r.metric,r.value,link(r.source,"Regulator evidence")]));
 companies(array(d,"companies"),"medicine");
}
function road(){transport();procurementReview();projects(projectVersions(state.index,null,"road"),"road");const s=panel("Maintenance, procurement and equipment","Separate maintenance budgets from capital investment and awarded contracts from candidate suppliers. Rolling stock, signaling, bridges and tunnels require source-qualified project and procurement records.");empty(s,"Detailed awards, equipment orders and verified facility coordinates are not yet available in this review input.");companies([],"road");}
function render(){host.replaceChildren();if(mode==="road")road();else medicine();const s=panel("Coverage and limitations","No held dataset is included in a public manifest. Source rights, effective dates, independently retained bytes and row-level projection approval remain release gates.");add(s,"p","Inputs loaded: "+(Object.keys(state).filter(k=>state[k]).join(", ")||"none")+". No automatic source activation.","nk-source");}
let request=0;
$("input").addEventListener("change",async e=>{if(!localReview)return;const id=++request,files=[...e.target.files];try{const next={road:null,medicine:null,index:null,geo:null,roadNO:null,roadEU:null,medicineOverlay:null};for(const file of files){if(file.size>10_000_000)throw Error("Review file exceeds size limit");const d=JSON.parse(await file.text());const kind=parseInput(d);if(next[kind])throw Error("Duplicate dataset type");next[kind]=d;}if(id!==request)return;Object.assign(state,next);$("status").textContent="Local review inputs loaded. Values remain held from publication.";render();}catch(err){if(id!==request)return;Object.assign(state,{road:null,medicine:null,index:null,geo:null,roadNO:null,roadEU:null,medicineOverlay:null});$("status").textContent="Input rejected: invalid or incompatible research file. No data retained.";render();}});
$("clear").addEventListener("click",()=>{++request;Object.assign(state,{road:null,medicine:null,index:null,geo:null,roadNO:null,roadEU:null,medicineOverlay:null});$("input").value="";$("status").textContent="Review data cleared. All held observations unavailable.";render();});render();

mountConsolidated(host,mode,localReview);
