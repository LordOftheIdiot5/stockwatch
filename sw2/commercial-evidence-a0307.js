// Source-approved factual read-only renderer. No collector, provider, admission or private-source fetch.
const root=document.getElementById("historical-evidence");
const $=id=>root.querySelector("#"+id);
const el=(tag,value)=>{const n=document.createElement(tag);if(value!==undefined)n.textContent=value;return n;};
const labels={observations:"Reported observations",historical_tariffs:"Historical reimbursement tariffs",regulatory_events:"Regulatory events"};
const fields={
 observations:[["geo","Geography"],["metric","Metric"],["period","Period"],["value","Value"],["unit","Unit"],["scope","Scope"],["frequency","Frequency"],["precision","Precision"],["vintage","Source vintage"],["sourceFlag","Source flag"],["limitation","Limitation"],["comparisonEligible","Comparison eligible"]],
 historical_tariffs:[["market","Market"],["product","Product"],["ingredient","Ingredient"],["strength","Strength"],["pack","Package"],["amount","Historical amount"],["currency","Currency"],["priceType","Classification"],["effectiveFrom","Effective month from"],["effectiveTo","Effective month to"],["dateBasis","Date basis"],["currentPriceEligible","Current price eligible"]],
 regulatory_events:[["eventDate","Decision date"],["company","Applicant"],["product","Product"],["application","Application"],["kind","Decision type"],["jurisdiction","Jurisdiction"],["summary","Summary"],["commercialAvailability","Commercial availability"],["trialId","Trial ID"]]};
const value=x=>x===null||x===undefined?"Not reported":typeof x==="boolean"?(x?"Yes":"No"):String(x);
const period=(k,r)=>k==="observations"?r.period:k==="historical_tariffs"?r.effectiveFrom:r.eventDate;
function link(url,label){const u=new URL(url);if(u.protocol!=="https:"||u.username||u.password)throw Error("Unsafe source");const a=el("a",label);a.href=u.href;return a;}
function validate(d){
 if(d.schemaVersion!==1||d.approvalCommit!=="5ae1184d5186e3cd31286fb3f31e1701172373ed"||!Array.isArray(d.groups)||!Array.isArray(d.sourceReview)||!Array.isArray(d.conditions))throw Error("Invalid approval projection");
 if(d.groups.map(g=>g.kind+":"+g.rows.length).join(",")!=="observations:42,historical_tariffs:3,regulatory_events:2")throw Error("Invalid scope");
 const all=d.groups.flatMap(g=>g.rows);const sources=new Map(d.sourceReview.map(s=>[s.id,s]));
 if(new Set(all.map(r=>r.id)).size!==47||sources.size!==5||all.some(r=>!sources.has(r.sourceId)))throw Error("Unresolved evidence");
 if(d.groups[0].rows.some(r=>r.comparisonEligible!==false||!Number.isFinite(r.value)||!["medicine","road_rail"].includes(r.sector))||d.groups[1].rows.some(r=>r.currentPriceEligible!==false||!Number.isFinite(r.amount))||d.groups[2].rows.some(r=>r.commercialAvailability!==null))throw Error("Unapproved inference");
 return sources;
}
function source(s,r){const details=el("details");details.append(el("summary","Source and reuse"));const p=el("p");p.append(link(s.url,s.attribution),document.createTextNode(" · "+s.locator+" · "),link(s.policy,s.licence));details.append(p,el("p","Evidence observed: "+value(r.observedOn)));if(s.additionalEvidence){const x=el("p");x.append(link(s.additionalEvidence,"Additional regulatory identity evidence"));details.append(x);}return details;}
function table(kind,rows,sources){const wrapper=el("div");wrapper.className="sp-table";wrapper.tabIndex=0;wrapper.setAttribute("role","region");wrapper.setAttribute("aria-label",labels[kind]);const t=el("table"),head=el("thead"),hr=el("tr");for(const [,label] of fields[kind]){const th=el("th",label);th.scope="col";hr.append(th);}hr.append(el("th","Evidence"));head.append(hr);t.append(head);const body=el("tbody");for(const r of rows){const tr=el("tr");tr.dataset.recordId=r.id;for(const [key] of fields[kind])tr.append(el("td",value(r[key])));const td=el("td");td.append(source(sources.get(r.sourceId),r));tr.append(td);body.append(tr);}t.append(body);wrapper.append(t);return wrapper;}
function options(select,items){select.replaceChildren(new Option("All","all"),...items.map(([v,l])=>new Option(l,v)));}
async function main(){const res=await fetch("data/commercial-evidence-a0307.json",{cache:"no-cache",credentials:"omit"});if(!res.ok)throw Error("Unavailable");const d=await res.json(),sources=validate(d);const sector=document.body.dataset.publicSector==="road"?"road_rail":"medicine";const groups=d.groups.map(g=>({kind:g.kind,rows:g.rows.filter(r=>g.kind==="observations"?r.sector===sector:sector==="medicine")})).filter(g=>g.rows.length);
 const total=groups.reduce((n,g)=>n+g.rows.length,0);if(total!==(sector==="medicine"?40:7))throw Error("Sector scope");
 options($("cr-kind"),groups.map(g=>[g.kind,labels[g.kind]]));options($("cr-period"),[...new Set(groups.flatMap(g=>g.rows.map(r=>period(g.kind,r))))].sort().map(x=>[x,x]));
 $("cr-conditions").replaceChildren(...d.conditions.map(c=>el("p",c)));
 function draw(){const k=$("cr-kind").value,q=$("cr-search").value.trim().toLowerCase(),p=$("cr-period").value;let n=0;const sections=[];for(const g of groups){if(k!=="all"&&g.kind!==k)continue;const rows=g.rows.filter(r=>(p==="all"||period(g.kind,r)===p)&&Object.values(r).some(v=>String(v??"").toLowerCase().includes(q)));if(!rows.length)continue;n+=rows.length;const sec=el("section");sec.append(el("h3",labels[g.kind]),table(g.kind,rows,sources));sections.push(sec);} $("cr-rows").replaceChildren(...sections);if(!n)$("cr-rows").append(el("p","No matching approved records."));$("cr-count").textContent=n+" / "+total+" approved historical records";}
 for(const id of ["cr-kind","cr-period"])$(id).addEventListener("change",draw);$("cr-search").addEventListener("input",draw);draw();$("cr-status").textContent="Approved source-dated evidence · no automatic comparisons";$("cr-content").hidden=false;}
if(root)main().catch(()=>{$("cr-content").hidden=true;$("cr-status").textContent="Approved historical evidence unavailable.";});


const RAIL_METRICS=Object.freeze({total:"Total freight",domestic:"Domestic freight",cross_border_total:"Cross-border total",cross_border_dispatch:"Cross-border dispatch",cross_border_receipt:"Cross-border receipt",transit:"Transit"});
function validateRail(d){
 if(d?.schemaVersion!==1||d.approvalCommit!=="e5a2470ba09e0cb17245bfd8780e9e86823045e5"||d.groups?.length!==1||d.groups[0].kind!=="observations"||d.sourceReview?.length!==1||d.sourceReview[0].id!=="de-rail"||!Array.isArray(d.conditions))throw Error("Invalid rail approval projection");
 const rows=d.groups[0].rows,keys=new Set(),ids=new Set();
 if(!Array.isArray(rows)||rows.length!==60)throw Error("Invalid rail count");
 for(const r of rows){
  if(r.id!=="destatis:rail-freight-mass:"+r.metric+":"+r.period||r.dataset!=="destatis-rail-freight-mass"||r.seriesId!=="DE:rail-freight-mass:"+r.metric||r.geo!=="DE"||r.sector!=="road_rail"||!Object.hasOwn(RAIL_METRICS,r.metric)||!/^20(1[6-9]|2[0-5])$/.test(r.period)||r.frequency!=="annual"||r.unit!=="1000 tonnes"||r.precision!=="1000 tonnes"||r.vintage!=="2026-04"||r.sourceFlag!==null||r.comparisonEligible!==false||r.sourceId!=="de-rail"||!Number.isInteger(r.value)||r.value<0||!r.scope||!r.limitation||ids.has(r.id)||keys.has(r.metric+":"+r.period))throw Error("Unapproved rail observation");
  ids.add(r.id);keys.add(r.metric+":"+r.period);
 }
 return new Map(d.sourceReview.map(s=>[s.id,s]));
}


async function mountRail(root){
 const get=id=>root.querySelector("#gr-"+id);
 try{
  const res=await fetch("data/commercial-evidence-a0310-rail.json",{cache:"no-cache",credentials:"omit"});
  if(!res.ok)throw Error("Unavailable");
  const d=await res.json(),sources=validateRail(d),rows=d.groups[0].rows;
  options(get("metric"),Object.entries(RAIL_METRICS));options(get("period"),[...new Set(rows.map(r=>r.period))].sort().map(y=>[y,y]));
  get("conditions").replaceChildren(...d.conditions.map(c=>el("p",c)));
  function draw(){
   const metric=get("metric").value,period=get("period").value;
   const filtered=rows.filter(r=>(metric==="all"||r.metric===metric)&&(period==="all"||r.period===period));
   get("rows").replaceChildren(table("observations",filtered,sources));
   get("count").textContent=filtered.length+" / 60 approved German rail observations";
  }
  for(const id of ["metric","period"])get(id).addEventListener("change",draw);
  draw();get("status").textContent="Annual reported freight mass · not tonne-km · no automatic comparison";get("content").hidden=false;
 }catch{get("content").hidden=true;get("status").textContent="Approved German railway evidence unavailable.";}
}
const railRoot=document.getElementById("german-rail-evidence");if(railRoot)mountRail(railRoot);
