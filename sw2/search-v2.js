import {$,drawer,nf} from "./common-v2.js";
const routes={"unlisted.html":"unlisted-v2.html","directory.html":"directory-v2.html","search.html":"search-v2.html","intelligence.html":"intelligence-v2.html","investment-themes.html":"themes-v2.html","investment-themes.html#theme-opportunity-radar":"themes-v2.html#theme-opportunity-radar","spreads.html":"spreads-v2.html","shorts.html":"shorts-v2.html"};
for(const a of document.querySelectorAll(".sw2-nav a")){
 const next=routes[a.getAttribute("href")];if(!next)continue;a.href=next;
 a.classList.toggle("active",next==="search-v2.html");
 if(next==="search-v2.html")a.setAttribute("aria-current","page");else a.removeAttribute("aria-current");
}
drawer();
// Reuse the classic engine (it does not mount unless #globalSearch exists).
const engine=window.StockwatchGlobalSearch;
const sources={
 listingRegistry:["data/listing-coverage-v1.json","records","Listing registry"],
 unlistedRegistry:["data/company-registry-unlisted-v1.json","records","Canonical unlisted registry"],
 gridListings:["data/grid-listing-expansion-v1.json","records","Expansion listings"],
 watchlist:["watchlist.json","tickers","Monitored watchlist"],
 issuers:["data/issuer-identities.json","entities","Issuer identities"],
 candidates:["data/registered-source-status.json","figiCandidates","FIGI candidates"],
 directory:["data/instrument-directory.json","records","Instrument directory"],
 news:["data/news-archive.json","items","News archive"],
 index:["data/research-index.json","datasets","Research index"],
 catalog:["data/research-product-catalog.json","datasets","Product catalogue"],
 routes:["data/freight-routes.json","routes","Freight routes"]
};
const categories=["Company","Unlisted company","Instrument","News","Dataset","Product","Freight route"];
const q=$("sr-q"),kind=$("sr-kind"),params=new URLSearchParams(location.search);
q.value=(params.get("q")||"").slice(0,180);
if([...kind.options].some(o=>o.value===params.get("kind")))kind.value=params.get("kind");
let rows=[],page=0,ready=false,failed=[];
const node=(tag,value,cls)=>{const el=document.createElement(tag);if(value!==undefined)el.textContent=value;if(cls)el.className=cls;return el;};
function resultHref(r){
 if(r.kind==="Company"||r.kind==="Unlisted company")return "company-preview.html?id="+encodeURIComponent(r.id);
 if(r.kind==="Instrument")return "directory-v2.html?q="+encodeURIComponent(r.id.split(":").at(-1));
 if(r.kind==="Freight route")return "shipping-v2.html";
 return r.href; // Preserve exact existing news, catalogue and official-research destinations.
}
function draw(reset=false){
 if(!ready)return;if(reset)page=0;
 const matches=engine.search(rows,q.value,kind.value),size=matchMedia("(max-width:640px)").matches?10:20;
 page=Math.max(0,Math.min(page,Math.ceil(matches.length/size)-1));
 $("sr-status").textContent=(q.value.trim()?nf(matches.length)+" matching records":"Enter a search term")+" · "+nf(rows.length)+" indexed references"+(failed.length?" · Unavailable: "+failed.join(", "):"");
 const out=$("sr-results");out.replaceChildren();
 for(const r of matches.slice(page*size,(page+1)*size)){
  const card=node("article",undefined,"sr-result");card.dataset.kind=r.kind;
  const title=node("h3"),link=node("a",r.title+" ↗");link.href=resultHref(r);
  if(r.kind==="News"){link.target="_blank";link.rel="noopener noreferrer";}
  title.append(link);card.append(node("small",r.kind,"nk-label"),title,node("p",r.detail));out.append(card);
 }
 if(!matches.length)out.append(node("p",q.value.trim()?"No matching records in available indexes.":"Search by name, identifier, topic or route.","nk-source"));
 $("sr-page").textContent=matches.length?(page*size+1)+"–"+Math.min((page+1)*size,matches.length)+" of "+nf(matches.length):"No results";
 $("sr-prev").disabled=page===0;$("sr-next").disabled=(page+1)*size>=matches.length;
}
function save(){const url=new URL(location.href);if(q.value.trim())url.searchParams.set("q",q.value);else url.searchParams.delete("q");if(kind.value!=="all")url.searchParams.set("kind",kind.value);else url.searchParams.delete("kind");history.replaceState(null,"",url);}
$("sr-form").addEventListener("submit",e=>{e.preventDefault();save();draw(true);});
q.addEventListener("input",()=>draw(true));kind.addEventListener("change",()=>{save();draw(true);});
$("sr-clear").onclick=()=>{q.value="";kind.value="all";save();draw(true);q.focus();};
$("sr-prev").onclick=()=>{page--;draw();};$("sr-next").onclick=()=>{page++;draw();};
async function start(){
 if(!engine){$("sr-status").textContent="Search engine unavailable."; $("pg-fresh").lastElementChild.textContent="Unavailable";return;}
 const entries=await Promise.all(Object.entries(sources).map(async ([key,[path,field,label]])=>{
  try{const response=await fetch(path,{credentials:"omit",cache:"no-cache"});if(!response.ok)throw Error("HTTP");const d=await response.json();if(!Array.isArray(d?.[field])||d[field].some(r=>!r||typeof r!=="object"||Array.isArray(r)))throw Error("schema");return {key,label,data:d,count:d[field].length};}
  catch{return {key,label,data:null,count:null};}
 }));
 failed=entries.filter(e=>!e.data).map(e=>e.label);
 for(const e of entries){const card=node("article");card.dataset.source=e.key;card.dataset.state=e.data?"loaded":"unavailable";card.append(node("span",e.label),node("strong",e.data?nf(e.count):"—"),node("small",e.data?"Index loaded":"Unavailable","nk-source"));$("sr-sources").append(card);}
 try{rows=engine.build(Object.fromEntries(entries.map(e=>[e.key,e.data])));}
 catch{$("sr-status").textContent="Public index records could not be interpreted; no results inferred.";$("pg-fresh").lastElementChild.textContent="Index invalid";return;}
 for(const c of categories){const card=node("article");card.dataset.category=c;card.append(node("span",c),node("strong",nf(rows.filter(r=>r.kind===c).length)));$("sr-counts").append(card);}
 ready=true;$("pg-fresh").lastElementChild.textContent=failed.length?"Partial index availability":"Public indexes loaded";draw(true);
}
start();
