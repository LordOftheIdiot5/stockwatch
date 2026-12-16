import {$,drawer} from "./common-v2.js";
// Preview-only active link. Global menu switch requires Batch 3 acceptance.
const preview=document.querySelector('.sw2-nav a[href="unlisted.html"]');
if(preview){preview.href="unlisted-v2.html";for(const a of document.querySelectorAll(".sw2-nav a[aria-current]")){a.removeAttribute("aria-current");a.classList.remove("active");}preview.setAttribute("aria-current","page");preview.classList.add("active");}
const directory=document.querySelector('.sw2-nav a[href="directory.html"]');if(directory)directory.href="directory-v2.html";
const search=document.querySelector('.sw2-nav a[href="search.html"]');if(search)search.href="search-v2.html";
const intelligence=document.querySelector('.sw2-nav a[href="intelligence.html"]');if(intelligence)intelligence.href="intelligence-v2.html";
for(const a of document.querySelectorAll('.sw2-nav a')){const h=a.getAttribute("href");if(h==="investment-themes.html"||h==="investment-themes.html#theme-opportunity-radar")a.href=h.replace("investment-themes.html","themes-v2.html");}
const spreads=document.querySelector('.sw2-nav a[href="spreads.html"]');if(spreads)spreads.href="spreads-v2.html";
const shorts=document.querySelector('.sw2-nav a[href="shorts.html"]');if(shorts)shorts.href="shorts-v2.html";
drawer();
// Companies added in the onboarding admin (rows with "onboarding" in the reviewed list) get a plain card
// until someone writes an editorial one; curated cards always win.
try{const r=await fetch("data/unlisted-news-reviewed-n41.json",{credentials:"omit",cache:"no-cache"});if(r.ok){const d=await r.json(),grid=document.getElementById("ul-company-grid"),countries={SE:"Sweden",NO:"Norway",DK:"Denmark",FI:"Finland",DE:"Germany",FR:"France",CH:"Switzerland",NL:"Netherlands",GB:"United Kingdom",US:"United States"};
 for(const c of (Array.isArray(d.companies)?d.companies:[]).filter(c=>c&&c.onboarding&&typeof c.id==="string"&&typeof c.name==="string"&&!document.getElementById(c.id))){
  const a=document.createElement("article");a.className="ul-company";a.id=c.id;a.dataset.kind="Company watch";
  const s=document.createElement("small");s.textContent=[countries[c.country]||c.country,c.sector].filter(Boolean).join(" · ");
  const h=document.createElement("h3");h.textContent=c.name;const p=document.createElement("p");p.className="ul-status";p.textContent="Added through company onboarding · research sources pending approval";
  a.append(s,h,p);
  if(c.country==="JP"){
   const credit=document.createElement("p");credit.className="nk-source";
   credit.innerHTML='Adapted by Nordl from <a href="https://disclosure2dl.edinet-fsa.go.jp/searchdocument/codelist/Edinetcode.zip">Japan FSA EDINET</a> · <a href="https://www.digital.go.jp/en/resources/open_data/public_data_license_v1.0">PDL 1.0</a>';
   a.append(credit);
  }
  grid?.append(a);}}}catch{}
const cards=[...document.querySelectorAll(".ul-company")],names=new Map(cards.map(c=>[c.id,c.querySelector("h3").textContent]));
const node=(tag,value,cls)=>{const e=document.createElement(tag);if(value!==undefined)e.textContent=value;if(cls)e.className=cls;return e;};
const options=(el,rows)=>{for(const [v,label] of rows){const o=node("option",label);o.value=v;el.append(o);}};
const company=$("ul-news-company"),tier=$("ul-news-tier"),topic=$("ul-news-category"),query=$("ul-query"),kind=$("ul-kind");
options(company,[...names]);options(kind,[...new Set(cards.map(c=>c.dataset.kind))].sort().map(v=>[v,v]));
$("ul-company-total").textContent=String(cards.length);
$("ul-milestones").textContent=String(document.querySelectorAll(".ul-event").length);
const params=new URLSearchParams(location.search);
if(names.has(params.get("company")))company.value=params.get("company");
let archiveMonth=/^\d{4}-\d{2}$/.test(params.get("month"))?params.get("month"):"";
for(const card of cards){
 const link=document.createElement("a");
 link.href="company-preview.html?id="+encodeURIComponent("unlisted:"+card.id);
 link.className="sw2-more";link.textContent="Profile and watchlist →";card.append(link);
}
let companyPage=0;
function companyView(){const terms=query.value.normalize("NFKC").toLowerCase().trim().split(/\s+/).filter(Boolean),found=cards.filter(c=>(!kind.value||c.dataset.kind===kind.value)&&terms.every(t=>c.textContent.normalize("NFKC").toLowerCase().includes(t))),size=matchMedia("(max-width:640px)").matches?6:9;
 companyPage=Math.max(0,Math.min(companyPage,Math.ceil(found.length/size)-1));const visible=new Set(found.slice(companyPage*size,(companyPage+1)*size));for(const c of cards)c.hidden=!visible.has(c);
 $("ul-count").textContent=found.length+" of "+cards.length+" company records";$("ul-company-page").textContent=found.length?(companyPage*size+1)+"–"+Math.min(found.length,(companyPage+1)*size)+" of "+found.length:"No matching company records";
 $("ul-company-prev").disabled=companyPage===0;$("ul-company-next").disabled=(companyPage+1)*size>=found.length;
}
for(const el of [query,kind])el.addEventListener(el===query?"input":"change",()=>{companyPage=0;companyView();});
$("ul-company-prev").onclick=()=>{companyPage--;companyView()};$("ul-company-next").onclick=()=>{companyPage++;companyView()};
for(const card of cards){const a=node("a","Read company news","ul-news-link");a.href="#company-news";a.onclick=()=>{company.value=card.id;company.dispatchEvent(new Event("change"));};card.append(a);}
companyView();
const today=new Date().toISOString().slice(0,10);let passed=0;
for(const event of document.querySelectorAll(".ul-event")){const time=event.querySelector("time"),past=time&&time.dateTime<=today;if(past)passed++;event.append(node("span",past?"Scheduled date reached · recheck source":time?"Reported future date · not admission confirmation":"Reported target only · exact date unverified","ul-date-state"));}
$("ul-event-note").textContent=passed+" scheduled date(s) reached or passed: recheck original evidence. Trading commencement is not automatically confirmed.";
let items=[],limit=20,coverage={},attempted=null,partial=false,reviewedDate=null;
function valid(x,reviewed){if(!x||!names.has(x.company)||typeof x.title!=="string"||typeof x.date!=="string"||typeof x.category!=="string"||!/^\d{4}-\d{2}-\d{2}/.test(x.date)||!Number.isFinite(Date.parse(x.date)))return false;try{const u=new URL(x.url);return u.protocol==="https:"&&!u.username&&!u.password&&(reviewed||u.hostname==="news.google.com"&&u.pathname.startsWith("/rss/articles/")&&x.tier==="named reference");}catch{return false;}}
async function read(path){const r=await fetch(path,{credentials:"omit",cache:"no-cache"});if(!r.ok)throw Error("unavailable");const d=await r.json();if(d.schema!==1||!Array.isArray(d.items)||d.items.length>500)throw Error("invalid news");return d;}
function render(){
 const found=items.filter(x=>(!archiveMonth||x.date.startsWith(archiveMonth))&&(!company.value||x.company===company.value)&&(!topic.value||x.category===topic.value)&&(!tier.value||(tier.value==="reviewed"?x.reviewed:!x.reviewed)));
 $("ul-news-items").replaceChildren(...found.slice(0,limit).map(x=>{
  const a=node("article",undefined,"ul-news-row"),meta=node("div",undefined,"ul-news-meta"),main=node("div");
  meta.append(node("span",x.date.slice(0,10)),node("strong",names.get(x.company)),node("span",x.category));
  const link=node("a","Open original source ↗");link.href=x.url;link.target="_blank";link.rel="noopener noreferrer";
  main.append(node("h3",x.title),node("p",x.tier+(x.publisher?" · "+x.publisher:"")+" · "+(x.dateType||"Date type unavailable"),"nk-source"),link);a.append(meta,main);return a;
 }));
 if(!found.length)$("ul-news-items").append(node("p","No eligible news records match these filters. This is not evidence that no news exists.","nk-source"));
 const selected=company.value?coverage[company.value]:null,errors=Object.values(coverage).filter(x=>x?.status?.startsWith("provider_")),codes=[...new Set(errors.map(x=>x.httpStatus).filter(Number.isInteger))],observed=Object.values(coverage).filter(x=>x?.status==="named_references_observed").length;
 $("ul-news-status").textContent=found.length+" matching records "+archiveMonth+" · reviewed snapshot "+(reviewedDate||"unavailable")+" · "+(attempted?"scanner attempt "+attempted+" · "+(typeof selected?.status==="string"?selected.status.replaceAll("_"," ")+(selected.httpStatus?" (HTTP "+selected.httpStatus+")":""):observed+" of "+names.size+" companies with named references observed"):"no scanner attempt confirmed")+(errors.length?" · provider unavailable"+(codes.length?" (HTTP "+codes.join(", ")+")":"")+"; "+errors.length+" company checks affected":"")+(partial?" · one or more news sources unavailable":"");
 $("ul-news-more").hidden=found.length<=limit;
}
for(const el of [company,tier,topic])el.addEventListener("change",()=>{archiveMonth="";limit=20;render()});
$("ul-news-more").onclick=()=>{limit+=20;render()};
Promise.allSettled([read("data/unlisted-news-reviewed-n41.json"),read("data/unlisted-news-latest-n41.json")]).then(([a,b])=>{
 partial=a.status!=="fulfilled"||b.status!=="fulfilled";
 if(a.status==="fulfilled"){reviewedDate=a.value.reviewed;const rows=a.value.items.filter(x=>valid(x,true));items.push(...rows.map(x=>({...x,reviewed:true})));$("ul-reviewed").textContent=String(rows.length);$("ul-review-date").textContent="Reviewed "+(reviewedDate||"date unavailable");}else $("ul-review-date").textContent="Snapshot unavailable";
 if(b.status==="fulfilled"){attempted=b.value.attemptedAt;coverage=b.value.coverage&&typeof b.value.coverage==="object"?b.value.coverage:{};const rows=b.value.items.filter(x=>valid(x,false));items.push(...rows.map(x=>({...x,reviewed:false})));$("ul-scanned").textContent=String(rows.length);const scanLabel=$("ul-scan-date");scanLabel.title=attempted||"";scanLabel.textContent="Attempt "+(Number.isFinite(Date.parse(attempted))?new Date(attempted).toISOString().slice(0,16).replace("T"," ")+" UTC":"date unavailable");}else $("ul-scan-date").textContent="Scanner snapshot unavailable";
 items.sort((a,b)=>b.date.localeCompare(a.date));
 const monitoring=node("section",undefined,"ul-section");
 const signals=items.filter(x=>/\b(?:IPO|initial public offering|direct listing|listing application|going public|plans to list|trading debut|børsnotering|börsnotering)\b/i.test(x.title));
 monitoring.append(node("h3","Listing news to verify","ul-subhead"),node("p",signals.length+" references across "+cards.length+" companies. Headlines alone cannot confirm a listing.","nk-source"));
 for(const x of signals.slice(0,10)){
  const p=node("p"),companyLink=node("a",names.get(x.company)),story=node("a",x.title+" ↗");
  companyLink.href="company-preview.html?id="+encodeURIComponent("unlisted:"+x.company);
  story.href=x.url;story.target="_blank";story.rel="noopener noreferrer";
  p.append(companyLink," · "+x.date.slice(0,10)+" · ",story);monitoring.append(p);
 }
 $("ipo-watch").append(monitoring);
 options(topic,[...new Set(items.map(x=>x.category))].sort().map(v=>[v,v]));render();$("pg-fresh").lastElementChild.textContent=partial?"Partial source coverage":"Source-dated evidence";
});
