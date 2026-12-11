import {drawer,loadAll,companyUrl} from "./common-v2.js";
if(document.body.dataset.publicSector!=="aviation")drawer();
const $=id=>document.getElementById(id), mode=document.body.dataset.publicSector;
const allowed=mode==="road"?new Set(["Construction","Road & Railroads"]):mode==="aviation"?new Set(["Aviation","Aviation & air freight"]):new Set(["Pharma & medtech","Healthcare services","Medicine"]);
const node=(tag,text)=>{const e=document.createElement(tag);if(text!==undefined)e.textContent=text;return e;};
const registry=await loadAll({listing:"data/listing-coverage-v1.json",grid:"data/grid-listing-expansion-v1.json",unlisted:"data/company-registry-unlisted-v1.json"});
const parts=[registry.listing?.records,registry.grid?.records];
if(!parts.every(Array.isArray)||parts.flat().some(r=>typeof r?.id!=="string"||!r.id||r.id!==r.id.trim())){
 $("sp-count").textContent="–";$("sp-coverage").textContent="Complete listing registry unavailable";$("sp-status").textContent="Company list unavailable";$("sp-search").disabled=true;$("sp-exchange").disabled=true;$("sp-sector").disabled=true;
}else{
 const unique=new Map();for(const r of parts.flat())if(!unique.has(r.id))unique.set(r.id,r);
 for(const r of registry.unlisted?.records||[])if(r.kind==="unlisted"&&typeof r.id==="string"&&r.id&&!unique.has(r.id))unique.set(r.id,r);
 const rows=[...unique.values()].filter(r=>allowed.has(r.sector)).sort((a,b)=>(a.name||a.id).localeCompare(b.name||b.id));
 const exchange=r=>r.kind==="unlisted"?"Unlisted":r.venue||r.market||r.mic||"Unavailable";
 const exchangeFilter=$("sp-exchange");for(const v of [...new Set(rows.map(exchange))].sort()){const o=node("option",v);o.value=v;exchangeFilter.append(o);}
 const sectorFilter=$("sp-sector");for(const v of [...new Set(rows.map(r=>r.sector))].sort()){const o=node("option",v);o.value=v;sectorFilter.append(o);}
 $("sp-count").textContent=String(rows.length);
 $("sp-coverage").textContent="Registry sector labels · listed and unlisted kept distinct · not verified project exposure";
 function draw(){
  const q=$("sp-search").value.trim().toLowerCase(),selected=rows.filter(r=>(exchangeFilter.value==="all"||exchange(r)===exchangeFilter.value)&&(sectorFilter.value==="all"||r.sector===sectorFilter.value)&&[r.id,r.name,r.sector].some(v=>String(v??"").toLowerCase().includes(q)));
  $("sp-status").textContent=selected.length+" of "+rows.length+" sector company records";
  $("sp-list").replaceChildren();if(!selected.length){$("sp-list").append(node("p","No matching listings."));return;}
  const t=node("table"),head=node("thead"),hr=node("tr");
  for(const label of ["Company","Sector","Listing ID","Exchange","Registry price date","Linked news records","Research coverage"]) {const c=node("th",label);c.scope="col";hr.append(c);}head.append(hr);t.append(head);
  const body=node("tbody");for(const r of selected){const tr=node("tr"),th=node("th"),a=node("a",r.name||r.id);th.scope="row";a.href=companyUrl(r.id);th.append(a);tr.append(th,node("td",r.sector),node("td",r.id),node("td",exchange(r)),node("td",r.kind==="unlisted"?"Not applicable":r.priceDate||"Unavailable"),node("td",Number.isSafeInteger(r.newsRecords)&&r.newsRecords>=0?String(r.newsRecords):"Unavailable"),node("td",[r.fundamentalsAvailable===true?"Financials recorded":null,r.operatingMetricsAvailable===true?"Operating metrics recorded":null,r.licensedHistory===true?"Licensed history recorded":null].filter(Boolean).join(" · ")||"No such coverage recorded"));body.append(tr);}t.append(body);$("sp-list").append(t);
 }
 $("sp-search").addEventListener("input",draw);exchangeFilter.addEventListener("change",draw);sectorFilter.addEventListener("change",draw);draw();
}
