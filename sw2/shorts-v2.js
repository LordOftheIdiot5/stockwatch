import {$,nf,norm,drawer,loadAll,companyUrl} from "./common-v2.js";
const routes={"unlisted.html":"unlisted-v2.html","directory.html":"directory-v2.html","search.html":"search-v2.html","intelligence.html":"intelligence-v2.html","investment-themes.html":"themes-v2.html","investment-themes.html#theme-opportunity-radar":"themes-v2.html#theme-opportunity-radar","spreads.html":"spreads-v2.html","shorts.html":"shorts-v2.html"};
for(const a of document.querySelectorAll(".sw2-nav a")){const p=routes[a.getAttribute("href")];if(p){a.href=p;a.classList.toggle("active",p==="shorts-v2.html");if(p==="shorts-v2.html")a.setAttribute("aria-current","page");else a.removeAttribute("aria-current");}}
drawer();
const node=(tag,t,c)=>{const e=document.createElement(tag);if(t!==undefined)e.textContent=t;if(c)e.className=c;return e};
const pct=x=>Number.isFinite(x)?nf(x,2)+"%":"—";
const delta=x=>Number.isFinite(x.short.previous)?x.short.percent-x.short.previous:null;
const date=x=>typeof x==="string"&&/^\d{4}-\d{2}-\d{2}$/.test(x)&&Number.isFinite(Date.parse(x))&&new Date(x).toISOString().slice(0,10)===x?x:null;
const valid=x=>Number.isFinite(x)&&x>=0&&x<=100;
const link=(text,href)=>{const a=node("a",text);a.href=href;return a};
const query=$("sh-query"),state=$("sh-state"),sort=$("sh-sort");
let rows=[],available=false,directory=0;
function draw(){
 const q=norm(query.value),kind=state.value,mode=sort.value;
 const matches=rows.filter(r=>norm([r.name,r.ticker,r.short.largest].join(" ")).includes(q)&&(kind==="all"||kind==="positive"&&r.short.percent>0||kind==="zero"&&r.short.percent===0||kind==="increase"&&delta(r)!==null&&delta(r)>0||kind==="decrease"&&delta(r)!==null&&delta(r)<0));
 matches.sort((a,b)=>mode==="name"?a.name.localeCompare(b.name):mode==="date"?(date(b.short.date)||"").localeCompare(date(a.short.date)||""):mode==="change"?(delta(b)??-Infinity)-(delta(a)??-Infinity):b.short.percent-a.short.percent);
 const host=$("sh-rows");host.replaceChildren();
 $("sh-matches").textContent=available?matches.length+" of "+rows.length+" records":"Source unavailable";
 for(const r of matches){const s=r.short,tr=node("tr");tr.dataset.ticker=r.ticker;const first=node("td"),a=link(r.name,companyUrl(r.ticker));first.append(a,node("small",(r.directory?"Directory listing":r.ticker)+" · Company research","nk-source"));tr.append(first);
 const change=delta(r),label=change===null?"—":(change>0?"+":change<0?"−":"")+nf(Math.abs(change),2)+" pp";
 for(const v of [pct(s.percent),pct(s.previous),label,Number.isInteger(s.holders)&&s.holders>=0?nf(s.holders):"—"]){tr.append(node("td",v));}
 const holder=node("td",s.largest||"—");if(valid(s.largestPercent))holder.append(node("small",pct(s.largestPercent)+(date(s.largestDate)?" · "+s.largestDate:""),"nk-source"));tr.append(holder,node("td",date(s.date)||"Date unavailable"));host.append(tr);
 }
 if(!matches.length){const tr=node("tr"),td=node("td",available?"No matching published disclosures.":"Published disclosure snapshot unavailable.");td.colSpan=7;tr.append(td);host.append(tr)}
}
async function start(){
 const d=await loadAll({signals:"data/signals.json",watchlist:"watchlist.json",health:"data/source-health.json",open:"data/open-data.json"});
 available=Array.isArray(d.signals?.companies)&&Array.isArray(d.watchlist?.tickers);
 if(available){const map=new Map(d.signals.companies.map(x=>[x.ticker,x]));rows=d.watchlist.tickers.map(w=>({...w,...map.get(w.ticker)})).filter(r=>r.short&&valid(r.short.percent));
  // Directory listings, matched by checked ISIN once a day. A company already in the hourly scan is not repeated.
  const listed=new Set(rows.flatMap(r=>[r.ticker,r.short.isin]).filter(Boolean));
  const extra=(d.open?.publicShorts?.matchedByVerifiedIsin||[]).filter(s=>s.listingId&&valid(s.percent)&&!listed.has(s.listingId)&&!listed.has(s.isin));
  rows=rows.concat(extra.map(s=>({ticker:s.listingId,name:s.name,directory:true,short:s}))).sort((a,b)=>b.short.percent-a.short.percent);directory=extra.length;}
 const checked=d.open?.sources?.find?.(s=>s.id==="finanstilsynet")?.lastSuccessAt;
 const top=rows[0],dates=rows.map(r=>date(r.short.date)).filter(Boolean).sort();
 $("sh-count").textContent=available?nf(rows.length):"—";$("sh-positive").textContent=available?nf(rows.filter(r=>r.short.percent>0).length):"—";
 $("sh-high").textContent=top?pct(top.short.percent):"—";$("sh-high-name").textContent=top?top.name+" · "+(date(top.short.date)||"undated"):"No records";
 $("sh-date").textContent=dates.at(-1)||"—";
 $("sh-status").textContent=available?"Scanner snapshot: "+(d.signals.generated||"undated")+" · "+(rows.length-directory)+" followed companies, read every hour, and "+directory+" from the company directory, read once a day"+(checked?" (last "+checked.slice(0,10)+")":"")+". Includes valid disclosures independently of share-price availability.":"Scanner or monitored watchlist unavailable; no positions inferred.";
 const source=d.health?.sourceRequests?.["Finanstilsynet shorts"],status=d.health?.sourceStatus?.["Finanstilsynet shorts"];
 $("sh-source").textContent=source?"Finanstilsynet requests: "+(status||"status unavailable")+" · last success "+(source.lastSuccessAt||"unavailable")+" · last failure "+(source.lastFailureAt||"not recorded")+".":"Source request diagnostics unavailable.";
 $("pg-fresh").lastElementChild.textContent=available?"Dated public disclosures":"Source unavailable";
 const host=$("sh-chart");for(const r of rows.filter(r=>r.short.percent>0).slice(0,8)){const row=node("div",undefined,"sh-bar-row"),title=link(r.name,companyUrl(r.ticker)),track=node("div",undefined,"sh-track"),bar=node("div",undefined,"sh-bar");bar.style.width=100*r.short.percent/top.short.percent+"%";track.setAttribute("aria-hidden","true");track.append(bar);row.append(title,track,node("strong",pct(r.short.percent)),node("small",date(r.short.date)||"Undated"));host.append(row);}
 if(!host.children.length)host.append(node("p",available?"No positive disclosed positions in the snapshot.":"Disclosure source unavailable.","nk-source"));
 query.value=(new URLSearchParams(location.search).get("q")||"").slice(0,160);
 query.addEventListener("input",draw);state.addEventListener("change",draw);sort.addEventListener("change",draw);$("sh-clear").onclick=()=>{query.value="";state.value="all";sort.value="position";draw();query.focus()};draw();
}
start();
