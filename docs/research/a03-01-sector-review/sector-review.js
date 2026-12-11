import {drawer,lineChart,companyUrl} from "../../../sw2/common-v2.js";
const $=id=>document.getElementById(id), mode=document.body.dataset.sector, host=$("content");
const localReview=location.protocol==="http:"&&["127.0.0.1","localhost","[::1]"].includes(location.hostname);
const reviewRoot="docs/research/a03-01-sector-review/";
if(localReview){
  const anchor=document.querySelector('.sw2-nav a[href="aviation-v2.html"]');
  if(anchor){
    const links=[["Road & Railroads","road-rail-v2.html","road"],["Medicine","medicine-v2.html","medicine"]];
    let previous=anchor;
    for(const [title,path,kind] of links){
      const a=document.createElement("a");a.href=reviewRoot+path;a.textContent=title;
      a.title="Local review only — not a public destination";
      if(kind===mode)a.setAttribute("aria-current","page");
      previous.after(a);previous=a;
    }
  }
}
drawer();
if(!localReview){$("input").disabled=true;$("clear").disabled=true;$("status").textContent="Review disabled outside a loopback HTTP server. No held data can be loaded.";}
const state={road:null,medicine:null,index:null};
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
 if(d?.kind==="norway_road_rail_research_pilot"&&d.schemaVersion===1&&Array.isArray(d.observations)&&d.sources&&d.observations.every(held))return "road";
 if(d?.kind==="cross_sector_research_review_index"&&held(d)&&Array.isArray(d.projects)&&Array.isArray(d.priceRows)&&d.projects.every(p=>held(p)&&Array.isArray(p.versions)&&p.versions.every(v=>held(v.record)))&&d.priceRows.every(held))return "index";
 if(held(d)&&Array.isArray(d.projects)&&Array.isArray(d.prices)&&Array.isArray(d.milestones)&&Array.isArray(d.companies)&&Array.isArray(d.trials)&&[d.projects,d.prices,d.milestones,d.companies,d.trials].every(a=>a.every(held)))return "medicine";
 throw Error("Unrecognized schema or missing research hold flag");
}
function select(parent,title,items,onChange){const l=add(parent,"label");add(l,"span",title);const s=add(l,"select");for(const [v,name] of items){const o=add(s,"option",name);o.value=v;}s.addEventListener("change",onChange);return s;}
const validPeriod=p=>typeof p==="string"&&/^\d{4}(-Q[1-4])?$/.test(p);
const periodIndex=p=>Number(p.slice(0,4))*(p.includes("Q")?4:1)+(p.includes("Q")?Number(p.at(-1))-1:0);
function groupKey(o){return JSON.stringify([o.scope,o.metric,o.unit,o.status,o.priceBasis??null,o.source,validPeriod(o.period)?o.period.includes("Q")?"quarterly":"annual":"plan interval"]);}
function transport(){
 const s=panel("Traffic, freight and investment","Each series is isolated by geography, metric, unit, status, price basis, source and frequency. Plans and proposals are not actual spending.");
 const d=state.road, rows=array(d,"observations").filter(o=>typeof o.id==="string"&&typeof o.period==="string"&&Number.isFinite(o.value)&&typeof o.unit==="string"&&typeof o.scope==="string"&&typeof o.metric==="string"&&typeof o.status==="string"&&d.sources[o.source]);if(!rows.length){empty(s,"Norwegian traffic and budget data unavailable until the local baseline is loaded.");return;}
 add(s,"p","Research snapshot: "+text(d.asOf)+" · "+rows.length+" usable observations in loaded file · no publication authorization.","nk-source");
 const g=new Map();for(const r of rows){const k=groupKey(r);if(!g.has(k))g.set(k,[]);g.get(k).push(r);}
 const options=[...g.keys()].sort((a,b)=>g.get(b).length-g.get(a).length||a.localeCompare(b));const controls=add(s,"div",undefined,"sr-controls");let series,range;const output=add(s,"div");
 function render(){output.replaceChildren();const all=g.get(series.value)||[], ordered=[...all].sort((a,b)=>a.period.localeCompare(b.period)), chronological=ordered.every(o=>validPeriod(o.period));const last=chronological?Number(ordered.at(-1).period.slice(0,4)):null;const selected=range.value==="all"||!chronological?ordered:ordered.filter(o=>Number(o.period.slice(0,4))>=last-Number(range.value)+1);
 const first=ordered[0];add(output,"p",label(first.scope)+" · "+label(first.metric)+" · "+label(first.unit)+" · "+label(first.status)+" · "+label(first.priceBasis),"nk-source");
 const dup=new Set(selected.map(o=>o.period)).size!==selected.length;
 const contiguous=chronological&&!dup&&selected.every((o,i)=>!i||periodIndex(o.period)===periodIndex(selected[i-1].period)+1);
 if(contiguous&&selected.length>=2&&first.status==="observed"){const chart=add(output,"div",undefined,"sr-chart");lineChart(chart,selected.map(o=>({date:o.period,value:o.value})),{unit:first.unit,label:label(first.metric)});}else empty(output,"Chart withheld: this selection is a plan/proposal, has a gap or duplicate, or has fewer than two comparable observed periods.");
 table(output,["Period","Value","Unit","Status","Price basis","Source"],selected.map(o=>[o.period,o.value,o.unit,label(o.status),o.priceBasis??"Not applicable",link(d.sources[o.source].url,d.sources[o.source].locator||o.source)]));
 }
 series=select(controls,"Metric and definition",options.map(k=>[k,JSON.parse(k).map(label).join(" · ")]),render);
 range=select(controls,"Historical period (calendar years)",[["all","All retained"],["1","1 year"],["3","3 years"],["5","5 years"],["10","10 years"]],render);render();
}
function projects(rows,kind){
 const s=panel(kind==="road"?"Infrastructure projects and geography":"Hospital, radiotherapy and medical infrastructure","Stage, dates and cost basis are preserved per source version. No cost totals across overlapping scopes. Map unavailable: no independently verified coordinate layer in this input.");
 const filters=add(s,"div",undefined,"sr-controls");let pick;const output=add(s,"div");const stages=[...new Set(rows.map(r=>text(r.stage)))].sort();
 function draw(){output.replaceChildren();const chosen=rows.filter(r=>pick.value==="all"||text(r.stage)===pick.value);table(output,["Project / version","Buyer","Reported stage","Date / target","Budget / basis","Documented contractors / suppliers","Source"],chosen.map(r=>[r.name||r.id,r.buyer,label(r.stage),r.disclosed||r.commissioning||r.completionTarget||"Unavailable",r.budget==null?"Unavailable":[r.budget,r.currency??"Currency unavailable",r.budgetBasis??"Basis unavailable"].join(" · "),[...(Array.isArray(r.contractors)?r.contractors:[]),...(Array.isArray(r.equipmentSuppliers)?r.equipmentSuppliers:[])].map(c=>text(c.name)+" — "+text(c.role)).join("; ")||"Unavailable",link(r.source,"Original evidence")]));}
 pick=select(filters,"Reported stage",[["all","All stages"],...stages.map(v=>[v,v])],draw);draw();
}
const existing=Object.freeze({"Eckert & Ziegler SE":"EUZ.DE","Elekta AB":"EKTA-B.ST","Ion Beam Applications SA":"IBAB.BR","Thor Medical ASA":"TRMED.OL"});
function companies(rows,kind){const s=panel("Company research","Only exact existing listing IDs link to the common company workspace. Candidate admissions remain held. No issuer-specific page or implied supplier relationship.");
 const items=kind==="medicine"?rows.length?rows.map(c=>c.name):Object.keys(existing).concat("Pentixapharm Holding AG"):["Stadler Rail"];
 table(s,["Company","Shared research interface"],items.map(name=>{const id=Object.hasOwn(existing,name)?existing[name]:null;if(!id)return [name,"Candidate — identity/admission review required"];const a=node("a","Open common company workspace ("+id+")");a.href=companyUrl(id);return [name,a];}));
}
function medicine(){
 const d=state.medicine;const p=array(d,"projects");projects(p,"medicine");
 const s=panel("Medicine pricing and historical evidence","Local review of cached package references only. A retrieval date is not an effective price date. No current-price, affordability or purchasing recommendation.");
 const prices=array(d,"prices");let eligible=0;const refs=[];for(const row of prices){for(const q of Array.isArray(row.prices)?row.prices:[]){if(!Number.isFinite(q.amount))continue;refs.push({row,q});}}
 add(s,"p","Current prices eligible for display: "+eligible+". Historical effective-date series unavailable.","sr-warning");
 const controls=add(s,"div",undefined,"sr-controls");let prod,market,type;const output=add(s,"div");const vals=k=>[...new Set(refs.map(({row,q})=>text(k==="type"?q.type:row[k])))].sort();
 function draw(){output.replaceChildren();const filtered=refs.filter(({row,q})=>(prod.value==="all"||text(row.product)===prod.value)&&(market.value==="all"||text(row.market)===market.value)&&(type.value==="all"||text(q.type)===type.value));table(output,["Product / ingredient","Strength / form / package","Market","Price type","Cached amount / currency","Effective date","Retrieved date","Source"],filtered.map(({row,q})=>[text(row.product)+" / "+text(row.ingredient),[row.strength,row.form,row.pack].map(text).join(" · "),row.market,label(q.type),text(q.amount)+" "+text(row.currency)+" — research only",row.priceEffectiveDate||"Undated — not current",row.observedOn,link(row.source,"Regulator reference")]));}
 prod=select(controls,"Product",[["all","All products"],...vals("product").map(v=>[v,v])],draw);market=select(controls,"Market",[["all","All markets"],...vals("market").map(v=>[v,v])],draw);type=select(controls,"Price type",[["all","All types"],...vals("type").map(v=>[v,v])],draw);draw();
 const timeline=panel("Clinical trials and regulatory milestones","A registration or regulatory event is not proof of clinical efficacy. Trial leads without verified status or results remain incomplete.");
 table(timeline,["Event date","Intervention / sponsor","Jurisdiction","Event","Evidence"],array(d,"milestones").sort((a,b)=>text(a.eventDate).localeCompare(text(b.eventDate))).map(r=>[r.eventDate,text(r.intervention)+" / "+text(r.sponsor),r.jurisdiction,r.event,link(r.source,"Regulator evidence")]));
 table(timeline,["Trial ID","Name","Intervention","Status","Results","Evidence"],array(d,"trials").map(r=>[r.id,r.name,r.intervention,r.status,r.results??"Not verified",link(r.source,"Registry lead")]));
 const oncology=panel("Oncology, nuclear medicine and technology","Reported suppliers and customers are not inferred from geography or product similarity.");
 table(oncology,["Supplier","Customer","Reported role","Source"],array(d,"relationships").map(r=>[r.supplier,r.customer,r.role,link(r.source,"Evidence")]));
 const shortage=panel("Manufacturing and medicine shortages","Reported potential supply problems are not verified actual shortages or facility-level inventories.");
 table(shortage,["Market","Year","Reported metric","Value","Source"],array(d,"shortages").map(r=>[r.market,r.year,r.metric,r.value,link(r.source,"Regulator evidence")]));
 companies(array(d,"companies"),"medicine");
}
function road(){transport();const records=array(state.index,"projects").flatMap(p=>p.versions.map(v=>v.record)).filter(r=>held(r)&&/nykirke-barkaker/.test(r.id));projects(records,"road");const s=panel("Maintenance, procurement and equipment","Separate maintenance budgets from capital investment and awarded contracts from candidate suppliers. Rolling stock, signaling, bridges and tunnels require source-qualified project and procurement records.");empty(s,"Detailed awards, equipment orders and verified facility coordinates are not yet available in this review input.");companies([],"road");}
function render(){host.replaceChildren();if(mode==="road")road();else medicine();const s=panel("Coverage and limitations","No held dataset is included in a public manifest. Source rights, effective dates, independently retained bytes and row-level projection approval remain release gates.");add(s,"p","Inputs loaded: "+(Object.keys(state).filter(k=>state[k]).join(", ")||"none")+". No automatic source activation.","nk-source");}
let request=0;
$("input").addEventListener("change",async e=>{if(!localReview)return;const id=++request,files=[...e.target.files];try{const next={road:null,medicine:null,index:null};for(const file of files){if(file.size>10_000_000)throw Error("Review file exceeds size limit");const d=JSON.parse(await file.text());const kind=parseInput(d);if(next[kind])throw Error("Duplicate dataset type");next[kind]=d;}if(id!==request)return;Object.assign(state,next);$("status").textContent="Local review inputs loaded. Values remain held from publication.";render();}catch(err){if(id!==request)return;Object.assign(state,{road:null,medicine:null,index:null});$("status").textContent="Input rejected: invalid or incompatible research file. No data retained.";render();}});
$("clear").addEventListener("click",()=>{++request;Object.assign(state,{road:null,medicine:null,index:null});$("input").value="";$("status").textContent="Review data cleared. All held observations unavailable.";render();});render();
