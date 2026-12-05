(()=>{"use strict";
const search=document.getElementById("n55-search"),category=document.getElementById("n55-category"),status=document.getElementById("n55-status"),results=document.getElementById("n55-results");
if(!search||!category||!status||!results)return;
function rows(doc){
 if(doc.schemaVersion!==1||!Array.isArray(doc.records)||!doc.records.length||doc.records.length>1000)throw Error("registry");
 const ids=new Set();
 for(const r of doc.records){
  if(typeof r.id!=="string"||ids.has(r.id)||!["name","listing","exposure","note","price","type","anchor"].every(k=>typeof r[k]==="string")||!Array.isArray(r.links)||r.links.some(l=>typeof l.label!=="string"||typeof l.url!=="string"||new URL(l.url).protocol!=="https:"))throw Error("registry record");
  ids.add(r.id);
 }
 return doc.records;
}
let records=[];
function el(tag,str){const e=document.createElement(tag);e.textContent=str;return e}
function draw(){
 const q=search.value.toLowerCase().trim(),t=category.value;
 const subset=records.filter(r=>(t==="all"||r.type===t)&&[r.name,r.listing,r.exposure,r.note].join(" ").toLowerCase().includes(q));
 results.replaceChildren();status.textContent=subset.length+" of "+records.length+" listing/reference records shown. Categories are editorial exposure filters, not investment ratings.";
 for(const r of subset){
 const card=el("article",""),exposure=el("p",r.exposure),state=el("small",r.price);exposure.className="n88-directory-exposure";state.className="n88-directory-state";card.append(el("h3",r.name),el("small",r.listing),exposure,el("p",r.note),state);
 const links=el("p",""),a=el("a","Original research record ↗");a.href="stocks.html#"+encodeURIComponent(r.anchor);links.append(a);
 for(const l of r.links){const x=el("a",l.label);x.href=l.url;x.rel="noopener noreferrer";links.append(document.createTextNode(" · "),x)}
 if(r.financialEvidence){const a=el("a","Financial evidence ↗");a.href="#theme-international-financials";links.append(document.createTextNode(" · "),a)}const details=el("details","");details.className="n88-directory-details";details.append(el("summary","Research & source links"),links);card.append(details);results.append(card);
 }
 if(!subset.length)results.append(el("p","No matching research records. Try another company or exposure."));
}
async function load(){status.textContent="Reading published research records…";try{
const response=await fetch("data/grid-evidence-registry-v1.json",{credentials:"same-origin",cache:"no-cache"});if(!response.ok)throw Error("source");
records=rows(await response.json());if(!records.length)throw Error("no records");
search.disabled=false;category.disabled=false;draw();
}catch{status.textContent="Company source unavailable. Open Stocks & Sectors directly using the links above.";}}
search.addEventListener("input",draw);category.addEventListener("change",draw);load();
})();
(()=>{const b=document.getElementById("swTheme");if(!b)return;const set=t=>{document.body.dataset.theme=t;b.textContent=t==="dark"?"☾":"☀";b.setAttribute("aria-label","Switch to "+(t==="dark"?"light":"dark")+" theme")};set(matchMedia("(prefers-color-scheme:light)").matches?"light":"dark");b.addEventListener("click",()=>set(document.body.dataset.theme==="dark"?"light":"dark"));})();

(()=>{"use strict";const links=[...document.querySelectorAll("[data-theme-view]")],panels=[...document.querySelectorAll("[data-theme-panel]")];if(!links.length||!panels.length)return;const viewForHash=()=>{const id=decodeURIComponent(location.hash.slice(1));const el=document.getElementById(id);return el?.closest("[data-theme-panel]")?.dataset.themePanel||"sectors"};function show(view){for(const p of panels)p.hidden=p.dataset.themePanel!==view;for(const a of links){if(a.dataset.themeView===view)a.setAttribute("aria-current","true");else a.removeAttribute("aria-current")}}function sync(){let view="sectors";try{view=viewForHash()}catch{}show(view);if(location.hash){let id;try{id=decodeURIComponent(location.hash.slice(1))}catch{}const el=id&&document.getElementById(id);if(el)requestAnimationFrame(()=>{el.scrollIntoView({block:"start",behavior:"instant"});requestAnimationFrame(()=>{const top=el.getBoundingClientRect().top;if(top>160||top<0)el.scrollIntoView({block:"start",behavior:"instant"})})})}}for(const a of links)a.addEventListener("click",e=>{e.preventDefault();const hash=a.getAttribute("href");if(location.hash===hash)sync();else location.hash=hash});window.addEventListener("hashchange",sync);sync()})();
