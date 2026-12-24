import {$,drawer,loadAll,nf,norm} from "./common-v2.js";
for(const a of document.querySelectorAll(".sw2-nav a")){const h=a.getAttribute("href");if(h==="welcome.html")a.href="about-v2.html";if(h==="health.html")a.href="health-v2.html";if(h==="research.html")a.href="research-v2.html";if(h==="data-products.html")a.href="data-products-v2.html";if(h==="news.html")a.href="news-desk-v2.html";if(h==="calendar.html"){a.href="calendar-v2.html";for(const b of document.querySelectorAll(".sw2-nav a[aria-current]")){b.removeAttribute("aria-current");b.classList.remove("active");}a.classList.add("active");a.setAttribute("aria-current","page");}}
drawer();
const dateOK=d=>typeof d==="string"&&/^\d{4}-\d{2}-\d{2}$/.test(d)&&Number.isFinite(Date.parse(d))&&new Date(d).toISOString().slice(0,10)===d;
const safe=u=>{try{const x=new URL(u);return x.protocol==="https:"&&!x.username&&!x.password?x.href:null}catch{return null}};
const today=new Date().toISOString().slice(0,10);
const node=(tag,t)=>{const e=document.createElement(tag);if(t!==undefined)e.textContent=t;return e};
function empty(host,n,msg){const tr=node("tr"),td=node("td",msg);td.colSpan=n;tr.append(td);host.append(tr)}
function source(label,url){const a=node("a",label);a.href=url;a.target="_blank";a.rel="noopener noreferrer";return a}
function issuer(row){const td=node("td");td.append(node("strong",row.name||row.ticker||"Unknown issuer"),node("small",row.ticker||""));return td}
async function start(){
 const d=await loadAll({events:"data/events.json",latest:"data/news-latest.json"});
 const available=Array.isArray(d.events?.items),raw=available?d.events.items:[];
 const events=raw.filter(x=>x&&dateOK(x.date)&&x.date>=today&&safe(x.sourceUrl)).sort((a,b)=>a.date.localeCompare(b.date));
 const verified=x=>x.verification==="verified";
 const filingsAvailable=Array.isArray(d.latest?.items);
 const filings=(filingsAvailable?d.latest.items:[]).filter(x=>x&&x.type==="disclosure"&&x.match==="issuer_code"&&x.sourceIssuer&&x.regulatory===true&&x.relevance==="strong"&&x.ticker&&Number.isFinite(Date.parse(x.published))&&safe(x.url)).sort((a,b)=>Date.parse(b.published)-Date.parse(a.published)).slice(0,8);
 $("ca-total").textContent=available?nf(events.length):"—";$("ca-verified").textContent=available?nf(events.filter(verified).length):"—";$("ca-provisional").textContent=available?nf(events.filter(x=>!verified(x)).length):"—";$("ca-recent").textContent=filingsAvailable?nf(filings.length):"—";
 $("ca-status").textContent=available?"Calendar snapshot "+(d.events.generated||"undated")+" · "+events.length+" qualifying future / today entries (UTC).":"Upcoming event feed unavailable · no dates inferred.";
 $("pg-fresh").lastElementChild.textContent=available?"Source-dated calendar":"Calendar unavailable";
 $("ca-coverage").textContent=available?raw.length+" stored event records · "+(raw.length-events.length)+" excluded because past, invalid or lacking a valid source. Issuer-level forward-date coverage is not established by this feed.":"Source snapshot unavailable; future event coverage unknown.";
 const sector=$("ca-sector");for(const s of [...new Set(events.map(x=>x.sector).filter(Boolean))].sort()){const o=node("option",s);o.value=s;sector.append(o);}
 const q=$("ca-q"),type=$("ca-type"),evidence=$("ca-evidence");q.value=(new URLSearchParams(location.search).get("q")||"").slice(0,160);
 function draw(){const term=norm(q.value),rows=events.filter(x=>(sector.value==="all"||x.sector===sector.value)&&(type.value==="all"||x.type===type.value)&&(evidence.value==="all"||(evidence.value==="verified"?verified(x):!verified(x)))&&norm([x.name,x.ticker].join(" ")).includes(term));const host=$("ca-events");host.replaceChildren();$("ca-count").textContent=available?rows.length+" matching events":"Source unavailable";for(const x of rows){const tr=node("tr");tr.dataset.eventDate=x.date;const link=node("td");link.append(source("Original filing ↗",safe(x.sourceUrl)));tr.append(node("td",x.date),issuer(x),node("td",x.label||x.type||"Event"),node("td",verified(x)?"Verified issuer record":"Provisional · check filing"),link);host.append(tr);}if(!rows.length)empty(host,5,available?"No qualifying source-backed future events for this view. Published filings are separate.":"Calendar source unavailable; no dates inferred.");}
 for(const el of [q,sector,type,evidence])el.addEventListener(el===q?"input":"change",draw);draw();
 $("ca-filings-status").textContent=filingsAvailable?filings.length+" verified disclosures in latest snapshot "+(d.latest.generated||"undated")+" (up to eight).":"Recent issuer disclosure snapshot unavailable.";
 const host=$("ca-filings");for(const x of filings){const tr=node("tr"),link=node("td");tr.dataset.recordId=x.id||"";link.append(source("Original issuer disclosure ↗",safe(x.url)));tr.append(node("td",new Date(x.published).toISOString().slice(0,10)),issuer(x),node("td",x.headline||x.english||"Disclosure"),link);host.append(tr);}if(!filings.length)empty(host,4,filingsAvailable?"No strictly verified issuer disclosures in the latest snapshot.":"Recent disclosure snapshot unavailable.");
}
start();
