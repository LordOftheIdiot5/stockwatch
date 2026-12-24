import {$,esc,nf,drawer} from "./common-v2.js";
// Local preview links only; shared production menu remains unchanged.
for(const a of document.querySelectorAll(".sw2-nav a")){
 const routes={"unlisted.html":"unlisted-v2.html","directory.html":"directory-v2.html","search.html":"search-v2.html","intelligence.html":"intelligence-v2.html","investment-themes.html":"themes-v2.html","investment-themes.html#theme-opportunity-radar":"themes-v2.html#theme-opportunity-radar","spreads.html":"spreads-v2.html","shorts.html":"shorts-v2.html"};
 const next=routes[a.getAttribute("href")];if(next){a.href=next;if(next==="directory-v2.html"){a.classList.add("active");a.setAttribute("aria-current","page");}else{a.classList.remove("active");a.removeAttribute("aria-current");}}
}
drawer();
const query=$("dir-query"),venue=$("dir-venue"),tbody=$("dir-rows");
const norm=v=>String(v??"").normalize("NFKC").toLowerCase();
const valid=r=>r&&typeof r.name==="string"&&r.name.trim()&&typeof r.ticker==="string"&&r.ticker.trim()&&/^[A-Z0-9]{12}$/.test(r.figi)&&/^[A-Z0-9]{4}$/.test(r.mic)&&typeof r.venue==="string"&&r.securityType==="Common Stock"&&r.source==="OpenFIGI"&&r.quoteStatus==="not_connected";
const identifier=v=>typeof v==="string"&&/^[A-Z0-9]{12}$/.test(v)?v:"Not reported";
let rows=[],page=0,available=false;
const size=()=>matchMedia("(max-width:640px)").matches?15:30;
function draw(){
 const q=norm(query.value.trim()),v=venue.value,n=size();
 const matches=rows.filter(r=>(!v||r.mic===v)&&(!q||norm([r.name,r.ticker,r.figi,r.shareClassFIGI,r.compositeFIGI,r.venue,r.mic].join(" ")).includes(q)));
 page=Math.max(0,Math.min(page,Math.ceil(matches.length/n)-1));
 $("dir-matches").textContent=available?nf(matches.length)+" matching records":"Reference data unavailable";
 $("dir-page").textContent=matches.length?(page*n+1)+"–"+Math.min(matches.length,(page+1)*n)+" of "+nf(matches.length):available?"No matching reference records":"No verified snapshot available";
 $("dir-prev").disabled=page===0;$("dir-next").disabled=(page+1)*n>=matches.length;
 tbody.innerHTML=matches.slice(page*n,(page+1)*n).map(r=>'<tr><td><strong>'+esc(r.name)+'</strong><small>'+esc(r.ticker)+'</small></td><td>'+esc(r.venue)+'<small>'+esc(r.mic)+'</small></td><td>'+esc(r.figi)+'</td><td>'+esc(identifier(r.shareClassFIGI))+'<small>Composite: '+esc(identifier(r.compositeFIGI))+'</small></td><td><a href="stocks-v2.html?q='+encodeURIComponent(r.ticker)+'">Search monitored stocks ↗</a><small>Reference only · identity not matched</small></td></tr>').join("")||'<tr><td colspan="5">'+(available?"No matching reference records.":"Reference data unavailable; no records inferred.")+'</td></tr>';
}
for(const el of [query,venue])el.addEventListener(el===query?"input":"change",()=>{page=0;draw()});
$("dir-prev").onclick=()=>{page--;draw()};$("dir-next").onclick=()=>{page++;draw()};$("dir-clear").onclick=()=>{query.value="";venue.value="";page=0;draw()};
query.value=(new URLSearchParams(location.search).get("q")||"").slice(0,250);
async function start(){
 try{
  const response=await fetch("data/instrument-directory.json",{credentials:"omit",cache:"no-cache"});if(!response.ok)throw Error("unavailable");const d=await response.json();
  if(!Array.isArray(d.records)||!d.venues||typeof d.venues!=="object"||Array.isArray(d.venues)||d.records.length>100000||d.records.some(r=>!valid(r)))throw Error("invalid reference snapshot");
  rows=d.records;available=true;
  const counts=new Map(),names=new Map();
  for(const r of rows){counts.set(r.mic,(counts.get(r.mic)||0)+1);names.set(r.mic,r.venue);}
  for(const [mic,name] of [...names].sort((a,b)=>a[1].localeCompare(b[1])))venue.append(new Option(name+" · "+mic,mic));
  const stats=Object.entries(d.venues);
  $("dir-records").textContent=nf(rows.length);$("dir-venues").textContent=nf(counts.size);
  $("dir-complete").textContent=nf(stats.filter(([,v])=>v?.status==="ok"&&v.complete===true).length);
  $("dir-partial").textContent=nf(stats.filter(([,v])=>v?.status==="partial").length);
  const mismatch=stats.some(([m,v])=>v?.records!==(counts.get(m)||0))||[...counts.keys()].some(m=>!Object.hasOwn(d.venues,m));
  $("dir-status").textContent="Last collection attempt: "+(d.generated||"not reported")+" · "+(mismatch?"Venue metadata count mismatch; inspect source snapshot.":"Reference snapshot loaded.")+" · "+stats.filter(([,v])=>!["ok","partial"].includes(v?.status)).length+" other collection states.";
  const coverage=$("dir-coverage");
  for(const mic of new Set([...Object.keys(d.venues),...counts.keys()])){
   const v=d.venues[mic],s=document.createElement("article");s.className="dir-venue-card";s.dataset.mic=mic;s.dataset.status=v?.status||"unreported";
   const title=document.createElement("h3");title.textContent=(names.get(mic)||mic)+" · "+mic;
   const n=document.createElement("strong");n.textContent=nf(counts.get(mic)||0);
   const desc=document.createElement("small");desc.textContent=v?.status==="ok"&&v.complete===true?"Completed source traversal":v?.status==="partial"?"Partial collection — retained records possible":String(v?.status||"Unknown collection status");
   const date=document.createElement("small");date.textContent="Checked: "+(v?.checkedAt||"Not reported");
   const button=document.createElement("button");button.type="button";button.className="nk-button nk-button--ghost";button.textContent="Filter venue";button.disabled=!counts.has(mic);button.onclick=()=>{venue.value=mic;page=0;draw();$("dir-heading").scrollIntoView({block:"start"});};
   s.append(title,n,desc,date,button);coverage.append(s);
  }
  $("dir-notice").textContent=typeof d.notice==="string"?d.notice:"Source coverage notice unavailable.";
  $("pg-fresh").lastElementChild.textContent="Source-dated reference data";
 }catch{available=false;rows=[];$("dir-status").textContent="Directory unavailable or invalid; no records inferred.";$("pg-fresh").lastElementChild.textContent="Reference data unavailable";}
 draw();
}
start();
