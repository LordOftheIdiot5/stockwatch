(()=>{"use strict";
const search=document.getElementById("n55-search"),category=document.getElementById("n55-category"),status=document.getElementById("n55-status"),results=document.getElementById("n55-results");
if(!search||!category||!status||!results)return;
const norm=s=>s.replace(/\s+/g," ").trim();
const text=(el,sel)=>norm(el.querySelector(sel)?.textContent||"");
const kinds=[["materials",/steel|copper|metal|materials/i],["cables",/cables?|conductors/i],["construction",/construction|engineering services/i],["data",/data.center|cooling|ups|on.site generation/i],["transformers",/transformer|hvdc|grid|switchgear|distribution|electrification/i]];
function rows(doc){
const out=[];
for(const section of doc.querySelectorAll("#grid-equipment-companies,#grid-supply-expansion")){
 for(const card of section.querySelectorAll("details article")){
 const name=text(card,"strong,h3");if(!name)continue;
 const lines=[...card.querySelectorAll("p")].map(p=>norm(p.textContent));
 const listing=card.id?lines[0]||"":text(card,"small");
 const exposure=card.id?lines[1]||"":lines[0]||"";
 const note=card.id?text(card,"small"):"Existing Stockwatch reference; use Stocks & Sectors to inspect price and financial coverage.";
 const price=lines.find(x=>x.startsWith("Price source:"))||"Price coverage not assessed in this view";
 const type=kinds.find(([,re])=>re.test(exposure))?.[0]||"other";
 const links=[...card.querySelectorAll("a[href]")].flatMap(a=>{try{const u=new URL(a.getAttribute("href"),location.origin);return u.protocol==="https:"?[{url:u.href,label:norm(a.textContent)}]:[]}catch{return[]}});
 out.push({name,listing,exposure,note,price,type,links,anchor:card.id||section.id});
 }
}
return out;
}
let records=[];
function el(tag,str){const e=document.createElement(tag);e.textContent=str;return e}
function draw(){
 const q=search.value.toLowerCase().trim(),t=category.value;
 const subset=records.filter(r=>(t==="all"||r.type===t)&&[r.name,r.listing,r.exposure,r.note].join(" ").toLowerCase().includes(q));
 results.replaceChildren();status.textContent=subset.length+" of "+records.length+" listing/reference records shown. Categories are editorial exposure filters, not investment ratings.";
 for(const r of subset){
 const card=el("article","");card.append(el("h3",r.name),el("small",r.listing),el("p",r.exposure),el("p",r.note),el("small",r.price));
 const links=el("p",""),a=el("a","Original research record ↗");a.href="stocks.html#"+encodeURIComponent(r.anchor);links.append(a);
 for(const l of r.links){const x=el("a",l.label);x.href=l.url;x.rel="noopener noreferrer";links.append(document.createTextNode(" · "),x)}
 card.append(links);results.append(card);
 }
 if(!subset.length)results.append(el("p","No matching research records. Try another company or exposure."));
}
async function load(){status.textContent="Reading published research records…";try{
const response=await fetch("stocks.html",{credentials:"same-origin",cache:"no-cache"});if(!response.ok)throw Error("source");
records=rows(new DOMParser().parseFromString(await response.text(),"text/html"));if(!records.length)throw Error("no records");
search.disabled=false;category.disabled=false;draw();
}catch{status.textContent="Company source unavailable. Open Stocks & Sectors directly using the links above.";}}
search.addEventListener("input",draw);category.addEventListener("change",draw);load();
})();
(()=>{const b=document.getElementById("swTheme");if(!b)return;const set=t=>{document.body.dataset.theme=t;b.textContent=t==="dark"?"☾":"☀";b.setAttribute("aria-label","Switch to "+(t==="dark"?"light":"dark")+" theme")};set(matchMedia("(prefers-color-scheme:light)").matches?"light":"dark");b.addEventListener("click",()=>set(document.body.dataset.theme==="dark"?"light":"dark"));})();
