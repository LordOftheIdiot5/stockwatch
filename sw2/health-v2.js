import {drawer,loadAll} from "./common-v2.js";
const nextRoutes={"news.html":"news-desk-v2.html","calendar.html":"calendar-v2.html","data-products.html":"data-products-v2.html","research.html":"research-v2.html","health.html":"health-v2.html","welcome.html":"about-v2.html"};
for(const a of document.querySelectorAll(".sw2-nav a")){const h=a.getAttribute("href");if(nextRoutes[h])a.href=nextRoutes[h];if(h==="health.html"){for(const b of document.querySelectorAll(".sw2-nav a[aria-current]")){b.removeAttribute("aria-current");b.classList.remove("active");}a.classList.add("active");a.setAttribute("aria-current","page");}}
drawer();
const $=id=>document.getElementById(id);
const esc=s=>String(s??'').replace(/[&<>"']/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
const validLink=u=>{try{const a=new URL(u);return a.protocol==='https:'&&!a.username&&!a.password?a.href:''}catch{return ''}};
const pct=x=>x==null||!Number.isFinite(Number(x))?'—':(x>0?'+':'')+Number(x).toFixed(2)+'%';
const num=(x,d=2)=>x==null||!Number.isFinite(Number(x))?'—':Number(x).toLocaleString('en-GB',{maximumFractionDigits:d});
const date=x=>{const d=new Date(x);return Number.isFinite(d.getTime())?new Intl.DateTimeFormat('en-GB',{day:'numeric',month:'short',year:'numeric',timeZone:'UTC'}).format(d):'Unknown date'};
const selectOptions=(values,label)=>`<option value="all">${label}</option>`+values.map(v=>`<option value="${esc(v)}">${esc(v)}</option>`).join('');
async function fetchJson(path){const r=await fetch(path+'?v='+Date.now(),{cache:'no-store'});if(!r.ok)throw Error('HTTP '+r.status);return r.json()}
const state={signals:null,context:null,watchlist:[],archive:null,events:null,health:null,licensedPrices:null,history:new Map(),news:[],filtered:[],pageSize:50};

function showHealth(){const h=state.health;if(!h){$('app').textContent='Scanner health snapshot unavailable; no coverage counts inferred.';return}const _unused=0,days=x=>x==null||!Number.isFinite(+x)?'Unknown':num(x,1)+' hours',age=h.latestScan?(Date.now()-Date.parse(h.latestScan))/3600000:NaN;
 const counts=`<div class="statgrid"><div class="stat"><small>Hourly scanner listings</small><strong>${num(h.tracked,0)}</strong></div><div class="stat"><small>Priced listings</small><strong>${num(h.priced,0)}</strong></div><div class="stat"><small>Missing quotes</small><strong>${num(Array.isArray(h.missing)?h.missing.length:null,0)}</strong></div><div class="stat"><small>Latest scan age</small><strong>${days(age)}</strong></div></div>`;
 const f=h.priceFreshness,eq=f?.equities||{},freshness=f?`<div class="panel"><div class="panelhead"><h2>Completed-session price coverage</h2><span class="pill ${f.status==='coverage_ok'?'good':'warn'}">${esc(f.status==='coverage_ok'?'Coverage target met':'Degraded or unknown')}</span></div><div class="statuslist"><div class="statusline"><b>Comparison date</b><span>${esc(f.comparisonDate)}</span></div><div class="statusline"><b>Comparable equities</b><span>${num(eq.comparable,0)} / ${num(f.total,0)}</span></div><div class="statusline"><b>Older / no volume / unconfirmed / unavailable</b><span>${num(eq.older,0)} / ${num(eq.no_volume,0)} / ${num(eq.unconfirmed,0)} / ${num(eq.unavailable,0)}</span></div><div class="statusline"><b>Comparable A/B pairs</b><span>${num(f.comparablePairs,0)} / ${num(f.reportedPairs,0)}</span></div></div><div class="note">${esc(f.method)} · calculated ${date(h.generated)}. Scanner success is not price freshness.</div></div>`:'<div class="notice">Session freshness assessment unavailable; do not infer current prices from scanner status.</div>';
 const missing=(h.missing||[]).map(c=>`<tr><td>${esc(c.name||c.ticker)}</td><td class="mono">${esc(c.ticker)}</td><td>${esc(c.exchange||'')}</td><td><span class="pill warn">Quote unavailable</span></td></tr>`).join('')||'<tr><td colspan="4">'+(Array.isArray(h.missing)?'No missing companies reported in this scanner scope.':'Missing-price list unavailable.')+'</td></tr>';
 const exchange=(h.exchanges||[]).map(x=>`<tr><td>${esc(x.name)}</td><td>${x.priced}</td><td>${x.total}</td><td>${x.missing?`<span class="pill warn">${x.missing} missing</span>`:'<span class="pill good">Complete</span>'}</td></tr>`).join('');
 const statuses=Object.entries(h.sourceStatus||{}).map(([n,v])=>{const m=(h.sourceRequests||{})[n];const status={not_instrumented:'Not instrumented',not_observed:'Not requested this scan',requests_ok:'Requests succeeded',request_errors:'Partial request failures',requests_failed:'All requests failed'}[v]||v;const counts=Number.isInteger(m?.requests)?` · ${num(m.succeeded,0)}/${num(m.requests,0)} responses · ${num(m.failed,0)} failures · last success ${m.lastSuccessAt||'not recorded'} · last failure ${m.lastFailureAt||'not recorded'}`:'';return `<div class="statusline"><b>${esc(n)}<small style="display:block;color:var(--muted);font-weight:400">${esc(counts)}</small></b><span class="pill ${v==='requests_ok'?'good':['request_errors','requests_failed'].includes(v)?'warn':''}">${esc(status)}</span></div>`}).join('');
 $('app').innerHTML=`${Number.isFinite(age)&&age>24?'<div class="notice">The latest scan is more than 24 hours old. Do not treat quotes below as current.</div>':''}${counts}${freshness}<div class="panel"><div class="panelhead"><h2>Exchange quote coverage</h2><span class="count">Hourly scanner scope only</span></div><div class="tablewrap"><table><thead><tr><th>Exchange</th><th>Priced</th><th>Tracked</th><th>Status</th></tr></thead><tbody>${exchange}</tbody></table></div></div><div class="panel"><div class="panelhead"><h2>Missing company prices</h2><span class="count">Never silently excluded</span></div><div class="tablewrap"><table><thead><tr><th>Company</th><th>Ticker</th><th>Exchange</th><th>Issue</th></tr></thead><tbody>${missing}</tbody></table></div></div><div class="panel"><div class="panelhead"><h2>Source-level monitoring</h2><span class="count">No false healthy indicators</span></div><div class="statuslist">${statuses}</div><div class="note">${esc(h.caveat||'Individual upstream feed status is unavailable until source-level telemetry is installed.')}</div></div><div class="panel"><div class="panelhead"><h2>Data coverage &amp; research provenance</h2><span class="count">Coverage is not a pricing licence</span></div><div class="statuslist"><div class="statusline"><b>News relevance</b><span>${num(h.newsQuality?.relevant,0)} relevant · ${num(h.newsQuality?.review,0)} to review · ${num(h.newsQuality?.duplicates,0)} duplicates</span></div><div class="statusline"><b>Freight routes</b><span>${num(h.freightRoutes?.licensedHistories,0)} / ${num(h.freightRoutes?.cataloged,0)} licensed histories</span></div><div class="statusline"><b>A/B spread observations</b><span>${num(h.abRatios?.sessionPairs,0)} pairs with verified session indicators</span></div></div><div class="note">Original files and historical observations are source-linked. A successful scanner run does not guarantee complete upstream data or public redistribution rights. <a href="data/dataset-catalog.json" target="_blank" rel="noopener noreferrer">Dataset index ↗</a> · <a href="data/source-registry.json" target="_blank" rel="noopener noreferrer">Source registry ↗</a></div></div><p class="tagline">Latest scan: ${date(h.latestScan)} · Market context age: ${days(state.context?.generated?(Date.now()-Date.parse(state.context.generated))/3600000:NaN)} · This status page is descriptive, not an uptime guarantee.</p>`}
async function loadOfficialSourceHealth(){
 const body=$('officialStatusBody');
 const responses=await Promise.allSettled([fetchJson('data/open-data.json'),fetchJson('data/registered-source-status.json'),fetchJson('data/economic-feeds.json'),fetchJson('data/shipping-open.json'),fetchJson('data/shipping-ports.json'),fetchJson('data/shipping-connectivity.json')]);
 const source=responses[0].status==='fulfilled'?responses[0].value:null;
 const registered=responses[1].status==='fulfilled'?responses[1].value:null;
 const economic=responses[2].status==='fulfilled'?responses[2].value:null;
 const shipping=responses[3].status==='fulfilled'?responses[3].value:null;
 const portTraffic=responses[4].status==='fulfilled'?responses[4].value:null;
 const liner=responses[5].status==='fulfilled'?responses[5].value:null;
 if(!source&&!registered&&!economic){body.textContent='Official-source import has not run yet. Scanner and news data remain independent.';return}
 const names={norges_bank:'Norges Bank',ecb:'European Central Bank',eurostat:'Eurostat',world_bank:'World Bank',finanstilsynet:'Finanstilsynet shorts',gleif:'GLEIF LEI',brreg:'Brønnøysundregistrene',openfigi:'OpenFIGI',entsoe:'ENTSO-E Transparency'};
 const safeStatus=s=>String(s||'not_checked').replace(/_/g,' ');
 const sourceRows=(source?.sources||[]).map(x=>({name:names[x.id]||x.name||x.id,status:x.status,
    detail:x.records!=null?x.records+' observations':x.candidates!=null?x.candidates+' unverified identity candidates':x.error||'',
    url:x.documentation,last:x.lastSuccessAt,license:x.license}));
 for(const [id,v] of Object.entries(registered?.sources||{})){
  sourceRows.push({name:names[id]||id,status:v.status,
    detail:id==='openfigi'?(v.candidateCount??'unknown')+' possible FIGI matches (not issuer-verified)':
      id==='entsoe'?(v.status==='error'?('HTTP '+(v.httpStatus||'—')+' · '+(v.diagnostic||v.errorType||'upstream error')):((v.pointsChecked??'unknown')+' points checked privately (no rates published)')):'',
    url:v.sourceUrl,last:v.lastSuccessAt||v.lastSuccess||null,license:id==='entsoe'?'Raw observations withheld pending item-specific permission':'OpenFIGI reference identifiers'});
 }
 for(const [id,v] of Object.entries(economic?.sources||{})){
  sourceRows.push({name:id==='fred'?'FRED / Federal Reserve':id==='eia'?'US Energy Information Administration':id,
    status:v.status,detail:(v.records??'unknown')+' of '+(v.expected??'unknown')+' official series'+(v.errors?.length?' · '+v.errors.length+' source issues':''),
    url:v.sourceUrl,last:v.lastSuccessAt,
    license:'Official government-origin indicators; verify per-series reuse permissions'});
 }
 if(shipping?.source){
  const item=shipping.source;
  sourceRows.push({name:'USDA ocean-grain shipping indices',status:item.status,
    detail:(shipping.series||[]).length+' weekly index series (2017=100); NOT voyage-rate prices',
    url:item.sourceUrl,last:item.lastSuccessAt,
    license:'USDA AMS attributed aggregate indices; underlying source limitations apply'});
 }
 if(portTraffic?.source){
  const item=portTraffic.source;
  sourceRows.push({name:'World Bank annual container-port throughput',status:item.status,
    detail:(portTraffic.series||[]).length+' annual country / world TEU series; NOT freight prices',
    url:item.sourceUrl,last:item.lastSuccessAt,
    license:'CC BY 4.0 — World Bank WDI / UNCTAD; source attribution required'});
 }
 if(liner?.source){
  const item=liner.source;
  sourceRows.push({name:'UNCTAD monthly liner connectivity',status:item.status,
    detail:(liner.series||[]).length+' monthly economy connectivity series; NOT voyage freight rates',
    url:item.sourceUrl,last:item.lastSuccessAt,license:'UNCTADstat · CC BY 3.0 IGO; attribution required'});
 }
 sourceRows.push({name:'IMF PortWatch maritime activity',status:'permission_required',
   detail:'Public API exists; commercial reuse and systematic download are disabled pending written approval',
   url:'https://www.imf.org/en/About/copyright-and-terms',last:null,
   license:'IMF copyright terms: permission required for commercial reuse'});
 const statusHtml=sourceRows.map(x=>{
  const u=validLink(x.url);
  const cls=x.status==='ok'?'good':x.status==='error'||x.status==='partial_error'?'warn':'';
  return '<tr><td><b>'+esc(x.name)+'</b><small>'+esc(x.license||'')+'</small></td>'+
    '<td><span class="pill '+cls+'">'+esc(safeStatus(x.status))+'</span></td>'+
    '<td>'+esc(x.detail||'—')+'</td>'+
    '<td>'+esc(x.last?date(x.last):'Not yet')+'</td>'+
    '<td>'+(u?'<a href="'+esc(u)+'" target="_blank" rel="noopener noreferrer">Documentation ↗</a>':'—')+'</td></tr>'
 }).join('');
 body.innerHTML='<p>Statistical sources are independent of stock prices, shipping-rate licensing and the main market scan. Preserved old observations can be stale if a provider fails.</p>'+
 '<div class="tablewrap"><table><thead><tr><th>Provider</th><th>Import status</th><th>Details</th><th>Last success</th><th>Source</th></tr></thead><tbody>'+
 statusHtml+'</tbody></table></div>'+
 '<p class="note">Official data updated '+esc(source?.generated?date(source.generated):'not yet')+
 ' · '+((source?.series?.length||0)+(economic?.series?.length||0))+' dated indicator series · issuer matches are candidates until externally verified.'+
 ' <a href="data/open-data.json" target="_blank" rel="noopener noreferrer">Download source-linked observations ↗</a></p>';
}
const fmt=x=>Number.isSafeInteger(x)&&x>=0?x.toLocaleString("en-GB"):"—";
const ratio=(a,b)=>fmt(a)+" / "+fmt(b);
const el=(tag,t)=>{const n=document.createElement(tag);if(t!==undefined)n.textContent=t;return n};
const validCount=x=>Number.isSafeInteger(x)&&x>=0;
function issue(host,title,detail,href){const a=el("article");a.className="dh-issue";a.append(el("strong",title),el("p",detail));if(href){const l=el("a","Inspect evidence ↗");l.href=href;a.append(l)}host.append(a);}
async function probe(buttonId,statusId,url,project){const button=$(buttonId),status=$(statusId);button.disabled=true;status.textContent="Checking existing endpoint…";try{const r=await fetch(url,{cache:"no-store",signal:AbortSignal.timeout(12000)});if(!r.ok)throw Error("HTTP "+r.status);status.textContent=project(await r.json());}catch{status.textContent="Endpoint unavailable or unexpected response. Stored snapshots remain independent.";}finally{button.disabled=false}}
$("dh-coverage-check").onclick=()=>probe("dh-coverage-check","dh-coverage-result","https://stockwatch-nasdaq-display.gauchovidar.workers.dev/coverage-summary-v2",d=>{if(!validCount(d.covered)||!validCount(d.universe)||d.covered>d.universe)throw Error("coverage");return ratio(d.covered,d.universe)+" listings covered · endpoint response checked "+new Date().toISOString()+" · source observation dates may differ; not certified daily closes."});
$("dh-d1-check").onclick=()=>probe("dh-d1-check","d1ArchiveStatus","https://stockwatch-research-api.gauchovidar.workers.dev/api/health",d=>{if(d.status!=="ok"||!validCount(d.articles))throw Error("health");return fmt(d.articles)+" archived articles · "+(d.articles?"database populated":"connected, ingestion incomplete")+" · response checked "+new Date().toISOString()});
async function start(){
 const d=await loadAll({health:"data/source-health.json",daily:"data/daily-price-coverage-v105.json",index:"data/research-index.json",events:"data/events.json",history:"data/history-coverage.json",archive:"data/news-store/index.json",context:"data/context.json"});
 const h=d.health,f=h?.priceFreshness,eq=f?.equities,s=d.daily?.summary,rows=Array.isArray(d.index?.datasets)?d.index.datasets:null,req=h?.sourceRequests,failures=req&&typeof req==="object"?Object.values(req).filter(x=>validCount(x.failed)&&x.failed>0):null;
 $("dh-scan").textContent=ratio(h?.priced,h?.tracked);$("dh-session").textContent=ratio(eq?.comparable,f?.total);$("dh-failures").textContent=failures?fmt(failures.length):"—";$("dh-index").textContent=rows?fmt(rows.length):"—";
 const stamp=x=>Number.isFinite(Date.parse(x))?new Date(x).toISOString().slice(0,16).replace("T"," ")+" UTC":"unavailable";$("dh-status").title="Scanner "+(h?.generated||"unavailable")+" · daily audit "+(d.daily?.generated||"unavailable")+" · index "+(d.index?.generated||"unavailable");$("dh-status").textContent="Scanner health: "+stamp(h?.generated)+" · baseline audit: "+stamp(d.daily?.generated)+" · research index: "+stamp(d.index?.generated);
 $("pg-fresh").lastElementChild.textContent=h?"Source-dated diagnostics":"Scanner health unavailable";
 $("dh-daily-stamp").textContent="Baseline audit generated "+(d.daily?.generated||"unavailable")+" · "+fmt(s?.listings)+" listing scope.";
 const host=$("dh-issues");host.replaceChildren();
 if(!h)issue(host,"Scanner snapshot unavailable","No scanner coverage or request health inferred.","#app");
 if(validCount(eq?.unconfirmed)&&eq.unconfirmed)issue(host,"Session evidence requires review",fmt(eq.unconfirmed)+" unconfirmed against "+(f.comparisonDate||"unknown comparison date")+". Newer observations may be outside the conservative closed-session comparison.","#venuePriceEvidence");
 if(validCount(s?.missingPrice)&&s.missingPrice)issue(host,"Baseline daily-price coverage gap",ratio(s.missingPrice,s.listings)+" without a price in the baseline audit only; expanded exchange coverage is separate.","#dailyPriceCoverage");
 if(req)for(const [name,r] of Object.entries(req))if(validCount(r.failed)&&r.failed>0)issue(host,name+" request failures",ratio(r.failed,r.requests)+" failed · last failure "+(r.lastFailureAt||"not recorded"),"#app");
 if(rows){const bad=rows.filter(r=>["stale","unavailable","retained","not_reported","error","partial_error"].includes(r.status));if(bad.length)issue(host,"Research source coverage gaps",fmt(bad.length)+" index entries with retained, stale, unavailable, not reported or error status. Inspect individual collection state.","data-products-v2.html#dpInventory");}else issue(host,"Research index unavailable","No dataset totals inferred.","data-products-v2.html");
 if(!Array.isArray(d.events?.items))issue(host,"Forward calendar unavailable","No upcoming dates inferred.","calendar-v2.html");else if(!d.events.items.length)issue(host,"Forward calendar empty","No stored upcoming event records in the snapshot; issuer coverage not established.","calendar-v2.html");
 if(d.history?.licensedEquityHistory?.series===0)issue(host,"Licensed equity history gap","Zero licensed equity historical series in the historical audit. Current observations are separate.","research-v2.html#history-evidence");
 if(!host.children.length)host.append(el("p","No attention findings from the checked rules; this is not an all-systems health certification."));
 $("dh-archive").textContent=Array.isArray(d.archive?.months)?"Git monthly archive: "+fmt(d.archive.total)+" records across "+fmt(d.archive.months.length)+" month partitions · "+(d.archive.generated||"undated"):"Git monthly archive index unavailable.";
 state.health=h;state.context=d.context;showHealth();
 markTables();
}
function markTables(){for(const x of document.querySelectorAll(".dh-panel .statuslist,#app .tablewrap,#venuePriceEvidence .sw-v97-scroll,#dailyPriceCoverage .sw105-table-wrap,#officialStatusBody .tablewrap")){x.tabIndex=0;x.setAttribute("role","region");x.setAttribute("aria-label","Scrollable source diagnostic table");}}
for(const id of ["dailyPriceCoverage","venuePriceEvidence","officialStatusBody"])new MutationObserver(markTables).observe($(id),{childList:true,subtree:true});
start().catch(()=>{$("dh-status").textContent="One or more health snapshots could not be rendered; no all-system status inferred.";});
loadOfficialSourceHealth().then(markTables).catch(()=>{$("officialStatusBody").textContent="Official source diagnostics unavailable.";});
