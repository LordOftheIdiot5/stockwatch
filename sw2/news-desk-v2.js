import {closePair, validSession, companyIndex, companyUrl, drawer} from "./common-v2.js";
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
const deskReady = start().catch(()=>{$("nd-status").textContent="News desk sources unavailable; specialist source sections remain separate.";});

// Seven-day public references. Resolve only the source file and zero-based row
// selected by scripts/company_history.py. The regular news desk is independent.
const dayMs = 86400000;
function instant(value) {
  if (typeof value !== "string" || !/^\d{4}-\d\d-\d\d(?:T(?:[01]\d|2[0-3]):\d\d:\d\d(?:\.\d+)?(?:Z|[+-]\d\d:\d\d))?$/.test(value)) return NaN;
  const calendar = value.slice(0,10), t = Date.parse(calendar);
  return Number.isFinite(t) && new Date(t).toISOString().slice(0,10) === calendar ? Date.parse(value) : NaN;
}
function allowed(record, reviewedOn) {
  if (!record || typeof record !== "object" || Array.isArray(record)) return false;
  const denied = ["reviewRequired","requiresReview","reviewOnly","candidate","private","privateOnly","restricted",
    "pendingReview","needsReview","blocked","privateLead","pending","unverified","reviewCandidate","requiresApproval"];
  if (denied.some(k => k in record && record[k] !== false)) return false;
  if (["public","publishable","approved"].some(k => k in record && record[k] !== true)) return false;
  if ("reviewed" in record && record.reviewed !== true && !(reviewedOn && record.reviewed === reviewedOn)) return false;
  if ("review" in record && ![true,"verified","approved","reviewed"].includes(record.review)) return false;
  if ("visibility" in record && record.visibility !== "public") return false;
  return ["status","reviewStatus","publicationStatus","reviewState"].every(k => !(k in record) ||
    ["approved","verified","reviewed","public","published"].includes(record[k]));
}

async function digest(bytes) {
  const sha = await crypto.subtle.digest("SHA-256", bytes);
  return Array.from(new Uint8Array(sha), b => b.toString(16).padStart(2, "0")).join("");
}
async function publicData(file, expected) {
  const response = await fetch("data/" + file, {mode:"same-origin", credentials:"omit", redirect:"error", cache:"no-store"});
  if (!response.ok) throw Error("Source unavailable");
  if (expected === undefined) return response.json();
  const bytes = await response.arrayBuffer();
  if (await digest(bytes) !== expected) throw Error("Source changed");
  return JSON.parse(new TextDecoder("utf-8",{fatal:true}).decode(bytes));
}

function validateIndex(feed, directory, registry) {
  const companies = companyIndex({issuersV1:directory,onboard:registry});
  const end = instant(feed?.throughDate), begin = instant(feed?.fromDate);
  const today = Math.floor(Date.now()/dayMs)*dayMs;
  if (!companies || !allowed(feed) || !allowed(directory) || registry.signed !== true ||
      !Number.isSafeInteger(feed.generation) || feed.generation !== directory.generation ||
      feed.payloadHash !== directory.payloadHash || !/^[a-f0-9]{64}$/.test(feed.payloadHash) ||
      feed.schema !== 1 || !Array.isArray(feed.items) || !Number.isSafeInteger(feed.eligible) ||
      typeof feed.truncated !== "boolean" || feed.eligible < feed.items.length ||
      (!feed.truncated && feed.eligible !== feed.items.length) || !feed.inputs ||
      end - begin !== 6*dayMs || feed.throughDate.length !== 10 || feed.fromDate.length !== 10 ||
      end > today || end < today-dayMs) throw Error("Outdated or inconsistent index");
  const byListing = new Map();
  for (const company of companies) {
    if (!allowed(company) || (company.kind === "listed") === company.id.startsWith("unlisted:")) throw Error("Ambiguous issuer");
    for (const key of company.listingIds.length ? company.listingIds : [company.id]) {
      if (typeof key !== "string" || !key.trim() || key.startsWith("unlisted:") !== (company.kind === "unlisted")) throw Error("Invalid listing");
      byListing.set(key, company);
    }
  }
  const withheld = new Set(feed.items.filter(p => p && !allowed(p)).map(p => p.id));
  return {byListing, begin, end, withheld};
}

function sourceKind(row, file) {
  if (file.startsWith("news-")) {
    if (row.identityTier === "issuer_verified" && row.type === "disclosure") return "issuer_disclosure";
    if (row.identityTier === "named_reference") return "named_mention";
  } else if (file === "unlisted-news-reviewed-n41.json") {
    if ("identityTier" in row && !["reviewed","issuer_verified"].includes(row.identityTier)) return null;
    if ((row.tier === "issuer announcement" && row.dateType === "announcement date") ||
        (row.tier === "issuer publication" && row.dateType === "publication date")) return "issuer_disclosure";
  } else if (row.tier === "named reference" && row.dateType === "reported publication time" &&
      (!("identityTier" in row) || row.identityTier === "named_reference") &&
      row.url.startsWith("https://news.google.com/rss/articles/")) return "named_mention";
  return null;
}

async function verifyStory(index, pointer, row) {
  if (index.withheld.has(pointer.id) || !allowed(pointer) || !allowed(row) || row.routine || row.duplicate || row.duplicateOf ||
      row.relevance === "review" || typeof row.url !== "string" || row.url.length > 1024 ||
      /[\s\\<>"\x00-\x1f]/.test(row.url) || !validLink(row.url)) return null;
  const listed = pointer.file.startsWith("news-"), raw = listed ? row.ticker : row.company;
  if (typeof raw !== "string") return null;
  const company = index.byListing.get(listed ? raw : "unlisted:" + raw);
  const kind = sourceKind(row, pointer.file);
  const published = instant(listed ? row.published : row.date);
  if (!company || company.id !== pointer.companyId || !kind || kind !== pointer.kind ||
      published !== instant(pointer.published) || published < index.begin ||
      published >= index.end + dayMs || published > Date.now()) return null;
  const link = new URL(row.url);
  if (link.port || !/^https:\/\/[^@/?#]+(?:[/?#]|$)/i.test(row.url)) return null;
  // Match the publisher's ASCII-escaped [issuer, source] key, ignoring URL fragments.
  const source = row.url.replace(/^https:\/\/[^/?#]+/i, "https://" + link.hostname).split("#")[0];
  const key = JSON.stringify([company.id,source]).replace(/[^\x20-\x7e]/g,
    ch => "\\u"+ch.charCodeAt(0).toString(16).padStart(4,"0"));
  if ((await digest(new TextEncoder().encode(key))).slice(0,32) !== pointer.id) return null;
  const title = listed ? row.headline : row.title;
  if (typeof title !== "string" || !title.trim()) return null;
  const exact = listed && kind === "issuer_disclosure" && eligible(company) && eligible(row) && eligible(pointer) &&
    row.match === "issuer_code" && row.relevance === "strong" && row.name && exactSource(row,link) &&
    (!row.listingId || row.listingId === raw) && (!row.companyId || row.companyId === company.id);
  return {id:pointer.id, company, kind, published, title, source:link.href, publisher:row.publisher || link.hostname,
    listing:exact ? raw : null, name:row.name, feed:row.sourceFeed, timed:listed && row.published.length > 10};
}


// Only the registered listing carried by the source row can supply a
// comparison. The issuer's primary share may be a different security.
function eligible(row) {
  return allowed(row) && !row.duplicateOf &&
    ["duplicate","held","rejected","requiresVerification","stale","retained"].every(k => !(k in row) || row[k] === false);
}

function exactSource(row,link) {
  if (row.sourceDomain !== link.hostname) return false;
  if (row.sourceFeed === "newsweb") {
    return link.hostname === "newsweb.oslobors.no" && /^\/message\/\d+$/.test(link.pathname) &&
      row.publisher === "Oslo NewsWeb" && row.ticker === row.sourceIssuer + ".OL";
  }
  if (row.sourceFeed === "sec_edgar" && link.hostname === "www.sec.gov" && row.publisher === "SEC EDGAR") {
    const path = link.pathname.match(/^\/Archives\/edgar\/data\/(\d+)\//);
    return path && /^\d{10}$/.test(row.sourceIssuer) && path[1].padStart(10,"0") === row.sourceIssuer;
  }
  return false;
}

function marketContext(story, signals) {
  if (story.company.kind === "unlisted") return "Unlisted company · no exchange price";
  if (!story.listing) return "";
  const unavailable = "No verified close for this listing and publication date";
  if (!eligible(signals) || !Array.isArray(signals.companies)) return unavailable;
  const matches = signals.companies.filter(r => r?.ticker === story.listing);
  const r = matches[0];
  if (matches.length !== 1 || !eligible(r) || !eligible(r.previous) || !closePair(r) ||
      typeof r.changePct !== "number" || ("comparisonEligible" in r && r.comparisonEligible !== true) ||
      r.name !== story.name || (r.listingId && r.listingId !== story.listing) ||
      [r,r.previous].some(x => "volume" in x && !(Number.isFinite(x.volume) && x.volume > 0))) return unavailable;

  // The verified filing feeds cover Oslo NewsWeb and US EDGAR. Use the
  // venue clock, never the reader's timezone or a different day's close.
  const oslo = r.exchange === "Oslo" && story.listing.endsWith(".OL") && r.currency === "NOK";
  const us = ["NYSE","NasdaqGS","NasdaqGM","NasdaqCM"].includes(r.exchange) && r.currency === "USD";
  if (!(oslo || us) || !story.timed || (oslo ? story.feed !== "newsweb" : story.feed !== "sec_edgar")) return unavailable;
  const clock = new Intl.DateTimeFormat("sv-SE", {timeZone:oslo ? "Europe/Oslo" : "America/New_York",
    year:"numeric",month:"2-digit",day:"2-digit",hour:"2-digit",minute:"2-digit",hourCycle:"h23"});
  const local = clock.format(story.published);
  const observed = instant(r.priceObservedAt), scan = instant(signals.generated);
  if (local.slice(0,10) !== r.date || ![observed,scan].every(Number.isFinite) ||
      !(r.priceObservedAt.length > 10 && signals.generated.length > 10) ||
      scan > Date.now() || observed > scan || scan - observed > dayMs ||
      Date.now() - observed > 2*dayMs || Date.now() - instant(r.date) > 3*dayMs ||
      instant(r.date) - instant(r.previous.date) > 7*dayMs ||
      ![1,2,3,4,5].includes(new Date(r.date).getUTCDay())) return unavailable;
  // Conservative publication cutoff for possible short sessions. Labels give
  // a comparison window rather than claiming an official exchange timetable.
  const short = us ? /-(?:07-0[123]|11-(?:2[3-9]|30)|12-24)$/.test(r.date) :
    /-(?:03|04|12-(?:24|25|26|31))/.test(r.date);
  const cutoff = short ? "12:00" : oslo ? "16:25" : "16:00";
  if (local.slice(-5) >= cutoff || story.published > observed)
    return "Published after the comparison window · earlier move withheld";
  if (clock.format(observed) < r.date + " " + (oslo ? "16:25" : "16:00")) return unavailable;
  return r.ticker + " · " + date(r.date) + " close " + pct(r.changePct) + " vs " + date(r.previous.date) +
    " · published " + local.slice(-5) + " " + (oslo ? "Oslo" : "New York") + " time";
}

function relationshipLink(story, graph) {
  if (!story.listing || !eligible(graph) || graph.schemaVersion !== 1 || !Array.isArray(graph.entities) ||
      !Array.isArray(graph.relationships) || !validSession(graph.compiledOn)) return "";
  const entities = graph.entities.filter(e => e?.listingId === story.listing);
  if (entities.length !== 1 || !eligible(entities[0])) return "";
  const id = entities[0].id;
  const unique = key => {
    const rows = graph.entities.filter(e => e?.id === key);
    return rows.length === 1 && eligible(rows[0]) && /^[a-z0-9-]+$/.test(key);
  };
  if (!unique(id) || !entities[0].name || ["profileId", "memberId"].some(k => entities[0][k] && entities[0][k] !== story.listing)) return "";
  const matches = graph.relationships.filter(r => {
    if (!r || (r.from !== id && r.to !== id) || r.from === r.to) return false;
    const {status, ...permissions} = r; // transaction status is distinct from publication clearance
    return eligible(permissions) && /^(reported_(supplier|contract|investment|financing|order|ownership|partner|role|acquisition|repayment|cooperation|joint_ownership|completed_issuance|signed_facility)|announced_(investment|collaboration|extension)|historical_(reported_order|holding|formation)|signed_(syndicate|pending_close|at_announcement)|completed|completed_at_disclosure|award_announced|project_supply_award|conditional_commitment|alliance_member)$/.test(status) &&
      ["service_contract","supplies","supply_contract","partnership","acquisition","asset_transfer",
       "equity_investment","financing","debt_repayment","arrangement"].includes(r.type) &&
      typeof r.subject === "string" && r.subject.trim() && r.evidenceStatus === "issuer_disclosed" && r.actualCashFlow === false &&
      unique(r.from === id ? r.to : r.from) && typeof r.id === "string" && /^[-A-Za-z0-9._:]{1,140}$/.test(r.id) &&
      graph.relationships.filter(e => e?.id === r.id).length === 1 && validLink(r.sourceUrl) && r.sourceLocator &&
      validSession(r.disclosedOn) && validSession(r.reviewedOn) && r.disclosedOn <= r.reviewedOn &&
      r.reviewedOn <= graph.compiledOn && instant(r.reviewedOn) <= story.published;
  }).sort((a,b) => b.disclosedOn.localeCompare(a.disclosedOn));
  const link = matches[0];
  if (!link) return "";
  const params = new URLSearchParams({company:story.listing, disclosure:link.id});
  return '<a href="intelligence-map/?' + esc(params) + '">Company relationship · disclosed ' + date(link.disclosedOn) + '</a>';
}

function storyContext(x, graph) {
  const market = marketContext(x, state.signals), network = relationshipLink(x, graph);
  if (!market && !network) return "";
  return '<aside class="nd-market" aria-label="Company context">' +
    (market ? '<span>' + esc(market) + '</span>' : '') + network + '</aside>';
}

// This separate link is editorial navigation, never attribution for the headline.
function sectorContext(context, sector) {
  if (!sector || context?.schemaVersion !== 1 || !allowed(context) || !Array.isArray(context.rules)) return "";
  const routes = new Map([
    ["Maritime markets", "shipping.html"],
    ["Oil and energy markets", "commodities.html"],
    ["Power system context", "commodities.html"],
    ["Interest-rate context", "commodities.html"],
    ["Trade and macro context", "commodities.html"]
  ]);
  const rule = context.rules.find(r => allowed(r) && Array.isArray(r.sectors) && r.sectors.includes(sector) &&
    routes.has(r.label) && routes.get(r.label) === r.href);
  if (!rule) return "";
  return `<aside class="nd-context">Nordl sector research · ${esc(sector)} · <a href="${rule.href}">${esc(rule.label)}</a></aside>`;
}

async function startBrief() {
  const [feed, directory, registry] = await Promise.all(["company-intelligence-v1.json","company-directory-v1.json",
    "onboarding-registry.json"].map(file => publicData(file)));
  const index = validateIndex(feed, directory, registry);
  const context = await publicData("intelligence-context.json").catch(() => null);
  const failures = new Set();
  const sources = new Map([
    ["Monitored filings and news", ["news-store"]],
    ["Wider reporting", ["news-universe"]],
    ["Unlisted companies", ["unlisted-news-reviewed-n41.json","unlisted-news-latest-n41.json"]]
  ]);
  const stories = new Map(), periods = [...new Set([feed.fromDate.slice(0,7), feed.throughDate.slice(0,7)])];
  const status = $("briefStatus"), query = $("briefQuery"), kind = $("briefKind"), more = $("briefMore");
  let shown = 4, graph, graphRequest;
  function draw() {
    const filter = query.value.trim().toLowerCase();
    const rows = [...stories.values()].filter(x => (!kind.value || x.kind === kind.value) &&
      [x.company.name, x.company.id, x.title].some(v => v.toLowerCase().includes(filter)))
      .sort((a,b) => b.published-a.published || a.id.localeCompare(b.id));
    $("briefControls").hidden = !stories.size;
    $("briefCount").textContent = stories.size ? `${rows.length} matching items · ${new Set(rows.map(x=>x.company.id)).size} companies in loaded sources` : "";
    $("briefResults").innerHTML = rows.slice(0,shown).map(x =>
      `<article class="nd-story" data-kind="${x.kind}"><div><a href="${companyUrl(x.company.id)}">${esc(x.company.name)}</a>` +
      `<small>${esc(date(x.published))} · UTC</small></div><div><h3><a href="${esc(x.source)}" target="_blank" rel="noopener noreferrer">${esc(x.title)} ↗</a></h3>` +
      `<small>${x.kind === "issuer_disclosure" ? "Issuer disclosure" : "Reported mention"} · ${esc(x.publisher)}</small></div>${storyContext(x,graph)}${sectorContext(context,x.company.sector)}</article>`).join("");
    more.hidden = shown >= rows.length;
  }
  $("briefDates").textContent = feed.fromDate + " to " + feed.throughDate + " UTC";
  query.addEventListener("input", () => { shown = 4; draw(); });
  kind.addEventListener("change", () => { shown = 4; draw(); });
  more.addEventListener("click", () => { shown += 8; draw(); });
  for (const [label,paths] of sources) {
    const files = paths.flatMap(path => path.startsWith("news-") ? periods.map(m => path+"/"+m+".json") : [path]);
    const pointers = feed.items.filter(p => p && files.includes(p.file));
    if (!pointers.length) continue;
    const button = document.createElement("button");
    button.type = "button";
    button.textContent = "Check " + label.toLowerCase();
    $("briefSources").append(button);
    button.addEventListener("click", async () => {
      button.disabled = true;
      button.textContent = label + " · checking…";
      let failed = false;
      const verified = new Set();
      for (const file of files) {
        const batch = pointers.filter(p => p.file === file);
        if (!batch.length) continue;
        try {
          const {status: availability, ...info} = feed.inputs[file];
          if (availability !== "available" || !allowed(info) || !/^[a-f0-9]{64}$/.test(info.sha256) ||
              !Number.isFinite(instant(info.sourceDate)) || instant(info.sourceDate) < index.begin || instant(info.sourceDate) > index.end) throw Error();
          const doc = await publicData(file, info.sha256);
          const review = file === "unlisted-news-reviewed-n41.json" ? info.sourceDate : undefined;
          if (!allowed(doc, review) || !Array.isArray(doc.items)) throw Error();
          for (const p of batch) {
            if (!Number.isSafeInteger(p.row) || p.row < 0) { failed = true; continue; }
            const result = await verifyStory(index, p, doc.items[p.row]);
            if (result) {
              const prior = stories.get(result.id);
              if (!prior) stories.set(result.id, result);
              else if (prior.listing !== result.listing || prior.published !== result.published || prior.name !== result.name || prior.title !== result.title) prior.listing = null;
              verified.add(result.id);
            }
            else failed = true;
          }
        } catch { failed = true; }
      }
      if ([...stories.values()].some(s => s.listing)) {
        graphRequest ??= publicData("company-relationships.json").catch(() => null);
        [graph] = await Promise.all([graphRequest, deskReady]);
      }
      if (failed) failures.add(label);
      else failures.delete(label);
      button.textContent = label + (failed ? verified.size ? " · partial, retry" : " · unavailable, retry" : " · checked");
      button.disabled = !failed;
      status.textContent = failures.size ? "Some references could not be verified and are hidden. The monitored archive remains separate." :
        "Showing checked sources only." + (feed.truncated ? " The published index is partial." : "");
      draw();
    });
  }
  $("briefActions").hidden = !$("briefSources").childElementCount;
  status.textContent = $("briefActions").hidden ? "No references available in this index." :
    "Choose a source to read the matching headlines." + (feed.truncated ? " The published index is partial." : "");
}
startBrief().catch(() => {
  $("briefStatus").textContent = "Weekly references unavailable or out of date. Use the monitored archive below.";
});
