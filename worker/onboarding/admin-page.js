// Stockwatch admin: add companies, enable research, approve sources. Served only behind Cloudflare Access.
// Uses the Nordl design kit from stocks.nordl.dev; all data rendered with textContent (no HTML injection).

const html = `<!doctype html>
<html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1">
<meta name="robots" content="noindex"><link rel="icon" href="https://stocks.nordl.dev/brand/stockwatch.svg"><title>Company onboarding | Stockwatch admin</title>
<link rel="stylesheet" href="https://stocks.nordl.dev/kit/v1/nordl-kit.css?v=1.0"><link rel="stylesheet" href="/admin/app.css">
</head><body>
<header class="sw-admin-top"><a href="https://stocks.nordl.dev/" class="sw-admin-brand"><img src="https://stocks.nordl.dev/brand/nordl-stockwatch-dark.svg" alt="Nordl Stockwatch" width="150" height="50"></a>
<p class="nk-label">Admin · company onboarding</p><span class="sw-admin-you" id="sw-admin-you">Signing in…</span></header>
<main class="sw-admin-main" id="main">
<section class="sw-admin-head"><h1>Company onboarding</h1><p class="sw-admin-lede">Add a company, check it is not already tracked, and enable its research. Enabled companies enter the scheduled scan automatically. Source permissions are managed centrally under Advanced.</p></section>
<div class="sw-admin-kpis"><article class="nk-card"><span class="nk-label">Registry entries</span><strong id="k-base">—</strong><small class="sw-admin-sub" id="k-base-sub"></small></article><article class="nk-card"><span class="nk-label">Added</span><strong id="k-added">—</strong></article><article class="nk-card"><span class="nk-label">Enabled additions</span><strong id="k-enabled">—</strong></article><article class="nk-card"><span class="nk-label">Optional tasks running or due</span><strong id="k-active">—</strong></article></div>
<section class="nk-card sw-admin-panel" id="coverage">
<div class="cov-top"><div><p class="nk-label">All companies</p><h2>Automatic research</h2></div>
<button type="button" class="nk-button nk-button--ghost" id="cov-refresh">Refresh</button></div>
<p class="nk-source" id="cov-status" role="status">Checking published evidence…</p>
<div id="cov-data" hidden>
<div class="cov-options" id="cov-options" role="group" aria-label="Filter research by age"></div>
<p class="nk-source" id="cov-news"></p>
<label class="cov-search">Find a company<input id="cov-find" type="search" placeholder="Name or ticker" autocomplete="off"></label>
<ol id="cov-rows"></ol><div class="cov-top"><span id="cov-count"></span><button type="button" id="cov-more" class="nk-button nk-button--ghost">Show more</button></div>
</div></section>
<details id="revision" hidden><summary>Review two listing corrections</summary>
<p>Keep the original benchmark. Update EIOF.OL to Eidesvik Offshore ASA (XOSL, NO0010263023) and ELLOS.ST to Ellos Holding AB (XSTO, SE0028799429). This adds a signed revision without enabling sources.</p>
<button type="button" id="revise" class="nk-button">Apply both corrections</button></details>
<p class="sw-admin-status" id="sw-admin-status" role="status"></p>
<section class="nk-card sw-admin-panel" id="suggest" hidden><h2>Suggested companies</h2><p class="nk-source">Found in the news Stockwatch stores and matched to a legal identity through GLEIF. Nothing is added until you check it and press Add. Dismissed suggestions stay hidden on this browser.</p><ul class="sw-admin-suggest" id="suggestions"></ul></section>
<section class="nk-card sw-admin-panel" id="add"><h2>Add a company</h2>
<form id="f" novalidate>
<fieldset class="sw-admin-kind"><legend class="nk-label">Type</legend><label><input type="radio" name="kind" value="listed" checked> Listed on an exchange</label><label><input type="radio" name="kind" value="unlisted"> Not listed</label></fieldset>
<div class="sw-admin-grid">
<div class="listed wide sw-admin-lookup"><label>ISIN<input name="isin" maxlength="12" placeholder="NO0010096985" autocomplete="off"></label><button type="button" class="nk-button" id="lookup">Look up</button></div>
<div class="listed wide sw-admin-result" id="lookup-result" hidden></div>
<label>Company name<input name="name" required maxlength="200" autocomplete="off"></label>
<label>Sector<select name="sector" id="sector" required><option value="">Choose a sector…</option></select></label>
<label class="listed">Exchange MIC<input name="mic" maxlength="4" placeholder="XOSL" autocomplete="off"></label>
<label class="listed">Ticker<input name="symbol" maxlength="40" placeholder="EQNR" autocomplete="off"></label>
<label>Country<input name="country" maxlength="2" placeholder="NO" autocomplete="off"></label>
<label>Registration number<input name="registrationNumber" maxlength="40" autocomplete="off"></label>
<label class="wide">Source link (company or exchange page)<input name="sourceUrl" type="url" placeholder="https://" autocomplete="off"></label>
</div>
<div class="sw-admin-actions"><button type="button" class="nk-button nk-button--ghost" id="check">Check for duplicates</button></div>
<div id="result" class="sw-admin-result" hidden></div>
<div class="sw-admin-actions" id="commit" hidden><button type="button" class="nk-button" id="add-enable">Add &amp; enable research</button><button type="button" class="nk-button nk-button--ghost" id="add-only">Add only</button></div>
</form></section>
<section class="nk-card sw-admin-panel"><h2>Added companies</h2><div class="sw-admin-table" tabindex="0" role="region" aria-label="Added companies"><table class="nk-table"><thead><tr><th>Company</th><th>Identity</th><th>Research</th><th>Status</th><th></th></tr></thead><tbody id="companies"></tbody></table></div>
<div class="cov-top" id="added-pages" hidden><button type="button" class="nk-button nk-button--ghost" id="added-prev">Previous</button><span id="added-range"></span><button type="button" class="nk-button nk-button--ghost" id="added-next">Next</button></div></section>
<details class="nk-card sw-admin-panel"><summary>Advanced · Approved sources</summary><p class="nk-source">These permissions apply to all eligible enabled companies using this collector queue. Existing scheduled scans run separately. Approve only a configured source with confirmed collection and retention rights.</p><div class="sw-admin-table" tabindex="0" role="region" aria-label="Approved sources"><table class="nk-table"><thead><tr><th>Capability</th><th>Source</th><th></th></tr></thead><tbody id="sources"></tbody></table></div></details>
<section class="nk-card sw-admin-panel"><h2>Recent changes</h2><ol class="sw-admin-audit" id="audit"></ol></section>
</main><script src="/admin/app.js" defer></script></body></html>`;

const style = `.cov-top,.cov-options,.cov-item{display:flex;align-items:center;justify-content:space-between;gap:12px;flex-wrap:wrap}
.cov-options{display:grid;grid-template-columns:repeat(4,1fr);margin:18px 0}
.cov-options button,.cov-search input{font:inherit;color:inherit;background:#0b1521;border:1px solid #344961;border-radius:10px;padding:12px;text-align:left;min-height:44px}
.cov-options button{cursor:pointer}.cov-options strong{display:block;font-size:24px;color:#e8f4ff}
.cov-options [aria-pressed=true]{background:#103433;border-color:#5ce2d2;color:#78f3df}
#coverage .nk-label{margin:0 0 4px;color:#72e3d4}#cov-news{line-height:1.75}#cov-rows{padding:0;list-style:none}
.cov-search{display:grid;gap:4px;font-size:14px}.cov-search input{width:100%;box-sizing:border-box}
.cov-item{padding:14px 0;border-top:1px solid #243b52;overflow-wrap:anywhere}
.cov-item>div{flex:1 1 220px;min-width:0}.cov-item small,td details{display:block;color:#a6bad1;font-size:13px}
.cov-mark{color:#f4c27a}.cov-mark.recent{color:#67dcc7}details summary{cursor:pointer;min-height:34px;padding-top:8px}
@media(max-width:650px){.cov-options{grid-template-columns:repeat(2,1fr);gap:8px}.cov-item{gap:4px}.cov-options button{padding:9px}}
[hidden]{display:none!important}
body{margin:0;background:var(--nk-ground,#0a101b);color:var(--nk-body,#cfd9e7);font:15px/1.55 var(--nk-body-font,system-ui)}
.sw-admin-top{display:flex;align-items:center;gap:16px;flex-wrap:wrap;padding:12px 24px;border-bottom:1px solid var(--nk-line)}.sw-admin-top .nk-label{flex:1}.sw-admin-you{font:500 13px var(--nk-mono);color:var(--nk-muted)}
.sw-admin-main{max-width:1180px;margin:0 auto;padding:20px 24px 60px}.sw-admin-head h1{font-family:var(--nk-head);color:var(--nk-text);margin:8px 0}.sw-admin-lede{max-width:760px}
.sw-admin-kpis{display:grid;grid-template-columns:repeat(4,minmax(0,1fr));gap:10px;margin:16px 0}.sw-admin-kpis strong{font:600 clamp(20px,2.6vw,30px) var(--nk-mono);color:var(--nk-text)}.sw-admin-kpis .sw-admin-sub{display:block;margin-top:4px;font-size:12px;color:var(--nk-muted)}
.sw-admin-panel{margin:0 0 16px}.sw-admin-panel h2{font-family:var(--nk-head);color:var(--nk-text);font-size:20px;margin:0 0 8px}
.sw-admin-kind{border:0;padding:0;margin:0 0 12px;display:flex;gap:18px;flex-wrap:wrap}.sw-admin-kind legend{margin-bottom:6px}.sw-admin-kind label{display:flex;gap:8px;align-items:center;min-height:44px}
.sw-admin-grid{display:grid;grid-template-columns:repeat(3,minmax(0,1fr));gap:12px}.sw-admin-grid label{display:grid;gap:5px;font-size:12px;color:var(--nk-muted);min-width:0}.sw-admin-grid .wide{grid-column:1/-1}.sw-admin-lookup{display:flex;gap:10px;align-items:end}.sw-admin-lookup label{flex:1}.sw-admin-lookup .nk-button{min-height:44px}#lookup-result{margin-top:0}#lookup-result label{display:flex;gap:8px;align-items:center;color:var(--nk-text);font-size:14px}#lookup-result small{display:block;color:var(--nk-muted)}
.sw-admin-grid :is(input,select){min-height:44px;width:100%;box-sizing:border-box;background:#0b1422;color:var(--nk-text);border:1px solid var(--nk-line-2);border-radius:8px;padding:8px 10px;font:inherit}
.sw-admin-actions{display:flex;gap:10px;flex-wrap:wrap;margin-top:14px}.sw-admin-result{margin-top:14px;padding:12px;border:1px solid var(--nk-line-2);border-radius:10px}.sw-admin-result ul{margin:6px 0 0;padding-left:18px}
.sw-admin-result.bad{border-color:var(--nk-down)}.sw-admin-result.ok{border-color:var(--nk-accent)}.sw-admin-status{min-height:22px;font-size:13px;color:var(--nk-muted)}
.sw-admin-table{max-width:100%;overflow:auto;border:1px solid var(--nk-line);border-radius:8px}.sw-admin-table table{width:100%;min-width:640px}.sw-admin-table th{text-align:left;background:#17263a;position:sticky;top:0}
.sw-admin-table td small{display:block;color:var(--nk-muted)}.sw-admin-chips{display:flex;flex-wrap:wrap;gap:4px}.sw-admin-chips .nk-chip{font-size:10px;padding:4px 7px}
.sw-admin-chip-due{color:var(--nk-accent);border-color:var(--nk-accent)}.sw-admin-chip-wait{color:var(--nk-muted)}.sw-admin-chip-retry{color:var(--nk-down);border-color:var(--nk-down)}
.sw-admin-suggest{list-style:none;margin:0;padding:0;display:grid;gap:10px}.sw-admin-suggest li{display:grid;grid-template-columns:minmax(0,1fr) auto;gap:4px 12px;padding:10px 0;border-top:1px solid var(--nk-line,rgba(255,255,255,.08))}.sw-admin-suggest li:first-child{border-top:0}.sw-admin-suggest small{display:block;color:var(--nk-muted);font-size:12px;overflow-wrap:anywhere}.sw-admin-suggest .sw-admin-acts{display:flex;gap:6px;align-items:start;grid-row:1/span 3;grid-column:2}.sw-admin-suggest a{color:inherit}
@media (max-width:560px){.sw-admin-suggest li{grid-template-columns:1fr}.sw-admin-suggest .sw-admin-acts{grid-row:auto;grid-column:1}}
.sw-admin-audit{margin:0;padding-left:20px;font-size:13px}.sw-admin-audit li{padding:3px 0}.sw-admin-src-form{display:flex;gap:6px;flex-wrap:wrap;align-items:center}
.sw-admin-src-form input[type=text]{min-height:38px;background:#0b1422;color:var(--nk-text);border:1px solid var(--nk-line-2);border-radius:8px;padding:4px 8px;width:150px}
button.nk-button{cursor:pointer;border:0}button.nk-button--ghost{border:1px solid var(--nk-line-2)}:focus-visible{outline:2px solid #63a9e5;outline-offset:2px}
@media(max-width:760px){.sw-admin-kpis{grid-template-columns:repeat(2,minmax(0,1fr))}.sw-admin-grid{grid-template-columns:1fr}.sw-admin-main{padding:16px 14px 48px}.sw-admin-table table{min-width:560px}}`;

const script = `"use strict";
const $=id=>document.getElementById(id);let state=null,pending=null;
const node=(t,x,c)=>{const e=document.createElement(t);if(x!=null)e.textContent=x;if(c)e.className=c;return e};
const tx=()=>crypto.randomUUID().replace(/-/g,"");
async function api(path,body){const r=await fetch(path,body?{method:"POST",headers:{"content-type":"application/json"},body:JSON.stringify(body)}:{});let j={};try{j=await r.json()}catch{}return {ok:r.ok,status:r.status,j}}
function say(t){$("sw-admin-status").textContent=t}
function form(){const f=new FormData($("f")),kind=f.get("kind"),v=k=>(f.get(k)||"").toString().trim(),c={kind,name:v("name"),sector:v("sector"),sourceUrl:v("sourceUrl")};
 if(v("country"))c.country=v("country").toUpperCase();if(v("registrationNumber"))c.registrationNumber=v("registrationNumber");
 if(kind==="listed"){c.mic=v("mic").toUpperCase();c.symbol=v("symbol").toUpperCase();c.isin=v("isin").toUpperCase()}return c}
function kindUi(){const listed=new FormData($("f")).get("kind")==="listed";for(const l of document.querySelectorAll(".listed"))l.hidden=!listed||(l.id==="lookup-result"&&!l.childNodes.length);reset()}
function reset(){pending=null;$("commit").hidden=true;$("result").hidden=true}
let addedOffset=0,requestId=0;
$("added-prev").onclick=()=>{addedOffset=Math.max(0,addedOffset-100);load()};
$("added-next").onclick=()=>{addedOffset+=100;load()};
let covFilter="all",visible=10,coverageVersion=0,memberLabels=new Map(),published=null;
const covNames={all:"Published",recent:"Recent evidence",aging:"Over 90 days",missing:"No dated evidence"};
function drawCoverage(){
 if(!published)return;
 const q=$("cov-find").value.trim().toLowerCase();
 const found=published.rows.filter(x=>(covFilter==="all"||x.review===covFilter)&&
  [x.name,x.id,...x.members].some(v=>v.toLowerCase().includes(q)));
 const list=$("cov-rows");list.replaceChildren();
 for(const x of found.slice(0,visible)){
  const li=node("li",null,"cov-item"),a=node("div"),b=node("div"),c=node("div");
  a.append(node("strong",x.name),node("small",x.kind==="listed"?"Listed":"Unlisted"));
  b.append(node("strong",covNames[x.review],"cov-mark "+x.review),
   node("small",x.publication?"Last publication · "+x.publication:"No verified publication date"));
  if(x.period)b.append(node("small","Reporting period · "+x.period));
  const advice=x.filingReview?"Filing needs review":x.review==="recent"?"Monitor updates":"Check source coverage";
  c.append(node("span",advice),node("small",x.mention?"Latest web mention · "+x.mention:"No dated web mention in this export"));
  li.append(a,b,c);list.append(li);
 }
 $("cov-count").textContent=Math.min(visible,found.length)+" of "+found.length+" companies";
 $("cov-more").hidden=found.length<=visible;
 for(const btn of $("cov-options").children)btn.setAttribute("aria-pressed",String(btn.dataset.filter===covFilter));
}
$("cov-find").oninput=()=>{visible=10;drawCoverage()};
$("cov-more").onclick=()=>{visible+=20;drawCoverage()};
$("cov-refresh").onclick=()=>load();
async function loadCoverage(generation){
 const v=++coverageVersion;
 published=null;$("cov-data").hidden=true;$("cov-status").textContent="Checking published evidence…";
 const r=await api("/admin/api/coverage").catch(()=>null);
 if(v!==coverageVersion||state.state.generation!==generation)return;
 const d=r?.j,ok=r?.ok&&d?.status==="published"&&generation===d.generation;
 const reduced=r?.ok&&d?.status==="reduced"&&generation===d.generation;
 const pending=r?.ok&&!ok&&!reduced;
 $("cov-status").textContent = ok ? "Registry "+generation+" · Each company counts once, even with multiple listings. Recent means dated evidence within 90 days. Web mentions alone do not count.":
  reduced?"This publication omits detailed research coverage because of its size. Check the history export.":
  pending?"Waiting for a matching publication. The next registry sync checks this automatically.":"Published coverage unavailable. Retry with Refresh. Source permissions are unchanged.";
 const byMember=new Map();
 if(ok){
  published=d;
  for(const x of d.rows)for(const m of x.members)byMember.set(m,x);
  $("cov-data").hidden=false;
  const opts=$("cov-options");opts.replaceChildren();
  for(const [key, label] of Object.entries(covNames)){
   const btn=node("button",label);btn.type="button";btn.dataset.filter=key;
   btn.append(node("strong",String(key==="all"?d.rows.length:d.totals[key])));
   btn.onclick=()=>{covFilter=key;visible=10;drawCoverage()};opts.append(btn);
  }
  const n=d.news,stamp=t=>t.slice(0,16).replace("T"," ")+" UTC";
  const parts=[n.unlistedAt&&n.checked!=null&&n.deferred!=null?
   "Unlisted news · "+stamp(n.unlistedAt)+" · "+n.checked+" successful searches, "+n.deferred+" deferred.":"Unlisted news check unavailable."];
  if(n.at&&n.primary!=null)parts.push("Watchlist · "+stamp(n.at)+" · "+n.primary+" successful language searches.");
  if(n.resume)parts.push(Date.parse(n.resume)>Date.now()?"Search provider paused until "+stamp(n.resume)+".":"Previous pause ended "+stamp(n.resume)+". Check the next scan for recovery.");
  $("cov-news").textContent=parts.join(" ");
  drawCoverage();
 }
 for(const [id,el] of memberLabels){
  const x=byMember.get(id);
  el.textContent=x?"Published · "+covNames[x.review]:ok?"Check directory match":pending?"Publication pending":"Coverage unavailable";
 }
}
async function load(){const request=++requestId;++coverageVersion;
 $("cov-data").hidden=true;$("cov-status").textContent="Checking published evidence…";
 $("added-pages").hidden=true;
 const s=await api("/admin/api/state");if(request!==requestId)return;if(!s.ok){$("cov-status").textContent="Coverage unavailable. Check your sign-in and refresh.";say(s.status===403?"Sign-in required.":"Could not load ("+(s.j.error||s.status)+").");return}
 state=s.j;$("revision").hidden=!!state.listingRevision;$("sw-admin-you").textContent="Signed in as "+state.you;const c=state.state.counts;$("k-base").textContent=c.baseline+c.enabled;$("k-base-sub").textContent=c.baseline+" original + "+c.enabled+" added";$("k-added").textContent=c.companies;$("k-enabled").textContent=c.enabled;$("k-active").textContent=c.activeTasks;
 const sel=$("sector");if(sel.options.length<=1)for(const x of state.sectors){const o=node("option",x);o.value=x;sel.append(o)}
 const src=$("sources");src.replaceChildren();const ent=new Map(state.entitlements.map(e=>[e.capability,e]));
 const describe={identity:"Listing identifiers",price:"Latest share price",historical_prices:"Past prices for charts",
  news:"Company notices and headlines",financials:"Statements and reported figures",sector:"Industry classification",
  description:"What the business does",operating:"Output and capacity",issuer_identity:"Registered company details",
  corporate_actions:"Splits, mergers and share changes",earnings_dividends:"Results and distribution dates",
  contracts_capacity:"Contracts and expansion",briefing:"Company summaries"};
 for(const cap of state.capabilities){const tr=node("tr"),e=ent.get(cap),td=node("td");td.append(node("strong",cap.replace(/_/g," ")),node("small",describe[cap]||""));const s=node("td");
  if(e){s.append(node("span",e.sourceId+" · "+e.adapterId),node("small","approved by "+e.approvedBy+" on "+e.approvedAt.slice(0,10)));}else s.append(node("small","No grant for this optional collector"));
  const a=node("td");if(e){const b=node("button","Withdraw","nk-button nk-button--ghost");b.type="button";b.onclick=()=>source(cap,{approve:false});a.append(b)}
  else{const w=node("div",null,"sw-admin-src-form"),sid=node("input"),aid=node("input"),lab=node("label"),cb=node("input"),b=node("button","Approve","nk-button");sid.type=aid.type="text";sid.placeholder="source id";aid.placeholder="adapter id";
   sid.setAttribute("aria-label","Source id for "+cap);aid.setAttribute("aria-label","Adapter id for "+cap);cb.type="checkbox";lab.append(cb," Rights to collect and keep");b.type="button";
   b.onclick=()=>source(cap,{approve:true,sourceId:sid.value.trim(),adapterId:aid.value.trim(),rightsConfirmed:cb.checked});w.append(sid,aid,lab,b);a.append(w)}
  tr.append(td,s,a);src.append(tr)}
 const au=$("audit");au.replaceChildren();for(const x of state.audit)au.append(node("li",x.at.slice(0,16).replace("T"," ")+" · "+x.action.replace(/_/g," ")+" · "+(x.subject||"")+" · "+x.actor+" · generation "+x.generation));
 if(!state.audit.length)au.append(node("li","No changes yet."));
 if(addedOffset>=c.companies)addedOffset=0;
 const cs=await api("/admin/api/companies?limit=100&offset="+addedOffset);if(request!==requestId)return;
 $("added-pages").hidden=c.companies<=100;
 $("added-prev").disabled=addedOffset===0;$("added-next").disabled=addedOffset+100>=c.companies;
 $("added-range").textContent=(addedOffset+1)+"–"+Math.min(c.companies,addedOffset+100)+" of "+c.companies;
 const tb=$("companies");tb.replaceChildren();memberLabels=new Map();loadCoverage(state.state.generation);
 if(!cs.ok){$("added-pages").hidden=true;say("Could not load added companies. Refresh to retry.");return}
 for(const co of cs.j.companies||[]){const tr=node("tr"),n=node("td"),id=node("td"),r=node("td"),st=node("td"),act=node("td");n.append(node("strong",co.name),node("small",co.sector));
  id.append(node("span",co.id),node("small",[co.isin,co.country].filter(Boolean).join(" · ")||"—"));const chips=node("div",null,"sw-admin-chips"),count={};
  for(const t of co.tasks)count[t.status]=(count[t.status]||0)+1;
  for(const [k,v] of Object.entries(count)){chips.append(node("span",v+" "+k.replace(/_/g," "),"nk-chip "+(k==="due"||k==="running"?"sw-admin-chip-due":k==="retry_wait"?"sw-admin-chip-retry":"sw-admin-chip-wait")))}const summary=node("div",co.status==="enabled"?"Checking publication…":"Research off");
  if(co.status==="enabled")memberLabels.set(co.id,summary);
  const optional=node("details");optional.append(node("summary","Collector details"),chips);
  r.append(summary,optional);
  st.append(node("span",co.status));const b=node("button",co.status==="enabled"?"Pause":"Enable research",co.status==="enabled"?"nk-button nk-button--ghost":"nk-button");b.type="button";
  b.onclick=()=>change("/admin/api/companies/"+encodeURIComponent(co.id)+"/"+(co.status==="enabled"?"pause":"enable"),{});act.append(b);tr.append(n,id,r,st,act);tb.append(tr)}
 if(!tb.children.length){const tr=node("tr"),td=node("td","No additional registry entries.");td.colSpan=5;tr.append(td);tb.append(tr)}}
async function change(path,body){const r=await api(path,{...body,transactionId:tx(),expectedGeneration:state.state.generation});
 say(r.ok?"Saved (generation "+r.j.generation+").":r.j.error==="stale_generation"?"Someone else changed the list; reloaded, please try again.":"Not saved: "+(r.j.error||r.status));await load();return r}
$("revise").onclick=async()=>{if(!state)return;$("revise").disabled=true;
 try{await change("/admin/api/listing-revision",{revision:"EIOF-ELLOS-1"})}finally{$("revise").disabled=false}};
function source(cap,body){if(body.approve&&!body.rightsConfirmed){say("Tick the rights confirmation first.");return}return change("/admin/api/sources/"+cap,body)}
$("check").onclick=async()=>{const c=form(),r=await api("/admin/api/check",{company:c}),box=$("result");box.hidden=false;box.replaceChildren();box.className="sw-admin-result";$("commit").hidden=true;
 if(!r.ok||!r.j.ok){box.classList.add("bad");box.append(node("strong","Please fix:"));const ul=node("ul");for(const e of r.j.errors||[r.j.error||"error "+r.status])ul.append(node("li",e));box.append(ul);return}
 if(r.j.hard.length){box.classList.add("bad");box.append(node("strong","Already tracked, not added:"));const ul=node("ul");for(const h of r.j.hard)ul.append(node("li",h.name+" ("+h.id+") · "+h.reason));box.append(ul);return}
 box.classList.add("ok");box.append(node("strong","New company id: "+r.j.id));const confirm=[];
 if(r.j.nameMatches.length){box.append(node("p","Companies with a similar name. Tick each one you have checked is a different company:"));for(const m of r.j.nameMatches){const l=node("label"),cb=node("input");cb.type="checkbox";cb.value=m.id;cb.className="nm";l.append(cb," "+m.name+" ("+m.id+")");box.append(l,node("br"))}}
 else box.append(node("p","No duplicates found."));pending={company:c,transactionId:tx()};$("commit").hidden=false};
async function add(enable){if(!pending)return;const confirm=[...document.querySelectorAll(".nm:checked")].map(x=>x.value);
 const r=await change("/admin/api/companies",{company:pending.company,confirmNameMatches:confirm,enable,transactionId:pending.transactionId});
 if(r.ok){$("f").reset();kindUi();say((enable?"Added and enabled ":"Added ")+r.j.id+".")}else if(r.j.error==="confirm_name_matches")say("Tick every similar-name company you checked, then try again.")}
const fld=n=>$("f").elements[n],auto={};
function pick(r,l){fld("mic").value=l.mic;fld("symbol").value=l.symbol;reset()}
$("lookup").onclick=async()=>{const isin=fld("isin").value.trim().toUpperCase(),box=$("lookup-result");if(!isin){say("Type an ISIN first.");return}
 const b=$("lookup");b.disabled=true;b.textContent="Looking up…";let r;try{r=await api("/admin/api/lookup",{isin})}finally{b.disabled=false;b.textContent="Look up"}
 box.hidden=false;box.replaceChildren();box.className="listed wide sw-admin-result";
 if(!r.ok||!r.j.ok){box.classList.add("bad");const e=r.j.error;box.append(node("p",e==="invalid_isin"?"That ISIN is not valid (check the 12 characters).":e==="not_found"?"OpenFIGI has no listing for this ISIN. Fill in the fields yourself.":e==="lookup_busy"?"OpenFIGI is busy; try again in a minute.":"Lookup unavailable right now. Fill in the fields yourself."));return}
 const j=r.j;fld("isin").value=j.isin;fld("name").value=j.name;for(const [k,v] of [["country",j.country||""],["sourceUrl",j.sourceUrl]]){const e=fld(k);if(!e.value||e.value===auto[k])e.value=auto[k]=v}
 box.classList.add("ok");box.append(node("strong","Filled in from OpenFIGI. Check the name, then choose the sector."));
 if(!j.listings.length)box.append(node("p","No listing found on the usual exchanges for this country. Fill in the exchange and ticker yourself."));
 else if(j.listings.length===1){pick(j,j.listings[0]);box.append(node("small","Listing: "+j.listings[0].mic+" · "+j.listings[0].symbol))}
 else{box.append(node("small","Listed on several exchanges. Choose the main listing:"));j.listings.forEach((l,i)=>{const lab=node("label"),rb=node("input");rb.type="radio";rb.name="listing";rb.checked=i===0;rb.onchange=()=>pick(j,l);lab.append(rb," "+l.mic+" · "+l.symbol);box.append(lab)});pick(j,j.listings[0])}
 if(j.tickerHint)box.append(node("small",j.tickerHint));fld("sector").focus()};
$("add-enable").onclick=()=>add(true);$("add-only").onclick=()=>add(false);
for(const r of document.querySelectorAll("input[name=kind]"))r.onchange=kindUi;for(const i of document.querySelectorAll("#f input:not([type=radio]),#f select"))i.oninput=reset;
const DKEY="sw-onboarding-dismissed",dismissed=()=>{try{return new Set(JSON.parse(localStorage.getItem(DKEY)||"[]"))}catch{return new Set()}};
function useSuggestion(x){const r=x.resolution,listed=r.status==="listed";$("f").reset();for(const k of Object.keys(auto))delete auto[k];
 document.querySelector("input[name=kind][value="+(listed?"listed":"unlisted")+"]").checked=true;kindUi();$("lookup-result").replaceChildren();$("lookup-result").hidden=true;
 if(listed){fld("isin").value=r.isin;$("add").scrollIntoView({block:"start"});$("lookup").click();return}
 fld("name").value=r.legalName||x.name;fld("country").value=r.country||"";fld("registrationNumber").value=r.registrationNumber||"";fld("sourceUrl").value=r.sourceUrl||"";
 $("add").scrollIntoView({block:"start"});fld("sector").focus();say("Filled in from GLEIF. Check the name, choose the sector, then check for duplicates.")}
async function suggestions(){const r=await api("/admin/api/suggestions"),box=$("suggest"),ul=$("suggestions");if(!r.ok||!r.j.ok){box.hidden=true;return}
 const gone=dismissed(),items=r.j.items.filter(x=>!gone.has(x.name));ul.replaceChildren();box.hidden=!items.length;
 const what={listed:r=>"Listed · ISIN "+r.isin+(r.country?" · "+r.country:""),unlisted:r=>"No shares found · "+r.country+" register "+r.registrationNumber,needs_human:r=>"Identity not certain"+(r.reason?": "+r.reason:"")+". Check it yourself.",pending:()=>"Not checked yet (next run).",error:()=>"Check failed; tried again next run."};
 for(const x of items){const li=node("li"),body=node("div"),acts=node("div",null,"sw-admin-acts"),r=x.resolution;
  body.append(node("strong",x.name),node("small",(what[r.status]||what.needs_human)(r)+(r.legalName&&r.legalName.toUpperCase()!==x.name.toUpperCase()?" · GLEIF: "+r.legalName:"")),node("small",x.articles+(x.articles===1?" article":" articles")+(x.coMentioned.length?" · with "+x.coMentioned.join(", "):"")+(x.firstSeen?" · first seen "+x.firstSeen:"")));
  const e=x.evidence[0];if(e){const s=node("small");if(e.url){const a=node("a",e.headline);a.href=e.url;a.rel="noopener noreferrer";a.target="_blank";s.append(a)}else s.textContent=e.headline;body.append(s)}
  const use=node("button","Use","nk-button");use.type="button";use.disabled=!(r.status==="listed"||r.status==="unlisted");use.onclick=()=>useSuggestion(x);
  const no=node("button","Dismiss","nk-button");no.type="button";no.onclick=()=>{const g=dismissed();g.add(x.name);localStorage.setItem(DKEY,JSON.stringify([...g]));li.remove();if(!ul.children.length)box.hidden=true};
  acts.append(use,no);li.append(body,acts);ul.append(li)}}
kindUi();load();suggestions();`;

export function adminPage() { return html; }
adminPage.script = script;
adminPage.style = style;
