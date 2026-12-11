import {drawer,loadAll,companyUrl} from "./common-v2.js";
drawer();
const $=id=>document.getElementById(id), mode=document.body.dataset.publicSector;
const allowed=mode==="road"?new Set(["Construction"]):new Set(["Pharma & medtech","Healthcare services"]);
const node=(tag,text)=>{const e=document.createElement(tag);if(text!==undefined)e.textContent=text;return e;};
const registry=await loadAll({listing:"data/listing-coverage-v1.json",grid:"data/grid-listing-expansion-v1.json"});
const parts=[registry.listing?.records,registry.grid?.records];
if(!parts.every(Array.isArray)||parts.flat().some(r=>typeof r?.id!=="string"||!r.id||r.id!==r.id.trim())){
 $("sp-count").textContent="–";$("sp-coverage").textContent="Complete listing registry unavailable";$("sp-status").textContent="Company list unavailable";$("sp-search").disabled=true;
}else{
 const unique=new Map();for(const r of parts.flat())if(!unique.has(r.id))unique.set(r.id,r);
 const rows=[...unique.values()].filter(r=>allowed.has(r.sector)).sort((a,b)=>(a.name||a.id).localeCompare(b.name||b.id));
 $("sp-count").textContent=String(rows.length);
 $("sp-coverage").textContent="Published broad sector labels · not verified project exposure";
 function draw(){
  const q=$("sp-search").value.trim().toLowerCase(),selected=rows.filter(r=>[r.id,r.name,r.sector].some(v=>String(v??"").toLowerCase().includes(q)));
  $("sp-status").textContent=selected.length+" of "+rows.length+" published sector listings";
  $("sp-list").replaceChildren();if(!selected.length){$("sp-list").append(node("p","No matching listings."));return;}
  const t=node("table"),head=node("thead"),hr=node("tr");
  for(const label of ["Company","Sector","Listing ID","Exchange"]) {const c=node("th",label);c.scope="col";hr.append(c);}head.append(hr);t.append(head);
  const body=node("tbody");for(const r of selected){const tr=node("tr"),th=node("th"),a=node("a",r.name||r.id);th.scope="row";a.href=companyUrl(r.id);th.append(a);tr.append(th,node("td",r.sector),node("td",r.id),node("td",r.venue||r.market||r.mic||"Unavailable"));body.append(tr);}t.append(body);$("sp-list").append(t);
 }
 $("sp-search").addEventListener("input",draw);draw();
}
