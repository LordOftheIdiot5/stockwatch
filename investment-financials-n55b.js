/* N55b: comparable reported fiscal-year facts, no price or valuation inference. */
(()=>{"use strict";
const companies=[
["GE Vernova","0001996810","XNYS:GEV"],["Eaton","0001551182","grid:XNYS:ETN"],["Hubbell","0000048898","grid:XNYS:HUBB"],["Quanta Services","0001050915","grid:XNYS:PWR"],["Powell Industries","0000080420","grid:XNAS:POWL"],["Vertiv","0001674101","grid:XNYS:VRT"]];
const tags={revenue:"RevenueFromContractWithCustomerExcludingAssessedTax",operatingIncome:"OperatingIncomeLoss",netIncome:"NetIncomeLoss",cashFlow:"NetCashProvidedByUsedInOperatingActivities",capex:"PaymentsToAcquirePropertyPlantAndEquipment",cash:"CashAndCashEquivalentsAtCarryingValue",equity:"StockholdersEquity"};
const day=86400000,validDate=s=>typeof s==="string"&&/^\d{4}-\d{2}-\d{2}$/.test(s)&&Number.isFinite(Date.parse(s))&&new Date(s).toISOString().slice(0,10)===s;
function annual(x){return validDate(x.start)&&validDate(x.end)&&[350,380].every((v,i)=>i?(Date.parse(x.end)-Date.parse(x.start))/day<=v:(Date.parse(x.end)-Date.parse(x.start))/day>=v)}
function selectFacts(d,cik,asof=new Date().toISOString().slice(0,10)){
 if(d.cik!==cik||d.taxonomy!=="us-gaap"||!d.records||typeof d.records!=="object")throw Error("issuer facts");
 const facts=Object.values(d.records).filter(x=>x&&x.unit==="USD"&&x.form==="10-K"&&validDate(x.end)&&validDate(x.filed)&&x.end<=x.filed&&x.filed<=asof&&Number.isFinite(x.value)&&typeof x.accession==="string"&&/^\d{10}-\d{2}-\d{6}$/.test(x.accession)&&typeof x.sourceUrl==="string"&&x.sourceUrl==="https://www.sec.gov/Archives/edgar/data/"+String(Number(cik))+"/"+x.accession.replace(/-/g,"")+"/"+x.accession+"-index.htm");
 const candidates=facts.filter(x=>x.tag===tags.revenue&&annual(x)&&x.value>0).sort((a,b)=>b.end.localeCompare(a.end)||b.filed.localeCompare(a.filed)||b.accession.localeCompare(a.accession));
 if(!candidates.length)throw Error("no eligible annual revenue");
 const rev=candidates[0],same=facts.filter(x=>x.end===rev.end&&x.accession===rev.accession&&x.filed===rev.filed);
 const pick=(tag,instant=false)=>{const a=same.filter(x=>x.tag===tag&&(instant?!x.start:x.start===rev.start));const unique=[...new Set(a.map(x=>x.value))];return unique.length===1?unique[0]:null};
 if(pick(tags.revenue)!==rev.value)throw Error("ambiguous annual revenue");
 const v={};for(const [k,t] of Object.entries(tags))v[k]=pick(t,k==="cash"||k==="equity");
 const prev=facts.filter(x=>x.tag===tags.revenue&&annual(x)&&x.accession===rev.accession&&x.filed===rev.filed&&x.value>0&&(Date.parse(rev.end)-Date.parse(x.end))/day>=350&&(Date.parse(rev.end)-Date.parse(x.end))/day<=380);
 const pv=[...new Set(prev.map(x=>x.value))];const prior=pv.length===1&&new Set(prev.map(x=>x.start+"|"+x.end)).size===1?pv[0]:null;
 return {periodStart:rev.start,periodEnd:rev.end,filed:rev.filed,source:rev.sourceUrl,...v,revenueGrowth:prior===null?null:100*(v.revenue/prior-1),operatingMargin:v.operatingIncome===null?null:100*v.operatingIncome/v.revenue,freeCashFlow:v.cashFlow===null||v.capex===null||v.capex<0?null:v.cashFlow-v.capex};
}
if(typeof module!=="undefined"&&module.exports){module.exports={selectFacts,companies};return}
const host=document.getElementById("n55-financial-rows"),status=document.getElementById("n55-financial-status");if(!host||!status)return;
const el=(tag,value)=>{const e=document.createElement(tag);e.textContent=value;return e};
const money=v=>v===null?"Unavailable":new Intl.NumberFormat("en-US",{style:"currency",currency:"USD",notation:"compact",maximumFractionDigits:2}).format(v);
const percent=v=>v===null?"Unavailable":v.toFixed(1)+"%";
async function load(){
 let idx;try{const res=await fetch("data/sec-companyfacts/index.json");if(!res.ok)throw Error("index");idx=await res.json()}catch{status.textContent="SEC facts index unavailable. No values inferred.";return}
 const results=await Promise.all(companies.map(async([name,cik,id])=>{try{const meta=idx.issuers[cik];if(!meta||meta.status!=="ok"||!meta.listingIds.includes(id)||meta.path!=="data/sec-companyfacts/"+cik+".json")throw Error("identity");const r=await fetch(meta.path);if(!r.ok)throw Error("source");return {name,...selectFacts(await r.json(),cik)}}catch{return {name,unavailable:true}}}));
 let count=0;host.replaceChildren();
 for(const x of results){const tr=el("tr","");tr.append(el("th",x.name));if(x.unavailable){const td=el("td","Source unavailable");td.colSpan=7;tr.append(td)}else{count++;for(const v of [x.periodEnd,money(x.revenue),percent(x.revenueGrowth),percent(x.operatingMargin),money(x.netIncome),money(x.freeCashFlow)])tr.append(el("td",v));const td=el("td",""),a=el("a",x.filed+" ↗");a.href=x.source;td.append(a);tr.append(td)}host.append(tr)}
 status.textContent=count+" of "+companies.length+" issuers with validated annual revenue. Missing metrics are not estimated; all figures use the same annual filing and fiscal period for each issuer.";
}
load();
})();
