/* N101b: on-demand exact-issuer financial histories. */
((factory)=>{if(typeof module!=="undefined"&&module.exports)module.exports=factory();else window.NordlFinancialHistory=factory()})(()=>{
"use strict";
const tags={revenue:["RevenueFromContractWithCustomerExcludingAssessedTax","Revenues","SalesRevenueNet"],income:["NetIncomeLoss"],operating:["OperatingIncomeLoss"],cashFlow:["NetCashProvidedByUsedInOperatingActivities"],capex:["PaymentsToAcquirePropertyPlantAndEquipment"]};
const date=s=>typeof s==="string"&&/^\d{4}-\d{2}-\d{2}$/.test(s)&&Number.isFinite(Date.parse(s))&&new Date(s).toISOString().slice(0,10)===s;
const source=(cik,acc)=>"https://www.sec.gov/Archives/edgar/data/"+String(Number(cik))+"/"+acc.replaceAll("-","")+"/"+acc+"-index.htm";
function history(doc,cik,asOf,kind){
 if(!/^\d{10}$/.test(cik)||doc.cik!==cik||doc.taxonomy!=="us-gaap"||!doc.records||typeof doc.records!=="object"||!date(asOf)||!["annual","quarter"].includes(kind))throw Error("identity or period");
 const facts=Object.values(doc.records);if(facts.length>10000)throw Error("bound");
 const groups=new Map();
 for(const x of facts){
  if(!x||x.unit!=="USD"||!["10-K","10-Q"].includes(x.form)||!date(x.start)||!date(x.end)||!date(x.filed)||x.end>x.filed||x.filed>asOf||!Number.isFinite(x.value)||!/^\d{10}-\d{2}-\d{6}$/.test(x.accession)||x.sourceUrl!==source(cik,x.accession)||!Object.values(tags).flat().includes(x.tag))continue;
  const days=(Date.parse(x.end)-Date.parse(x.start))/86400000+1;
  if(kind==="annual"?(x.form!=="10-K"||days<350||days>380):(days<75||days>105))continue;
  const key=JSON.stringify([x.start,x.end,x.filed,x.accession]);if(!groups.has(key))groups.set(key,[]);groups.get(key).push(x);
 }
 const periods=new Map();
 for(const xs of groups.values()){
  const x=xs[0],key=x.start+"|"+x.end,old=periods.get(key);
  if(!old||x.filed>old[0].filed||x.filed===old[0].filed&&x.accession>old[0].accession)periods.set(key,xs);
 }
 return [...periods.values()].map(xs=>{
  const x=xs[0],get=names=>{const v=[...new Set(xs.filter(f=>names.includes(f.tag)).map(f=>f.value))];return {value:v.length===1?v[0]:null,conflict:v.length>1}};
  const rev=get(tags.revenue),op=get(tags.operating).value,cf=get(tags.cashFlow).value,cap=get(tags.capex).value;
  return {start:x.start,end:x.end,filed:x.filed,source:x.sourceUrl,revenue:rev.value,revenueConflict:rev.conflict,netIncome:get(tags.income).value,operatingIncome:op,margin:rev.value>0&&op!==null?100*op/rev.value:null,freeCashFlow:cf!==null&&cap!==null&&cap>=0?cf-cap:null};
 }).sort((a,b)=>b.end.localeCompare(a.end)||b.start.localeCompare(a.start));
}
const el=(tag,t)=>{const e=document.createElement(tag);if(t!==undefined)e.textContent=t;return e};
function mount(host,meta){
 const details=el("details"),summary=el("summary","Open financial history");details.className="n101-history";details.append(summary);host.append(details);
 let started=false;
 details.addEventListener("toggle",async()=>{if(!details.open||started)return;started=true;const status=el("p","Loading source filings…");details.append(status);
 try{
  if(!/^\d{10}$/.test(meta.cik)||meta.path!=="data/sec-companyfacts/"+meta.cik+".json")throw Error("identity");
  const res=await fetch(meta.path,{credentials:"same-origin",cache:"no-cache"});if(!res.ok)throw Error("source");const doc=await res.json();
  if(Object.keys(doc.records||{}).length!==meta.records)throw Error("source count");
  const asOf=new Date().toISOString().slice(0,10),label=el("label","Reporting period "),select=el("select");for(const [v,t] of [["annual","Annual"],["quarter","Direct quarterly"]]){const o=el("option",t);o.value=v;select.append(o)}label.append(select);details.append(label);
  const wrap=el("div");wrap.className="rs-tablewrap";wrap.tabIndex=0;wrap.setAttribute("role","region");wrap.setAttribute("aria-label","Reported financial history");details.append(wrap);
  const money=n=>n===null?"Unavailable":new Intl.NumberFormat("en-US",{maximumFractionDigits:2}).format(n/1e6);
  function draw(){const rows=history(doc,meta.cik,asOf,select.value);status.textContent=rows.length+" reported period candidates · USD million except margin · latest filing vintage per exact period. No estimated quarters or valuation. Conflicting revenue concepts are withheld.";
   const table=el("table"),head=el("thead"),tr=el("tr");for(const t of ["Period start","Period end","Revenue","Net income","Operating margin","Free cash flow","Filed / source"]){const th=el("th",t);th.scope="col";tr.append(th)}head.append(tr);table.append(head);const body=el("tbody");
   for(const r of rows){const tr=el("tr");for(const t of [r.start,r.end,r.revenueConflict?"Review conflict":money(r.revenue),money(r.netIncome),r.margin===null?"Unavailable":r.margin.toFixed(1)+"%",money(r.freeCashFlow)])tr.append(el("td",t));const td=el("td"),a=el("a",r.filed+" ↗");a.href=r.source;td.append(a);tr.append(td);body.append(tr)}table.append(body);wrap.replaceChildren(table);
  }select.addEventListener("change",draw);draw();
 }catch{status.textContent="Financial history unavailable or source validation failed; no replacement values shown.";}
 });
}
return {history,mount};
});
