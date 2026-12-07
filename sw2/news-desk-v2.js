import {drawer} from "./common-v2.js";
// Preserve classic research desk behavior with stricter issuer-evidence labels.
// The original research.js and its classic route remain unchanged.
const $=id=>document.getElementById(id);
const esc=s=>String(s??'').replace(/[&<>"']/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
const validLink=u=>{try{const a=new URL(u);return a.protocol==='https:'&&!a.username&&!a.password?a.href:''}catch{return ''}};
const pct=x=>x==null||!Number.isFinite(Number(x))?'—':(x>0?'+':'')+Number(x).toFixed(2)+'%';
const num=(x,d=2)=>x==null||!Number.isFinite(Number(x))?'—':Number(x).toLocaleString('en-GB',{maximumFractionDigits:d});
const date=x=>{const d=new Date(x);return Number.isFinite(d.getTime())?new Intl.DateTimeFormat('en-GB',{day:'numeric',month:'short',year:'numeric',timeZone:'UTC'}).format(d):'Unknown date'};
const selectOptions=(values,label)=>`<option value="all">${label}</option>`+values.map(v=>`<option value="${esc(v)}">${esc(v)}</option>`).join('');
async function fetchJson(path){const r=await fetch(path+'?v='+Date.now(),{cache:'no-store'});if(!r.ok)throw Error('HTTP '+r.status);return r.json()}
const state={signals:null,context:null,watchlist:[],archive:null,events:null,health:null,licensedPrices:null,history:new Map(),news:[],filtered:[],pageSize:50};
function headline(s){return s.headline||s.english||'Company update'};
function fallbackNews(){const c=state.signals?.companies||[];const out=[];for(const x of c)for(const s of x.stories||[])if(['news','disclosure'].includes(s.kind))out.push({id:s.key||x.ticker+':'+s.url,ticker:x.ticker,name:x.name,sector:x.sector,type:s.kind,headline:headline(s),english:s.english,publisher:s.publisher,url:s.url,published:s.published,match:'unverified',regulatory:s.regulatory});return out}
function showError(msg){$('app').innerHTML=`<div class="notice">${esc(msg)}</div>`}
function archiveNews(){return (state.archive?.items?.length?state.archive.items:fallbackNews()).sort((a,b)=>new Date(b.published)-new Date(a.published))}
async function showNews(){
 let all=archiveNews().slice(0,100);
 const p=new URLSearchParams(location.search),initial=p.get('q')||'';
 const sectors=[...new Set(all.map(x=>x.sector).filter(Boolean))].sort();
 const dates=arr=>[...new Set(arr.map(x=>{const d=new Date(x.published);return Number.isFinite(d.getTime())?d.toISOString().slice(0,10):''}).filter(Boolean))].sort().reverse();
 const days=dates(all);
 $('app').innerHTML=`${!state.archive?.items?.length?'<div class="notice">No saved recent-news index yet. Showing stories from the current market scan.</div>':''}
 <div class="toolbar"><button type="button" id="newsScope" class="sw-soft-btn" aria-pressed="false">Search full local archive</button><span id="newsScopeStatus" role="status" class="muted">Latest 100 updates</span></div>
 <div class="toolbar"><input id="q" type="search" aria-label="Search news" placeholder="Search company, headline, ticker…" value="${esc(initial)}"><select id="sector" aria-label="Industry">${selectOptions(sectors,'All industries')}</select><select id="event" aria-label="Update type"><option value="all">All updates</option><option value="news">News</option><option value="disclosure">Regulatory & filings</option></select><select id="newsDay" aria-label="Publication day"><option value="all">All available days</option>${days.map(d=>`<option value="${esc(d)}">${date(d+'T00:00:00Z')}</option>`).join('')}</select><select id="relevance" aria-label="Issuer association confidence"><option value="relevant">Relevant news</option><option value="all">All including unverified</option><option value="strong">Issuer-confirmed filings</option><option value="mentioned">Company mentioned</option><option value="review">Needs review</option></select><select id="driverTopic" aria-label="Company driver category"><option value="all">All drivers</option><option value="numbers">Numbers</option><option value="prices">Prices</option><option value="operations">Operations</option><option value="potential">Potential</option><option value="risk">Risk</option><option value="unclassified">Not classified</option></select><select id="topic" aria-label="News category"><option value="all">All topics</option><option value="Earnings / results">Earnings</option><option value="Dividends">Dividends</option><option value="M&A">M&amp;A</option><option value="Guidance">Guidance</option><option value="Contracts">Contracts</option><option value="Capital & ownership">Capital &amp; ownership</option><option value="Management">Management</option><option value="General">Other</option></select></div>
 <div class="panel"><div class="panelhead"><h2>Search persistent news database</h2><span class="count">Cloudflare D1 · source-linked metadata</span></div><div class="toolbar"><input type="search" id="d1Ticker" placeholder="Exact symbol, e.g. NOVO-B.CO" aria-label="Search archived ticker"><button type="button" id="d1Search" class="sw-soft-btn">Find ticker updates</button></div><div id="d1Results" class="news-groups"><div class="note">Search the permanent cloud archive by exact ticker. No article content is reproduced.</div></div></div>
 <div class="panel"><div class="panelhead"><h2 id="newsHeading">Latest 100 updates</h2><span class="count" id="newsCount"></span></div><div id="newsGroups" class="news-groups"></div><div class="note">Browse the latest 100 or load the full local archive using the control above. Grouped by UTC day. Relevant news is shown by default; switch to All to inspect uncertain matches. Source links and every raw archived record are preserved.</div></div>
<div class="panel"><div class="panelhead"><h2>Historical news archive</h2><span class="count" id="archiveCount">Checking saved months…</span></div><div class="toolbar"><select id="archiveMonth" aria-label="Archived month"><option value="">Choose a month</option></select><button type="button" id="loadArchive" class="sw-soft-btn">Load month</button></div><div id="archivedResults" class="news-groups"><div class="note">Search older articles by selecting a month. Records are stored as versioned monthly snapshots; use the separate cloud database search for exact tickers.</div></div></div>`;
 const safeDate=x=>{const d=new Date(x);return Number.isFinite(d.getTime())?d.toISOString().slice(0,10):'unknown'};
 const pages=new Map();
 const renderRows=(items,node,max=Infinity,independent=false)=>{
  const query=$('q').value.trim().toLowerCase(),sec=$('sector').value,typ=$('event').value,day=$('newsDay').value,rel=$('relevance').value,topic=$('topic').value,driver=$('driverTopic').value;
  const tags=x=>x.driverVersion===1&&Array.isArray(x.driverTags)?x.driverTags.filter(t=>t&&['numbers','prices','operations','potential','risk'].includes(t.driver)):[];
  const level=x=>x.match==='issuer_code'&&x.sourceIssuer&&x.regulatory===true&&x.relevance==='strong'?'strong':x.match==='name_mentioned'&&x.relevance!=='review'?'mentioned':'review';
  const filtered=items.filter(x=>safeDate(x.published)!=='unknown').filter(x=>independent||((sec==='all'||x.sector===sec)&&(typ==='all'||x.type===typ)&&(day==='all'||safeDate(x.published)===day)&&(topic==='all'||x.category===topic)&&(driver==='all'||(driver==='unclassified'?!tags(x).length:tags(x).some(t=>t.driver===driver)))&&(rel==='all'||(rel==='relevant'?level(x)!=='review'&&!x.duplicateOf:level(x)===rel))&&(!query||[x.ticker,x.name,x.headline,x.english,x.publisher].join(' ').toLowerCase().includes(query)))).slice(0,max);
  const size=matchMedia('(max-width:640px)').matches?6:12,total=Math.max(1,Math.ceil(filtered.length/size));const current=Math.max(1,Math.min(total,pages.get(node)||1));pages.set(node,current);const subset=filtered.slice((current-1)*size,current*size);
  const byDay=new Map();for(const x of subset){const k=safeDate(x.published);if(k==='unknown')continue;if(!byDay.has(k))byDay.set(k,[]);byDay.get(k).push(x)}
  $(node).innerHTML=[...byDay].map(([d,rows])=>`<section class="news-day"><div class="news-day-head"><h3>${esc(date(d+'T00:00:00Z'))}</h3><small>${rows.length} updates</small></div>${rows.map(x=>{const u=validLink(x.url),title=esc(x.headline||x.english||'Company update'),kind=x.type==='disclosure'?'Filing':'News';const match=level(x)==='strong'?'Issuer-confirmed filing':level(x)==='mentioned'?'Named reference, not issuer-verified':'Issuer association requires review';const why=level(x)==='review'&&x.identityReviewReason?' · Review: '+esc(x.identityReviewReason):'';return `<article class="news-item" data-record-id="${esc(x.id||'')}" data-evidence="${esc(level(x))}"><div class="news-item-top"><span class="pill ${kind==='Filing'?'good':''}">${kind}</span><span class="muted">${esc(x.name||x.ticker)} · ${esc(x.ticker)}</span><span class="muted news-item-time">${new Date(x.published).toLocaleTimeString('en-GB',{timeZone:'UTC',hour:'2-digit',minute:'2-digit'})} UTC</span></div><div class="news-item-title">${u?`<a href="${esc(u)}" target="_blank" rel="noopener noreferrer">${title} ↗</a>`:title}</div><div class="news-item-meta">${esc(x.publisher||'Original source')} · ${esc(x.sector||'')} · ${esc(x.category||'General')} · ${match}${why}${tags(x).length?' · Drivers: '+esc(tags(x).map(t=>t.driver).join(', ')):''}${x.duplicateOf?' · Duplicate title':''}</div></article>`}).join('')}</section>`).join('')||'<div class="empty">No articles match the selected filters.</div>';
  if(filtered.length){const list=document.createElement('div');list.className='nd-result-list';list.tabIndex=0;list.setAttribute('role','region');list.setAttribute('aria-label','Scrollable news results');while($(node).firstChild)list.append($(node).firstChild);$(node).append(list);const pager=document.createElement('div');pager.className='sw-v48-pager';pager.setAttribute('aria-label','News result pages');pager.innerHTML='<button class="sw-soft-btn" type="button" data-step="-1" '+(current===1?'disabled':'')+'>Previous</button><span role="status">'+((current-1)*size+1)+'–'+Math.min(current*size,filtered.length)+' of '+filtered.length+' matches</span><button class="sw-soft-btn" type="button" data-step="1" '+(current===total?'disabled':'')+'>Next</button>';pager.addEventListener('click',e=>{const b=e.target.closest('[data-step]');if(!b||b.disabled)return;pages.set(node,current+Number(b.dataset.step));renderRows(items,node,max,independent);$(node).querySelector('[data-step="'+b.dataset.step+'"]:not([disabled])')?.focus()});$(node).appendChild(pager)}
  return filtered.length;
 };
 $('d1Search').addEventListener('click',async()=>{const ticker=$('d1Ticker').value.toUpperCase().trim();if(!/^[A-Z0-9][A-Z0-9.\-]{1,19}$/.test(ticker)){$('d1Results').innerHTML='<div class="notice">Enter one valid exchange ticker.</div>';return}
 $('d1Results').innerHTML='<div class="note">Searching database…</div>';
 try{const r=await fetch('https://stockwatch-research-api.gauchovidar.workers.dev/api/news?ticker='+encodeURIComponent(ticker)+'&limit=100',{cache:'no-store'});if(!r.ok)throw Error('HTTP '+r.status);const d=await r.json();
 const rows=Array.isArray(d.items)?d.items:[]; // Retain original source flags; never promote an inferred association.
 if(!rows.length){$('d1Results').innerHTML='<div class="note">No archived news for this ticker yet.</div>';return}
 pages.set('d1Results',1);renderRows(rows,'d1Results',100,true);
 }catch{$('d1Results').innerHTML='<div class="notice">Cloud archive search unavailable. Local monthly archives still work.</div>'}
 });
 let oldItems=[];
 const render=()=>{$('newsCount').textContent=`${renderRows(all,'newsGroups')} matching · ${all.length} available`;if(oldItems.length)renderRows(oldItems,'archivedResults')};
 let fullArchive=false;
 $('newsScope').addEventListener('click',async()=>{
  const button=$('newsScope'),status=$('newsScopeStatus');button.disabled=true;
  try{
   if(fullArchive){all=archiveNews().slice(0,100);fullArchive=false}
   else{const data=await fetchJson('data/news-archive.json');if(!Array.isArray(data.items)||!data.items.length)throw Error('Archive unavailable');all=data.items.slice().sort((a,b)=>new Date(b.published)-new Date(a.published));fullArchive=true}
   $('newsHeading').textContent=fullArchive?'Search all locally archived news':'Latest 100 updates';
   status.textContent=all.length+' source-linked records';button.textContent=fullArchive?'Return to latest 100':'Search full local archive';button.setAttribute('aria-pressed',String(fullArchive));
   $('sector').innerHTML=selectOptions([...new Set(all.map(x=>x.sector).filter(Boolean))].sort(),'All industries');
   $('newsDay').innerHTML='<option value="all">All available days</option>'+dates(all).map(d=>'<option value="'+esc(d)+'">'+date(d+'T00:00:00Z')+'</option>').join('');
   pages.set('newsGroups',1);render();
  }catch{status.textContent='Local archive temporarily unavailable; current results retained.'}
  finally{button.disabled=false}
 });
 for(const id of ['q','sector','event','newsDay','relevance','topic','driverTopic'])$(id).addEventListener(id==='q'?'input':'change',()=>{pages.set('newsGroups',1);pages.set('archivedResults',1);render()});
 render();
 let index;
 try{index=await fetchJson('data/news-store/index.json')}catch{index=null}
 if(!index?.months?.length){$('archiveCount').textContent='Awaiting first archive scan';return}
 $('archiveCount').textContent=`${index.total} saved article records`;
 $('archiveMonth').innerHTML='<option value="">Choose a month</option>'+index.months.map(x=>`<option value="${esc(x.month)}">${esc(x.month)} · ${x.count} items</option>`).join('');
 $('loadArchive').addEventListener('click',async()=>{const month=$('archiveMonth').value;if(!/^20\d{2}-(0[1-9]|1[0-2])$/.test(month))return;
   $('archivedResults').innerHTML='<div class="note">Loading archived month…</div>';
   try{const item=await fetchJson('data/news-store/'+month+'.json');oldItems=Array.isArray(item.items)?item.items:[];pages.set('archivedResults',1);render();}
   catch{oldItems=[];$('archivedResults').innerHTML='<div class="notice">Could not load the selected archived month.</div>'}
 });
}
const aboutLink=document.querySelector('.sw2-nav a[href="welcome.html"]');if(aboutLink)aboutLink.href="about-v2.html";
const healthLink=document.querySelector('.sw2-nav a[href="health.html"]');if(healthLink)healthLink.href="health-v2.html";
const researchLink=document.querySelector('.sw2-nav a[href="research.html"]');if(researchLink)researchLink.href="research-v2.html";
const productsLink=document.querySelector('.sw2-nav a[href="data-products.html"]');if(productsLink)productsLink.href="data-products-v2.html";
const calendarLink=document.querySelector('.sw2-nav a[href="calendar.html"]');if(calendarLink)calendarLink.href="calendar-v2.html";
const preview=document.querySelector('.sw2-nav a[href="news.html"]');
if(preview){preview.href="news-desk-v2.html";for(const a of document.querySelectorAll(".sw2-nav a[aria-current]")){a.removeAttribute("aria-current");a.classList.remove("active");}preview.classList.add("active");preview.setAttribute("aria-current","page");}
drawer();
for(const a of document.querySelectorAll('.nd-jump a'))a.addEventListener("click",()=>{const el=document.getElementById(a.hash.slice(1));if(el?.tagName==="DETAILS")el.open=true;});
async function start(){
 const [recent,signals,quality]=await Promise.allSettled(["data/news-latest.json","data/signals.json","data/news-quality.json"].map(fetchJson));
 const get=x=>x.status==="fulfilled"?x.value:null;
 state.archive=get(recent);state.signals=get(signals);
 const q=get(quality),a=state.archive,number=x=>Number.isFinite(x)?x.toLocaleString("en-GB"):"—";
 $("nd-latest").textContent=Array.isArray(a?.items)?number(a.items.length):"—";
 $("nd-total").textContent=number(a?.totalStored);
 $("nd-verified").textContent=number(q?.identityTiers?.issuer_verified);
 $("nd-review").textContent=number(q?.identityTiers?.review_candidate);
 $("nd-status").textContent="Latest index: "+(a?.generated||"unavailable")+" · archive identity statistics: "+(q?.generated||"unavailable")+" · stored counts are records, not unique issuers or guaranteed current events.";
 $("pg-fresh").lastElementChild.textContent=a?"Source-dated news":"Recent snapshot unavailable";
 await showNews();
 // Put primary news results before the optional cloud query; retain all controls.
 const app=$("app"),latest=$("newsGroups")?.closest(".panel"),cloud=$("d1Results")?.closest(".panel");if(latest&&cloud)cloud.before(latest);
 for(const id of ["newsGroups","archivedResults","d1Results"]){const el=$(id);if(el){el.setAttribute("role","region");el.setAttribute("aria-label",id==="newsGroups"?"Filtered news":id==="d1Results"?"Persistent archive query results":"Monthly archive results");}}
}
start().catch(()=>{$("nd-status").textContent="News desk sources unavailable; specialist source sections remain separate.";});
