import {$,esc,nf,pct,drawer,load,loadAll,companyUrl} from "./common-v2.js";
// Original scanner review, rights alignment and calculation logic from v4.js.
function comparisonDate(snapshot,now=Date.now()){
 const t=Date.parse(snapshot);if(!Number.isFinite(t))return null;
 const d=new Date(Math.max(t,now));if(d.getUTCHours()<22)d.setUTCDate(d.getUTCDate()-1);
 while(d.getUTCDay()===0||d.getUTCDay()===6)d.setUTCDate(d.getUTCDate()-1);
 return d.toISOString().slice(0,10);
}

function switchEstimate(p, direction, holding, feePct, slippagePct, flatFee){
 if(!['A-to-B','B-to-A'].includes(direction)||!p)return null;
 const from=direction==='A-to-B'?Number(p.aPrice):Number(p.bPrice);
 const to=direction==='A-to-B'?Number(p.bPrice):Number(p.aPrice);
 const amount=Number(holding),fee=Number(feePct)/100,slip=Number(slippagePct)/100,flat=Number(flatFee);
 if(![from,to,amount,fee,slip,flat].every(Number.isFinite)||from<=0||to<=0||!Number.isInteger(amount)||amount<1||amount>100000000||fee<0||fee>.10||slip<0||slip>.10||flat<0||flat>1000000)return null;
 const sellPrice=from*(1-slip),sellGross=amount*sellPrice;
 const sellFee=Math.max(flat,sellGross*fee),proceeds=Math.max(0,sellGross-sellFee);
 const buyPrice=to*(1+slip);
 const byPct=Math.floor(proceeds/(buyPrice*(1+fee)));
 const byFlat=Math.floor((proceeds-flat)/buyPrice);
 const shares=Math.max(0,Math.min(byPct,byFlat));
 const buyGross=shares*buyPrice,buyFee=shares?Math.max(flat,buyGross*fee):0;
 const remainder=Math.max(0,proceeds-buyGross-buyFee);
 const drag=amount*from-sellGross+sellFee+shares*(buyPrice-to)+buyFee;
 const mean=Number(p.meanRatio),baseline=Number.isFinite(mean)&&mean>0?
    (direction==='A-to-B'?amount*mean:amount/mean):null;
 return {from,to,shares,remainder,drag,sellFee,buyFee,baseline,feeRate:fee,slipRate:slip};
}

function pairReview(p,threshold,target,costs={holding:100,fee:.15,slippage:.2,flat:0}){
 const valid=x=>typeof x==='number'&&Number.isFinite(x);
 if(!p||![p.z,p.ratio,p.meanRatio,p.aPrice,p.bPrice,p.sd,p.days].every(valid)||p.ratio<=0||p.meanRatio<=0||p.aPrice<=0||p.bPrice<=0||p.sd<=0||p.days<60||!valid(threshold)||threshold<=0)return {status:'Insufficient data'};
 const direction=p.z>0?'A-to-B':p.z<0?'B-to-A':null;
 const fresh=!!target&&p.priceDate===target&&p.aLatestDate===target&&p.bLatestDate===target&&p.latestPairEligible===true&&!!p.currency;
 const passes=p.stationary===true&&p.tradableRange===true&&Math.abs(p.z)>=threshold;
 if(!direction)return {status:'At reference',fresh,passes:false};
 const q=switchEstimate(p,direction,costs.holding,costs.fee,costs.slippage,costs.flat);
 if(!q||q.shares<1)return {direction,fresh,passes,status:'Insufficient conversion size'};
 // Scenario only: B stays unchanged, ratio moves to the reference mean.
 const future={...p,aPrice:p.bPrice*p.meanRatio};
 const reverse=direction==='A-to-B'?'B-to-A':'A-to-B';
 const back=switchEstimate(future,reverse,q.shares,costs.fee,costs.slippage,costs.flat);
 const originalPrice=direction==='A-to-B'?future.aPrice:future.bPrice;
 const holding=Number(costs.holding);
 const equivalent=back?(back.shares+(q.remainder+back.remainder)/originalPrice):null;
 const net=equivalent===null?null:100*(equivalent/holding-1);
 const status=!fresh?'Price freshness unverified':!p.stationary?'Drift filter failed':!p.tradableRange?'Narrow historical range':!passes?'Below threshold':!valid(net)||net<=0?'Costs outweigh scenario': 'Threshold reached — review';
 return {status,direction,fresh,passes,net,shares:q.shares,trigger:fresh&&passes&&valid(net)&&net>0};
}

function pairDirectionLabel(d){return d==='A-to-B'?'Review switching A → B':d==='B-to-A'?'Review switching B → A':'No directional deviation'}

function chartSeries(bars){
 const map=new Map(),conflicts=new Set();
 for(const p of bars||[]){
  if(!p||typeof p.date!=='string'||!p.date||p.value==null||typeof p.value==='boolean'||!['number','string'].includes(typeof p.value)||String(p.value).trim()==='')continue;
  const t=Date.parse(p.date),v=Number(p.value);
  if(!Number.isFinite(t)||!Number.isFinite(v))continue;
  if(/^\d{4}-\d{2}-\d{2}$/.test(p.date)&&new Date(t).toISOString().slice(0,10)!==p.date)continue;
  if(map.has(t)&&map.get(t).value!==v)conflicts.add(t);
  else if(!map.has(t))map.set(t,{date:p.date,value:v,time:t});
 }
 return [...map.values()].filter(p=>!conflicts.has(p.time)).sort((a,b)=>a.time-b.time);
}

function alignedLicensedPair(ha,hb){
 if(!ha||!hb||!(ha.publicDisplayPermitted===true||(ha.publicDisplayPermitted===undefined&&ha.redistributionPermitted===true))||!(hb.publicDisplayPermitted===true||(hb.publicDisplayPermitted===undefined&&hb.redistributionPermitted===true))||!ha.currency||ha.currency!==hb.currency||typeof ha.adjusted!=='boolean'||ha.adjusted!==hb.adjusted||ha.source!==hb.source)return [];
 const clean=h=>chartSeries((h.bars||[]).filter(x=>typeof x.close==='number'&&x.close>0).map(x=>({date:x.date,value:x.close})));
 const b=new Map(clean(hb).map(x=>[x.date,x.value]));
 return clean(ha).filter(x=>b.has(x.date)).map(x=>({date:x.date,value:x.value/b.get(x.date)}));
}

function alignedPairStats(points){
 const a=chartSeries(points).filter(p=>p.value>0);const n=a.length;
 if(!n)return null;
 const mean=a.reduce((s,p)=>s+p.value,0)/n;
 const sd=n>1?Math.sqrt(a.reduce((s,p)=>s+(p.value-mean)**2,0)/(n-1)):null;
 const last=a.at(-1).value,low=a.reduce((v,p)=>Math.min(v,p.value),Infinity),high=a.reduce((v,p)=>Math.max(v,p.value),-Infinity);
 return {n,mean,sd,z:n>=30&&sd>0?(last-mean)/sd:null,last,low,high,premium:(last-1)*100,first:a[0].date,end:a.at(-1).date};
}

function thresholdEpisodes(points,lookback=60,limit=2){
 if(!Number.isInteger(lookback)||lookback<30||!Number.isFinite(limit)||limit<=0||!Array.isArray(points))return null;
 const p=points.filter(x=>x&&Number.isFinite(x.value)&&x.value>0&&/^\d{4}-\d{2}-\d{2}$/.test(x.date)).slice().sort((a,b)=>a.date.localeCompare(b.date));
 if(p.length<=lookback||new Set(p.map(x=>x.date)).size!==p.length)return null;
 let active=null,completed=[],entries=0;
 for(let i=lookback;i<p.length;i++){
  const v=p[i].value;
  if(active){if(active.side*(v-active.mean)<=0){completed.push(i-active.index);active=null}continue}
  const prior=p.slice(i-lookback,i).map(x=>x.value),mean=prior.reduce((a,b)=>a+b,0)/lookback;
  const sd=Math.sqrt(prior.reduce((a,b)=>a+(b-mean)**2,0)/lookback);
  if(sd>0){const z=(v-mean)/sd;if(Math.abs(z)>=limit){active={index:i,mean,side:Math.sign(z)};entries++}}
 }
 completed.sort((a,b)=>a-b);const m=Math.floor(completed.length/2);
 return {entries,completed:completed.length,unresolved:active?1:0,medianSessions:completed.length?(completed.length%2?completed[m]:(completed[m-1]+completed[m])/2):null};
}
const routes={"unlisted.html":"unlisted-v2.html","directory.html":"directory-v2.html","search.html":"search-v2.html","intelligence.html":"intelligence-v2.html","investment-themes.html":"themes-v2.html","investment-themes.html#theme-opportunity-radar":"themes-v2.html#theme-opportunity-radar","spreads.html":"spreads-v2.html","shorts.html":"shorts-v2.html"};
for(const a of document.querySelectorAll(".sw2-nav a")){const p=routes[a.getAttribute("href")];if(p){a.href=p;a.classList.toggle("active",p==="spreads-v2.html");if(p==="spreads-v2.html")a.setAttribute("aria-current","page");else a.removeAttribute("aria-current");}}
drawer();
const Q=window.StockwatchQuant,params=new URLSearchParams(location.search);
const node=(tag,t,c)=>{const e=document.createElement(tag);if(t!==undefined)e.textContent=t;if(c)e.className=c;return e};
const card=(label,value,detail)=>{const c=node("article",undefined,"ab-card");c.append(node("small",label),node("strong",value));if(detail)c.append(node("small",detail));return c};
const note=t=>node("p",t,"nk-source");
const link=(t,h)=>{const a=node("a",t+" ↗");a.href=h;return a};
const key=p=>p.a+"/"+p.b;
const valid=p=>p&&typeof p.a==="string"&&typeof p.b==="string"&&typeof p.name==="string"&&p.a!==p.b;
const table=(host,rows)=>{host.replaceChildren();for(const r of rows){const tr=node("tr");for(const v of r){const td=node("td");if(typeof v==="object")td.append(v);else td.textContent=v;tr.append(td)}host.append(tr)}};
const historyCache=new Map();
let all=[],chosen=null,d={},target=null,days=365,version=0,history=[],licensed=false;
const cost=()=>({holding:$("abHoldings").value,fee:$("abFee").value,slippage:$("abSlippage").value,flat:$("abFlat").value});
const storeKey="stockwatch-final-pair-watches";
function watches(){try{const x=JSON.parse(localStorage.getItem(storeKey)||"{}");return x&&typeof x==="object"&&!Array.isArray(x)?x:{}}catch{return {}}}
function calc(){
 const host=$("abCalcResult");host.replaceChildren();if(!chosen){host.append(note("No available tracked pair."));return}
 const p=chosen,c=cost(),q=switchEstimate(p,$("abDirection").value,c.holding,c.fee,c.slippage,c.flat),cur=p.currency||"listing currency";
 if(q){host.append(card("Estimated shares received",nf(q.shares)),card("Unspent cash",nf(q.remainder,2)+" "+cur),card("Costs and slippage",nf(q.drag,2)+" "+cur),card("Shares at 1Y mean before costs",nf(q.baseline,2)),card("Estimated sell / buy fees",nf(q.sellFee,2)+" / "+nf(q.buyFee,2)+" "+cur));}else host.append(note("Enter positive prices and valid non-negative costs."));
 const liq=Q.liquidity(p.aMedianVolume,p.bMedianVolume,Number(c.holding));
 $("ab-liquidity").textContent=liq?"Held shares as fraction of median volume: A "+nf(liq.aPct,2)+"% / B "+nf(liq.bPct,2)+"%. Not executable order-book liquidity.":"Median volume coverage insufficient.";
 const threshold=Number($("abThreshold").value),review=pairReview(p,threshold,target,c);
 $("abAlertText").textContent=pairDirectionLabel(review.direction)+" · "+review.status+" · "+(p.priceDate||"Matched price date unavailable")+(Number.isFinite(review.net)?" · Hypothetical net round-trip "+pct(review.net)+" if ratio returns to mean, B fixed, costs included, tax excluded.":"");
 $("abAlertText").classList.toggle("ab-alert",!!review.trigger&&$("abFollow").checked);
 const saved=watches();if($("abFollow").checked)saved[key(p)]={threshold};else delete saved[key(p)];try{localStorage.setItem(storeKey,JSON.stringify(saved))}catch{}
}
async function getHistory(t){
 if(historyCache.has(t))return historyCache.get(t);
 const promise=(async()=>{const entry=(d.licensed?.records||[]).find(p=>p.listingId===t&&p.priceType==="end_of_day"&&(p.publicDisplayPermitted===true||(p.publicDisplayPermitted===undefined&&p.redistributionPermitted===true))&&/^data\/licensed-reference-history\/[a-f0-9]{32}\.json$/.test(p.historyPath||""));if(!entry||!window.StockwatchNativeChart?.authorized)return null;const h=await load(entry.historyPath);return h&&window.StockwatchNativeChart.authorized(entry,h)&&Array.isArray(h.bars)&&h.bars.length?h:null;})();
 historyCache.set(t,promise);return promise;
}
function drawChart(points){
 const host=$("ab-chart"),inspect=$("ab-inspect");host.replaceChildren();inspect.replaceChildren();
 if(points.length<2){host.append(note(points.length?"Only one dated observation: "+points[0].date+" · "+nf(points[0].value,4):"No validated observations in this selection."));return;}
 const W=800,H=280,L=62,R=20,T=18,B=36,first=Date.parse(points[0].date),last=Date.parse(points.at(-1).date);
 const vals=points.map(p=>p.value),min=Math.min(...vals),max=Math.max(...vals),pad=(max-min||Math.abs(min)*.02||.01)*.12,lo=min-pad,hi=max+pad;
 const x=p=>L+(Date.parse(p.date)-first)/(last-first)*(W-L-R),y=v=>T+(hi-v)/(hi-lo)*(H-T-B);
 const path=points.map((p,i)=>(i?"L":"M")+x(p).toFixed(2)+" "+y(p.value).toFixed(2)).join(" ");
 host.innerHTML='<svg class="sw2-line ab-chart" viewBox="0 0 800 280" role="img" aria-label="Dated A/B ratio observations">'+[0,.25,.5,.75,1].map(f=>{const v=lo+f*(hi-lo);return '<line class="grid" x1="'+L+'" x2="'+(W-R)+'" y1="'+y(v)+'" y2="'+y(v)+'"/><text class="ax" x="'+(L-6)+'" y="'+(y(v)+4)+'" text-anchor="end">'+esc(nf(v,4))+'</text>'}).join("")+'<path d="'+path+'" stroke="#63a9e5" stroke-width="2.5" fill="none"/><text class="ax" x="'+L+'" y="270">'+esc(points[0].date)+'</text><text class="ax" x="'+(W-R)+'" y="270" text-anchor="end">'+esc(points.at(-1).date)+'</text><circle id="ab-dot" r="5" fill="#63a9e5"/></svg>';
 const label=node("label","Inspect recorded observation","ab-field"),slider=node("input"),out=node("output");slider.type="range";slider.min="0";slider.max=String(points.length-1);slider.value=slider.max;slider.setAttribute("aria-label","Inspect recorded ratio observation");label.append(slider,out);inspect.append(label);
 const paint=()=>{const p=points[Number(slider.value)];$("ab-dot").setAttribute("cx",x(p));$("ab-dot").setAttribute("cy",y(p.value));out.textContent=p.date+" · "+nf(p.value,4)+" A/B";};slider.oninput=paint;paint();
}
function renderHistory(){
 for(const b of document.querySelectorAll("[data-days]")){b.classList.toggle("active",Number(b.dataset.days)===days);b.setAttribute("aria-pressed",String(Number(b.dataset.days)===days));}
 const end=Date.parse(history.at(-1)?.date),points=days?history.filter(x=>Date.parse(x.date)>=end-days*86400000):history;
 $("ab-history-status").textContent=(licensed?"Authorized aligned daily closes":"Matched-session indicator snapshots only; licensed daily histories unavailable")+" · "+points.length+" observations"+(points.length?" · "+points[0].date+" to "+points.at(-1).date:"")+". Calendar spacing; no fabricated history. Legacy scan-date snapshots excluded.";
 drawChart(points);
 const s=alignedPairStats(points),r=Q.summary(points),host=$("ab-statistics");host.replaceChildren();
 if(s)host.append(card("Window mean",nf(s.mean,4)),card("Latest premium",pct(s.premium)),card("Window z-score",nf(s.z,2),"Requires 30 observations"),card("Median ratio",nf(r.median,4)),card("10th–90th percentile",nf(r.p10,4)+" / "+nf(r.p90,4)),card("Robust z-score",nf(r.robustZ,2),"Requires 30 observations and nonzero MAD"));
 const ep=licensed?thresholdEpisodes(points):null;
 $("ab-episodes").textContent=ep?"Walk-forward 60-observation reference · 2σ episodes: "+ep.entries+" · completed: "+ep.completed+" · unresolved: "+ep.unresolved+" · median completed sessions: "+nf(ep.medianSessions,1)+". Descriptive, not execution results.":"Threshold episode history requires more than 60 aligned licensed observations.";
}
function selectPair(p){
 chosen=p;days=365;const rev=++version;$("ab-pair").value=key(p);
 $("ab-summary").replaceChildren(card("Latest observed ratio",nf(p.ratio,4),p.priceDate||"Date unavailable"),card("A price",nf(p.aPrice,3)+" "+(p.currency||""),p.aLatestDate||"Date unavailable"),card("B price",nf(p.bPrice,3)+" "+(p.currency||""),p.bLatestDate||"Date unavailable"),card("1Y reference deviation",p.stationary?nf(p.z,2)+"σ":"Drifting","Split-half drift heuristic"),card("Historical range",nf(p.rangePct,2)+"%"),card("A premium vs B",Number.isFinite(p.aPrice)&&Number.isFinite(p.bPrice)&&p.bPrice>0?pct(100*(p.aPrice/p.bPrice-1)):"—"));
 const ref=$("ab-reference");ref.replaceChildren();
 if([p.meanRatio,p.sd,p.ratio].every(Number.isFinite)&&p.sd>0){
 const lo=p.meanRatio-3*p.sd,hi=p.meanRatio+3*p.sd,pos=Math.max(0,Math.min(100,(p.ratio-lo)/(hi-lo)*100)),track=node("div",undefined,"ab-track"),band=node("span",undefined,"ab-band"),mean=node("span",undefined,"ab-mean"),marker=node("span",undefined,"ab-marker");marker.style.left=pos+"%";track.setAttribute("role","img");track.setAttribute("aria-label","Latest ratio "+nf(p.ratio,4)+" versus historical mean "+nf(p.meanRatio,4));track.append(band,mean,marker);ref.append(note("One-year reference summary — not a historical price chart"),track,note("−2σ "+nf(p.meanRatio-2*p.sd,4)+" · Mean "+nf(p.meanRatio,4)+" · +2σ "+nf(p.meanRatio+2*p.sd,4)+" · Standard deviation "+nf(p.sd,4)+" · "+nf(p.days)+" observed sessions"));}
 else ref.append(note("No numeric one-year reference summary."));
 $("ab-rolling").replaceChildren(...[30,90,240].map(n=>card(n+" observations",nf(p.rolling?.[n]?.mean,4),Number.isFinite(p.rolling?.[n]?.z)?nf(p.rolling[n].z,2)+"σ":"Insufficient validated data")),card("Median daily volume A / B",nf(p.aMedianVolume)+" / "+nf(p.bMedianVolume)));
 $("ab-links").replaceChildren(link("A company research",companyUrl(p.a)),document.createTextNode(" · "),link("B company research",companyUrl(p.b)),document.createTextNode(" · "),link("Compare", "terminal-v2.html?tab=co&c="+encodeURIComponent(p.a+","+p.b)));
 const saved=watches()[key(p)];$("abFollow").checked=!!saved;$("abThreshold").value=["1","1.5","2","2.5"].includes(String(saved?.threshold))?String(saved.threshold):"2";calc();
 history=Q.series(d.observations?.sessionPairs?.[key(p)]||[]);licensed=false;renderHistory();
 Promise.all([getHistory(p.a),getHistory(p.b)]).then(([a,b])=>{if(rev!==version)return;const aligned=a?.redistributionPermitted===true&&b?.redistributionPermitted===true?alignedLicensedPair(a,b):[];if(aligned.length){history=aligned;licensed=true;renderHistory();}}).catch(()=>{});
}
function candidates(){
 const rows=d.candidates?.records,host=$("ab-candidates");$("ab-candidate-count").textContent=Array.isArray(rows)?nf(rows.length):"—";
 $("ab-candidate-status").textContent=Array.isArray(rows)?rows.length+" reference records · OpenFIGI source dated "+(d.candidates.sourceGenerated||"not reported"):"Candidate snapshot unavailable.";
 const checks=new Map((d.context?.shareClassCandidateChecks||[]).map(r=>[r.id,r]));
 const captions={source_unavailable:"Source unavailable",metadata_mismatch:"Provider identity not matched",currency_mismatch:"Currency mismatch",insufficient_aligned_observations:"Insufficient aligned prices",insufficient_volume:"Below volume threshold",price_checks_passed_identity_review_required:"Price checks passed · identity / rights review pending"};
 for(const r of rows||[]){if(!r?.a?.figi||!r?.b?.figi)continue;const c=card(r.venue,r.name,captions[checks.get(r.id)?.status]||"Collection check pending");c.append(link("A: "+r.a.ticker,"directory-v2.html?q="+encodeURIComponent(r.a.figi)),link("B: "+r.b.ticker,"directory-v2.html?q="+encodeURIComponent(r.b.figi)),note(Number.isFinite(checks.get(r.id)?.alignedObservations)?checks.get(r.id).alignedObservations+" aligned observations":"Alignment not reported"));host.append(c);}
}
async function start(){
 d=await loadAll({context:"data/context.json",observations:"data/spread-observations.json",candidates:"data/ab-research-candidates.json",licensed:"data/licensed-price-coverage.json"});candidates();
 all=(d.context?.shareClasses||[]).filter(valid);target=comparisonDate(d.context?.generated);
 $("ab-count").textContent=d.context?nf(all.length):"—";$("ab-stable").textContent=d.context?nf(all.filter(p=>p.stationary).length):"—";
 $("ab-fresh-count").textContent=d.context?nf(all.filter(p=>target&&p.priceDate===target&&p.aLatestDate===target&&p.bLatestDate===target&&p.latestPairEligible===true).length)+" / "+nf(all.length):"—";$("ab-target").textContent=target||"Comparison date unavailable";
 const newer=all.filter(p=>target&&p.priceDate>target&&p.aLatestDate===p.priceDate&&p.bLatestDate===p.priceDate&&p.latestPairEligible===true);
 $("ab-latest-session").textContent=newer.length?newer.length+" newer matched observations · excluded from closed-session threshold review":"";
 $("ab-status").textContent=d.context?"Scanner snapshot "+(d.context.generated||"undated")+" · "+(d.observations?"Ratio snapshots loaded":"Ratio snapshots unavailable")+" · "+(d.licensed?"Licensed registry: "+nf(d.licensed.records?.length||0)+" records":"Licensed registry unavailable"):"Share-class scanner context unavailable. Reference candidates remain separate.";
 $("pg-fresh").lastElementChild.textContent=d.context?"Source-dated ratios":"Scanner unavailable";
 const feed=node("table",undefined,"nk-table"),head=node("thead"),tr=node("tr");for(const h of ["Pair","A latest bar","B latest bar"])tr.append(node("th",h));head.append(tr);const body=node("tbody");feed.append(head,body);table(body,(d.context?.shareClassFeedHealth||[]).map(r=>[r.name,(r.aHealth?.status||"Unavailable")+" · "+(r.aHealth?.reportedDate||"—"),(r.bHealth?.status||"Unavailable")+" · "+(r.bHealth?.reportedDate||"—")]));$("ab-feed").append(feed);
 if(!all.length){$("ab-detail").hidden=true;$("ab-scenario").hidden=true;return}
 for(const p of all)$("ab-pair").append(new Option(p.name+" · "+key(p),key(p)));
 table($("ab-rows"),[...all].sort((a,b)=>(Number.isFinite(b.z)?Math.abs(b.z):-1)-(Number.isFinite(a.z)?Math.abs(a.z):-1)).map(p=>{const b=node("button",p.name,"nk-button nk-button--ghost"),c=node("div");b.type="button";b.onclick=()=>{selectPair(p);$("ab-detail").scrollIntoView({block:"start"})};c.append(b,note(p.priceDate||"Date unavailable"));const r=pairReview(p,2,target);return [c,nf(p.ratio,4),nf(p.z,2)+"σ",pairDirectionLabel(r.direction),pct(r.net),r.status]}));
 $("ab-pair").onchange=()=>selectPair(all.find(p=>key(p)===$("ab-pair").value));
 for(const b of document.querySelectorAll("[data-days]"))b.onclick=()=>{days=Number(b.dataset.days);renderHistory()};
 for(const id of ["abDirection","abHoldings","abFee","abSlippage","abFlat","abFollow","abThreshold"])$(id).addEventListener(["abDirection","abFollow","abThreshold"].includes(id)?"change":"input",calc);
 selectPair(all.find(p=>key(p)===params.get("pair"))||all.find(p=>p.stationary&&p.tradableRange)||all[0]);
}
start();
