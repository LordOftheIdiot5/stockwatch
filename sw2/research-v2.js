import {drawer} from "./common-v2.js";
const nextRoutes={"news.html":"news-desk-v2.html","calendar.html":"calendar-v2.html","data-products.html":"data-products-v2.html","research.html":"research-v2.html","health.html":"health-v2.html","welcome.html":"about-v2.html"};
for(const a of document.querySelectorAll(".sw2-nav a")){const h=a.getAttribute("href");if(nextRoutes[h])a.href=nextRoutes[h];if(h==="research.html"){for(const b of document.querySelectorAll(".sw2-nav a[aria-current]")){b.removeAttribute("aria-current");b.classList.remove("active");}a.classList.add("active");a.setAttribute("aria-current","page");}}
drawer();

const evidenceLinks = document.querySelector(".rm-jump");
for (const [href, label] of [["news-preview.html", "Company news"], ["news-desk-v2.html", "Monitored news desk"]]) {
  const link = document.createElement("a");
  link.href = href;
  link.textContent = label;
  evidenceLinks.append(link);
}
const auditDate = value => typeof value === "string" && Number.isFinite(Date.parse(value))
  ? new Date(value).toISOString().slice(0, 16).replace("T", " ") + " UTC" : "date unavailable";
let checked = null;

(()=>{"use strict";const $=id=>document.getElementById(id),E=x=>String(x??"").replace(/[&<>"']/g,c=>({"&":"&amp;","<":"&lt;",">":"&gt;","\"":"&quot;","'":"&#39;"}[c]));const fetchJSON=async p=>{const r=await fetch(p,{cache:"no-cache"});if(!r.ok)throw Error("missing data");return r.json()};const fmt=x=>x??"Not available";const count=x=>Number.isSafeInteger(x)&&x>=0?x.toLocaleString("en-GB"):"Unavailable";const tile=(title,value,desc)=>'<div class="tile"><small>'+E(title)+'</small><h3>'+E(value)+'</h3><p>'+E(desc)+'</p></div>';const range=x=>x?.first&&x?.last?x.first+" — "+x.last:"No dated coverage confirmed";fetchJSON("data/history-coverage.json").then(d=>{const h=d.licensedEquityHistory||{},a=d.dailyABIndicators||{},n=d.newsMetadata||{},f=d.instrumentReference||{};$("historyStatus").textContent="Coverage audit · "+auditDate(d.generated);$("pg-fresh").lastElementChild.textContent="Audit · "+auditDate(d.generated);$("historyMetrics").innerHTML=tile("Licensed equity history",count(h.series)+" series / "+count(h.observations)+" dated closes",range(h))+tile("A/B indicator archive",count(a.observations)+" observations / "+count(a.series)+" pairs",range(a))+tile("Source-linked news archive",count(n.records)+" records",range(n))+tile("Nordic reference directory",count(f.venueRecords)+" instrument records","Reference records, not unique issuers")+tile("European research targets",count(f.researchTargets)+" targets / "+count(f.currentCandidates)+" current mappings","Single candidates remain unverified")+tile("Mapping evidence archive",count(f.observedMappingChanges)+" dated status or mapping events","Observed since collection began, not prior assignments")}).catch(()=>{$("pg-fresh").lastElementChild.textContent="Coverage audit unavailable";$("historyStatus").textContent="Historical coverage audit not yet published; counts are not inferred."});
let rows=[],page=1;const size=matchMedia("(max-width:640px)").matches?8:25;let fallback=false;
function detail(id){const r=rows.find(x=>x.id===id);if(!r)return;const m=r.currentCandidate||r.lastCandidate||{};const item=(k,v)=>'<div class="metric"><small>'+E(k)+'</small><strong>'+E(fmt(v))+'</strong></div>';const events=(r.mappingHistory||[]).slice().reverse();$("targetDetail").innerHTML='<section class="nk-card rm-panel"><span class="eyebrow">Reference research profile</span><h2>'+E(r.name)+'</h2><p class="muted">No connected quote feed. '+E(r.currentCandidate?"Current mapping candidate (unverified)":r.lastCandidate?"Earlier candidate retained (unverified)":fallback?"Mapping coverage unavailable":"No candidate available")+'</p><div class="metricrow">'+item("Exchange MIC",r.mic)+item("Ticker input",r.symbol)+item("Source-backed ISIN",r.isin)+item("FIGI",m.figi)+item("Share-class FIGI",m.shareClassFIGI)+item("Composite FIGI",m.compositeFIGI)+item("Provider name",m.providerName)+item("Mapping method",m.method)+item("Last provider check",r.lastChecked)+'</div><p><a class="button" href="price-history.html?listing='+encodeURIComponent("ref:"+r.id)+'">Price research &amp; available chart ↗</a> <a class="button" href="intelligence.html?ticker='+encodeURIComponent("ref:"+r.id)+'">Explore connected intelligence ↗</a></p><h3>Observed mapping history</h3><div class="tablewrap" tabindex="0" role="region" aria-label="Observed mapping history"><table class="nk-table"><thead><tr><th>Observed at (UTC)</th><th>Status</th><th>FIGI candidate</th></tr></thead><tbody>'+(events.map(e=>'<tr><td>'+E(e.observedAt)+'</td><td>'+E(e.status)+'</td><td>'+E(e.mapping?.figi||"—")+'</td></tr>').join("")||'<tr><td colspan="3">No mapping observations recorded yet.</td></tr>')+'</tbody></table></div><p class="muted">Source evidence: <a href="https://www.openfigi.com/api/documentation">OpenFIGI API</a>. Earlier mapping observations are preserved but not represented as verified assignments.</p></section>'}
function draw(){
  $("targetDetail").replaceChildren();
  const q = $("targetQuery").value.trim().toLowerCase(), market = $("targetMarket").value;
  const filtered = rows.filter(x => (!market || x.market === market) &&
    (!q || [x.name,x.symbol,x.isin,x.currentCandidate?.figi,x.lastCandidate?.figi].join(" ").toLowerCase().includes(q)));
  const pages = Math.max(1,Math.ceil(filtered.length / size));
  page = Math.min(page, pages);
  const current = filtered.filter(r => r.currentCandidate?.figi).length;
  const retained = filtered.filter(r => !r.currentCandidate?.figi && r.lastCandidate?.figi).length;
  const total = filtered.length + " of " + rows.length + " research listings";
  $("targetStatus").textContent = total + (fallback
    ? " · editorial targets only. Collected mapping coverage unavailable."
    : " · " + current + " current candidates · " + retained + " retained only · " +
      (filtered.length - current - retained) + " without a candidate · " + auditDate(checked));
  $("targetPage").textContent="Page "+page+" of "+pages;$("targetPrev").disabled=page===1;$("targetNext").disabled=page===pages;$("targetRows").innerHTML=filtered.slice((page-1)*size,page*size).map(r=>'<tr><td><a href="company.html?ticker='+encodeURIComponent('ref:'+r.id)+'"><strong>'+E(r.name)+'</strong></a><small>'+E(r.symbol)+'</small><button type="button" class="nk-button nk-button--ghost rm-detail" data-target="'+E(r.id)+'">Mapping evidence</button></td><td>'+E(r.market)+'<small>'+E(r.mic)+'</small></td><td>'+E(r.currentCandidate?.figi||r.lastCandidate?.figi||"—")+(r.currentCandidate?"<small>Current · unverified</small>":r.lastCandidate?.figi?"<small>Retained · unverified</small>":fallback?"<small>Unavailable</small>":"<small>No candidate</small>")+'</td><td>'+E(r.mappingStatus==="source_unavailable"?"Source unavailable":r.mappingStatus||"Awaiting mapping")+'</td><td>Not connected in research directory</td></tr>').join("")||'<tr><td colspan="5">No matches.</td></tr>'}
for(const id of ["targetQuery","targetMarket"])$(id).addEventListener(id==="targetQuery"?"input":"change",()=>{page=1;draw()});$("targetRows").addEventListener("click",e=>{const b=e.target.closest("button[data-target]");if(!b)return;detail(b.dataset.target);
  const detailPanel=$("targetDetail");
  detailPanel.tabIndex=-1;
  detailPanel.focus({preventScroll:true});
  detailPanel.scrollIntoView({block:"start"});
  const back=document.createElement("button");
  back.className="nk-button nk-button--ghost";
  back.type="button";
  back.textContent="Back to research listings";
  back.onclick=()=>b.focus();
  detailPanel.prepend(back);});$("targetPrev").onclick=()=>{page--;draw()};$("targetNext").onclick=()=>{page++;draw()};fetchJSON("data/research-coverage.json").then(d=>{if(!Array.isArray(d.records))throw Error("no collected coverage");checked=d.generated;return d.records}).catch(()=>{fallback=true;return fetchJSON("data/research-targets.json").then(d=>d.targets.map(t=>({...t,mappingStatus:"Awaiting mapping"})))} ).then(data=>{rows=data;const markets=[...new Set(rows.map(r=>r.market))];$("targetMarket").innerHTML+=markets.map(x=>'<option value="'+E(x)+'">'+E(x)+'</option>').join("");draw();const id=new URLSearchParams(location.search).get("instrument");if(id){const params=new URLSearchParams(location.search);if(id==="XOSL:NHY"&&params.get("mapping")!=="1"){location.replace("company.html?ticker=NHY.OL");return}detail(id);$("targetDetail").scrollIntoView({block:"start"})}}).catch(()=>{$("targetStatus").textContent="Research coverage unavailable."});})();