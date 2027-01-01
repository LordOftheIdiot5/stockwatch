/* N101b: on-demand exact-issuer financial histories. */
((factory)=>{if(typeof module!=="undefined"&&module.exports)module.exports=factory();else window.NordlFinancialHistory=factory()})(()=>{
"use strict";
const tags={revenue:["RevenueFromContractWithCustomerExcludingAssessedTax","Revenues","SalesRevenueNet"],income:["NetIncomeLoss"],operating:["OperatingIncomeLoss"],cashFlow:["NetCashProvidedByUsedInOperatingActivities"],capex:["PaymentsToAcquirePropertyPlantAndEquipment"]};
const date=s=>typeof s==="string"&&/^\d{4}-\d{2}-\d{2}$/.test(s)&&Number.isFinite(Date.parse(s))&&new Date(s).toISOString().slice(0,10)===s;
const source=(cik,acc)=>"https://www.sec.gov/Archives/edgar/data/"+String(Number(cik))+"/"+acc.replaceAll("-","")+"/"+acc+"-index.htm";
function history(doc,cik,asOf,kind){
 if(!/^\d{10}$/.test(cik)||doc.cik!==cik||doc.taxonomy!=="us-gaap"||!doc.records||typeof doc.records!=="object"||!date(asOf)||!["annual","quarter"].includes(kind))throw Error("identity or period");
 const facts=Object.values(doc.records);if(facts.length>10000)throw Error("bound");
 const groups=new Map(),balances=new Map();
 const instantTags=["Assets","Liabilities","StockholdersEquity","CashAndCashEquivalentsAtCarryingValue"];
 const filingKey=x=>JSON.stringify([x.end,x.filed,x.accession,x.form]);
 for(const x of facts){
  if(!x||!["10-K","10-Q"].includes(x.form)||!date(x.end)||!date(x.filed)||x.end>x.filed||x.filed>asOf||!Number.isFinite(x.value)||typeof x.accession!=="string"||!/^\d{10}-\d{2}-\d{6}$/.test(x.accession)||x.sourceUrl!==source(cik,x.accession))continue;
  if(x.start==null&&x.unit==="USD"&&instantTags.includes(x.tag)){
   const key=filingKey(x);
   if(!balances.has(key))balances.set(key,[]);
   balances.get(key).push(x);
   continue;
  }
  if(!date(x.start))continue;
  if(x.tag==="EarningsPerShareDiluted"?x.unit!=="USD/shares":x.unit!=="USD"||!Object.values(tags).flat().includes(x.tag))continue;
  const days=(Date.parse(x.end)-Date.parse(x.start))/86400000+1;
  if(kind==="annual"?(x.form!=="10-K"||days<350||days>380):(days<75||days>105))continue;
  const key=JSON.stringify([x.start,x.end,x.filed,x.accession,x.form]);if(!groups.has(key))groups.set(key,[]);groups.get(key).push(x);
 }
 const periods=new Map();
 for(const xs of groups.values()){
  const x=xs[0],key=x.start+"|"+x.end,old=periods.get(key);
  if(!old||x.filed>old[0].filed||x.filed===old[0].filed&&x.accession>old[0].accession)periods.set(key,xs);
 }
 return [...periods.values()].map(xs=>{
  const x=xs[0],get=(names,rows=xs)=>{const v=[...new Set(rows.filter(f=>names.includes(f.tag)).map(f=>f.value))];return {value:v.length===1?v[0]:null,conflict:v.length>1}};
  const rev=get(tags.revenue),op=get(tags.operating).value,cf=get(tags.cashFlow).value,cap=get(tags.capex).value;
  const instant=balances.get(filingKey(x))||[];
  const balance=Object.fromEntries(instantTags.map(tag=>[tag,get([tag],instant).value]));
  return {start:x.start,end:x.end,filed:x.filed,source:x.sourceUrl,dilutedEps:get(["EarningsPerShareDiluted"]).value,balance,revenue:rev.value,revenueConflict:rev.conflict,netIncome:get(tags.income).value,operatingIncome:op,margin:rev.value>0&&op!==null?100*op/rev.value:null,freeCashFlow:cf!==null&&cap!==null&&cap>=0?cf-cap:null};
 }).sort((a,b)=>b.end.localeCompare(a.end)||b.start.localeCompare(a.start));
}
const el=(tag,t)=>{const e=document.createElement(tag);if(t!==undefined)e.textContent=t;return e};
// Match an exact listing or an explicit directory member. Names and ticker suffixes are insufficient.
function resolveIssuer(index,issuer,id,annual=[],now=Date.now()){
 if(index?.schemaVersion!==1||!index.issuers||Array.isArray(index.issuers)||
    issuer?.kind!=="listed"||!Array.isArray(issuer.listingIds)||!issuer.listingIds.includes(id))return null;
 const matches=k=>typeof k==="string"&&k.length>0&&(k===id||(issuer.listingIds.length===1&&Array.isArray(issuer.members)&&issuer.members.includes("listing:"+k)));
 const rows=Object.entries(index.issuers).filter(([,v])=>Array.isArray(v?.listingIds)&&v.listingIds.some(matches));
 if(rows.length!==1)return null;
 const [cik,row]=rows[0];
 if(!/^\d{10}$/.test(cik)||row.path!=="data/sec-companyfacts/"+cik+".json"||row.status!=="ok"||
    !Number.isSafeInteger(row.records)||row.records<1||row.records>10000||
    !/^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}Z$/.test(row.lastSuccess)||
    !date(row.lastSuccess.slice(0,10))||!(Date.parse(row.lastSuccess)<=now)||
    !Array.isArray(annual)||annual.some(f=>Array.isArray(f?.listingIds)&&f.listingIds.some(matches)&&f.issuerCik!==cik))return null;
 return {cik,path:row.path,records:row.records,lastSuccess:row.lastSuccess};
}
function mount(host,meta){
 const details=el("details"),summary=el("summary","Open financial history");details.className="n101-history";details.append(summary);host.append(details);
 let started=false;
 details.addEventListener("toggle",async()=>{if(!details.open||started)return;started=true;const status=el("p","Loading source filings…");status.setAttribute("role","status");details.append(status);
 try{
  if(!/^\d{10}$/.test(meta.cik)||meta.path!=="data/sec-companyfacts/"+meta.cik+".json")throw Error("identity");
  const res=await fetch(meta.path,{credentials:"same-origin",cache:"no-cache"});if(!res.ok)throw Error("source");const doc=await res.json();
  if((meta.lastSuccess&&doc.lastSuccess!==meta.lastSuccess)||Object.keys(doc.records||{}).length!==meta.records)throw Error("source count");
  const asOf=meta.lastSuccess?.slice(0,10)||new Date().toISOString().slice(0,10),label=el("label","Reporting period "),select=el("select");for(const [v,t] of [["annual","Annual"],["quarter","Direct quarterly"]]){const o=el("option",t);o.value=v;select.append(o)}label.append(select);
  const wrap=el("div");wrap.className="rs-tablewrap";wrap.tabIndex=0;wrap.setAttribute("role","region");wrap.setAttribute("aria-label","Reported financial history");
  const money=n=>n===null?"Unavailable":new Intl.NumberFormat("en-US",{maximumFractionDigits:2}).format(n/1e6);
  function draw(){const rows=history(doc,meta.cik,asOf,select.value);status.textContent="As of "+asOf+" · "+rows.length+" reported period candidates · USD millions except margin and diluted EPS (USD per share) · balances at period end. Latest original filing per period. Amendments excluded. Missing or conflicting facts are withheld. No estimated quarters or valuation.";
   const table=el("table"),head=el("thead"),tr=el("tr");for(const t of ["Period start","Period end","Revenue","Net income","Operating margin","Free cash flow","Filed / source","Diluted EPS (USD/share)","Assets","Liabilities","Equity","Cash and equivalents"]){const th=el("th",t);th.scope="col";tr.append(th)}head.append(tr);table.append(head);const body=el("tbody");
   for(const r of rows){const tr=el("tr");for(const t of [r.start,r.end,r.revenueConflict?"Review conflict":money(r.revenue),money(r.netIncome),r.margin===null?"Unavailable":r.margin.toFixed(1)+"%",money(r.freeCashFlow)])tr.append(el("td",t));const td=el("td"),a=el("a",r.filed+" ↗");a.href=r.source;td.append(a);tr.append(td);
    tr.append(el("td",r.dilutedEps===null?"Unavailable":String(r.dilutedEps)));
    for(const key of ["Assets","Liabilities","StockholdersEquity","CashAndCashEquivalentsAtCarryingValue"])tr.append(el("td",money(r.balance[key])));
    body.append(tr)}table.append(body);wrap.replaceChildren(table);
  }draw();select.addEventListener("change",draw);details.append(label,wrap);
 }catch{status.textContent="Financial history unavailable or source validation failed; no replacement values shown.";}
 });
}
return {history,mount,resolveIssuer};
});
