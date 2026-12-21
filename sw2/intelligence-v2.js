import {$,esc,nf,drawer,load,loadAll,companyUrl,companyIndex,norm} from "./common-v2.js?v=2h2";
import {issuerResolver} from "./company-intelligence.js?v=2h4";
// Existing classic pure validators and typed graph builders, retained verbatim from v4.js.
// Do not promote review candidates or editorial classifications into commercial edges.
function reportedInvestments(data){
 const day=d=>typeof d==='string'&&/^\d{4}-\d{2}-\d{2}$/.test(d)&&Number.isFinite(Date.parse(d))&&new Date(d).toISOString().slice(0,10)===d;
 const month=d=>typeof d==='string'&&/^\d{4}-(0[1-9]|1[0-2])$/.test(d);
 const sourced=p=>{try{const u=new URL(p.sourceUrl);return u.protocol==='https:'&&u.hostname==='www.wilhelmsen.com'&&!u.username&&!u.password&&typeof p.sourceLocator==='string'&&day(p.publishedOn)&&p.publishedOn<=data.compiledOn}catch{return false}};
 if(data?.schemaVersion!==1||!day(data.compiledOn)||!Array.isArray(data.owners))return [];
 const out=[],seen=new Set();
 for(const o of data.owners){
  if(o?.id!=='wilh-wilhelmsen-holding'||!Array.isArray(o.listingTickers)||o.listingTickers.join(',')!=='WWI.OL,WWIB.OL'||!Array.isArray(o.investments))continue;
  for(const r of o.investments){
   if(!r||typeof r.targetId!=='string'||!r.targetId.match(/^[a-z0-9-]+$/)||typeof r.targetName!=='string'||seen.has(r.targetId)||!['associate','joint_venture'].includes(r.relationship)||!Array.isArray(r.ownership))continue;
   if(r.targetTicker!==null&&({'wallenius-wilhelmsen':'WAWI.OL','reach-subsea':'REACH.OL'})[r.targetId]!==r.targetTicker)continue;
   const ownership=r.ownership.filter(p=>p&&sourced(p)&&(p.precision==='day'?day(p.asOf):p.precision==='month'&&month(p.asOf))&&p.asOf<=p.publishedOn&&Number.isFinite(p.percent)&&p.percent>=0&&p.percent<=100).sort((a,b)=>a.asOf.localeCompare(b.asOf));
   if(!ownership.length||new Set(ownership.map(p=>p.asOf)).size!==ownership.length)continue;
   const financial=p=>p&&sourced(p)&&day(p.periodEnd)&&p.periodEnd<=p.publishedOn&&Number.isFinite(p.usdMillion);
   const profitContribution=(Array.isArray(r.profitContribution)?r.profitContribution:[]).filter(financial).sort((a,b)=>a.periodEnd.localeCompare(b.periodEnd));
   const bookValue=financial(r.bookValue)&&r.bookValue.usdMillion>=0?r.bookValue:null;
   seen.add(r.targetId);out.push({...r,ownerId:o.id,ownerName:o.name,ownerTickers:o.listingTickers,ownership,bookValue,profitContribution});
  }
 }
 return out;
}

function researchUniverse(monitored,targets,coverage){
 const venues={XOSL:'Oslo',XSTO:'Stockholm',XCSE:'Copenhagen',XHEL:'Helsinki',XETR:'XETRA',XPAR:'Paris',XLON:'London',XSWX:'SIX Swiss',XAMS:'Amsterdam'};
 const suffix={Oslo:'.OL',Stockholm:'.ST',Copenhagen:'.CO',Helsinki:'.HE',XETRA:'.DE',Paris:'.PA',London:'.L','SIX Swiss':'.SW',Amsterdam:'.AS'};
 const norm=s=>String(s||'').toUpperCase().replace(/[\s./-]+/g,'');
 const keys=new Set(monitored.map(r=>{const s=suffix[r.exchange];return s&&r.ticker.endsWith(s)?r.exchange+':'+norm(r.ticker.slice(0,-s.length)):null}).filter(Boolean));
 const byId=new Map((coverage?.records||[]).map(r=>[r.id,r]));
 const used=new Set(),extra=[];
 for(const t of targets?.targets||[]){
  if(!t.id||!t.symbol||!t.name||!venues[t.mic]||used.has(t.id))continue;
  used.add(t.id);
  if(keys.has(venues[t.mic]+':'+norm(t.symbol)))continue;
  const evidence=byId.get(t.id);
  const match=evidence&&evidence.mic===t.mic&&evidence.symbol===t.symbol?evidence:null;
  extra.push({ticker:'ref:'+t.id,name:t.name,exchange:venues[t.mic],sector:t.sector||'Research / unclassified',referenceOnly:true,unavailable:true,symbol:t.symbol,mic:t.mic,isin:t.isin,referenceId:t.id,mappingStatus:match?.mappingStatus||'awaiting_mapping',figi:match?.currentCandidate?.figi||null});
 }
 return [...monitored,...extra];
}

function referenceCatalogRows(data){
 const seen=new Set(),out=[];
 for(const x of data?.records||[]){
  if(!x||typeof x.figi!=='string'||!/^[A-Z0-9]{12}$/.test(x.figi)||!x.mic||!x.name||!x.ticker)continue;
  const id=x.mic+':'+x.figi;if(seen.has(id))continue;seen.add(id);
  out.push({ticker:'registry:'+id,name:x.name,symbol:x.ticker,exchange:x.venue||x.mic,mic:x.mic,figi:x.figi,sector:x.sectorStatus==='editorial_candidate'&&typeof x.sector==='string'&&x.sector.trim()?x.sector:'Reference / unclassified',sectorStatus:x.sectorStatus==='editorial_candidate'?'editorial_candidate':null,referenceOnly:true,registryOnly:true,unavailable:true});
 }
 return out;
}

function gridListingRows(data){
 const seen=new Set(),out=[];
 if(data?.schemaVersion!==1||!Array.isArray(data.records)||data.records.length>1000)return out;
 for(const r of data.records){if(!r||!/^grid:[A-Z0-9]{4}:[A-Za-z0-9.]+$/.test(r.id)||seen.has(r.id)||r.id!=='grid:'+r.mic+':'+r.symbol||!r.name||!r.market||r.priceStatus!=='not_connected'||r.priceDate!==null)continue;seen.add(r.id);out.push({ticker:r.id,name:r.name,symbol:r.symbol,exchange:r.market,mic:r.mic,isin:r.isin,sector:r.sector,referenceOnly:true,gridListing:true,unavailable:true});}return out;
}

function usSeedRows(data){
 return data?.schemaVersion===1&&Array.isArray(data.records)?data.records.filter(r=>r&&/^(XNAS|XNYS):[A-Z][A-Z0-9.-]{0,9}$/.test(r.id)&&r.id===r.mic+':'+r.symbol&&/^\d{10}$/.test(r.cik)&&r.identityStatus==='sec_ticker_exchange_association'&&r.quoteStatus==='not_connected'&&r.currency==='USD'&&r.sourceUrl==='https://www.sec.gov/files/company_tickers_exchange.json'):[];
}

function intelligenceGraph(listings,rules,identities,investments){
 const nodes=new Map(),edges=new Map();
 const node=(id,type,label,extra={})=>{if(!nodes.has(id))nodes.set(id,{id,type,label,...extra});return id};
 const edge=(from,to,type,evidence)=>edges.set(JSON.stringify([from,to,type]),{from,to,type,evidence});
 const config=rules||{};
 const datasets=new Map((config.datasets||[]).map(x=>[x.id,x]));
 const candidates=new Map();
 for(const x of identities?.figiCandidates||[]){if(!candidates.has(x.ticker))candidates.set(x.ticker,[]);candidates.get(x.ticker).push(x)}
 for(const r of listings){
  const id=node('listing:'+r.ticker,'listing',r.name,{ticker:r.ticker,referenceOnly:!!r.referenceOnly,href:r.gridListing?'company.html?ticker='+encodeURIComponent(r.ticker):r.registryOnly?'directory.html?q='+encodeURIComponent(r.figi):r.referenceOnly?'company.html?ticker='+encodeURIComponent('ref:'+r.referenceId):'company.html?ticker='+encodeURIComponent(r.ticker)});
  const sector=r.sector||'Unclassified',s=node('sector:'+sector,'sector',sector,{href:'stocks.html?sector='+encodeURIComponent(sector)});
  if(!r.registryOnly)edge(id,s,'classified_as','Stockwatch editorial sector classification');
  if(r.exchange){const v=node('venue:'+r.exchange,'venue',r.exchange);edge(id,v,'directory_venue','Listing directory metadata; not issuer domicile')}
  const options=candidates.get(r.ticker)||[];
  const figi=r.referenceOnly?(r.mappingStatus==='candidate'?r.figi:null):(options.length===1?options[0].figi:null);
  if(typeof figi==='string'&&/^[A-Z0-9]{12}$/.test(figi)){const m=node('figi:'+figi,'identifier',figi,{href:'research.html'});edge(id,m,'candidate_identifier','OpenFIGI mapping candidate; not independently verified')}
  for(const rule of config.rules||[]){
   if(!rule.sectors?.includes(sector))continue;
   for(const did of rule.datasets||[]){const d=datasets.get(did);if(!d)continue;
    const target=node('dataset:'+did,'dataset',d.label,{href:d.href,source:d.source,file:d.file,key:d.key});
    edge(s,target,'research_context',rule.reason);
   }
  }
 }
 if(investments)for(const r of reportedInvestments(investments)){
  const issuer=node('issuer:'+r.targetId,'issuer',r.targetName,{href:r.targetTicker&&nodes.has('listing:'+r.targetTicker)?'company.html?ticker='+encodeURIComponent(r.targetTicker):null});
  const last=r.ownership.at(-1),evidence=String(last.percent)+'% reported ownership · '+last.asOf+' · '+last.sourceLocator;
  for(const ticker of r.ownerTickers){const id='listing:'+ticker;if(nodes.has(id))edge(id,issuer,'reported_investment',evidence)}
  if(r.targetTicker&&nodes.has('listing:'+r.targetTicker))edge(issuer,'listing:'+r.targetTicker,'issuer_listing','Explicit investee listing binding');
 }
 return {schemaVersion:1,nodes:[...nodes.values()],edges:[...edges.values()]};
}

function graphNeighborhood(graph,ticker){
 const id='listing:'+ticker,center=graph.nodes.find(n=>n.id===id);if(!center)return null;
 const direct=graph.edges.filter(e=>e.from===id),sector=direct.find(e=>e.type==='classified_as')?.to;
 const nodeById=new Map(graph.nodes.map(n=>[n.id,n]));
 const context=graph.edges.filter(e=>e.from===sector&&e.type==='research_context').map(e=>({...nodeById.get(e.to),evidence:e.evidence}));
 const peers=graph.edges.filter(e=>e.to===sector&&e.type==='classified_as'&&e.from!==id).map(e=>nodeById.get(e.from)).filter(Boolean).sort((a,b)=>a.label.localeCompare(b.label));
 return {center,direct:direct.map(e=>({...nodeById.get(e.to),evidence:e.evidence,relation:e.type})),context,peers};
}
function companyOperatingRows(data,ticker){
 const date=d=>typeof d==='string'&&/^\d{4}-\d{2}-\d{2}$/.test(d)&&Number.isFinite(Date.parse(d))&&new Date(d).toISOString().slice(0,10)===d;
 if(data?.schemaVersion!==1||!date(data.compiledOn)||!Array.isArray(data.companies))return [];
 const hosts={'WAWI.OL':'www.walleniuswilhelmsen.com','HAUTO.OL':'www.hoeghautoliners.com'};
 const counts=new Map();for(const c of data.companies)counts.set(c?.ticker,(counts.get(c?.ticker)||0)+1);
 return data.companies.filter(c=>c&&Object.hasOwn(hosts,c.ticker)&&counts.get(c.ticker)===1&&(!ticker||c.ticker===ticker)&&typeof c.issuer==='string'&&typeof c.scope==='string'&&Array.isArray(c.series)).map(c=>{
  const seen=new Set(),series=[];
  for(const v of c.series||[]){
   if(!v||typeof v.key!=='string'||seen.has(v.key)||typeof v.label!=='string'||typeof v.unit!=='string'||!['monthly','quarterly'].includes(v.frequency)||!Array.isArray(v.observations))continue;
   seen.add(v.key);
   const duplicates=new Map();
   for(const p of v.observations||[])duplicates.set(p?.periodEnd,(duplicates.get(p?.periodEnd)||0)+1);
   const observations=v.observations.filter(p=>{
    if(!p||duplicates.get(p.periodEnd)!==1||!date(p.periodEnd)||!date(p.publishedOn)||p.periodEnd>p.publishedOn||p.publishedOn>data.compiledOn||!Number.isFinite(p.value)||p.value<0)return false;
    if(v.unit==='%'&&p.value>100)return false;
    try{const u=new URL(p.sourceUrl);return u.protocol==='https:'&&!u.username&&!u.password&&typeof p.sourceLocator==='string'&&(u.hostname===hosts[c.ticker]||(c.ticker==='HAUTO.OL'&&u.hostname==='live.euronext.com'&&/^\/en\/products\/equities\/company-news\/\d{4}-\d{2}-\d{2}-hoegh-autoliners-asa-hauto-[a-z]+-\d{4}-trading-update$/.test(u.pathname)))}catch{return false}
   }).sort((a,b)=>a.periodEnd.localeCompare(b.periodEnd));
   if(observations.length)series.push({...v,observations});
  }
  return {...c,series};
 }).filter(c=>c.series.length);
}
const preview={"unlisted.html":"unlisted-v2.html","directory.html":"directory-v2.html","search.html":"search-v2.html","intelligence.html":"intelligence-v2.html","investment-themes.html":"themes-v2.html","investment-themes.html#theme-opportunity-radar":"themes-v2.html#theme-opportunity-radar","spreads.html":"spreads-v2.html","shorts.html":"shorts-v2.html"};
for(const a of document.querySelectorAll(".sw2-nav a")){const p=preview[a.getAttribute("href")];if(p){a.href=p;a.classList.toggle("active",p==="intelligence-v2.html");if(p==="intelligence-v2.html")a.setAttribute("aria-current","page");else a.removeAttribute("aria-current");}}
drawer();
const params=new URLSearchParams(location.search),rel=window.StockwatchRelationships,industry=window.StockwatchIndustry;
const types={supplies:"Supply",supply_contract:"Supply contract",service_contract:"Service contract",equity_investment:"Equity investment",financing:"Financing",debt_repayment:"Debt repayment",arrangement:"Financing arrangement",acquisition:"Proposed acquisition",partnership:"Partnership",asset_transfer:"Asset transfer"};
const node=(tag,value,cls)=>{const e=document.createElement(tag);if(value!==undefined)e.textContent=value;if(cls)e.className=cls;return e};
const external=(label,url)=>{try{const u=new URL(url);if(u.protocol!=="https:"||u.username||u.password)return node("span","Source unavailable");const a=node("a",label+" ↗");a.href=u.href;a.target="_blank";a.rel="noopener noreferrer";return a}catch{return node("span","Source unavailable")}};
const local=(label,href)=>{const a=node("a",label+" ↗");a.href=href;return a};
const card=(...children)=>{const c=node("article",undefined,"ig-card");c.append(...children);return c};
const note=s=>node("p",s,"nk-source");
function listingLink(r){return r.registryOnly?"directory-v2.html?q="+encodeURIComponent(r.figi):r.referenceOnly?"company.html?ticker="+encodeURIComponent(r.ticker):companyUrl(r.ticker)}
function contextLink(h){const m={"shipping.html":"shipping-v2.html","commodities.html":"commodities-v2.html","materials.html":"materials-v2.html","real-estate.html":"housing-v2.html","terminal.html?research=official":"terminal-v2.html?tab=econ"};return m[h]||(/^[a-z-]+\.html(?:\?research=official)?$/.test(h||"")?h:"research.html")}
function empty(host,s){host.replaceChildren(note(s))}
function commercial(d){
 const g=rel.graph(d.relationships),sel=$("ig-company"),kind=$("ig-kind"),depth=$("ig-hops");
 const review=d.review?.candidates;
 $("ig-leads").textContent=Array.isArray(review)?nf(review.length):"—";
 if(!g.nodes.size){$("ig-commercial-status").textContent="Documented commercial network unavailable.";empty($("ig-records"),"No relationships inferred.");return}
 $("ig-entities").textContent=nf(g.nodes.size);$("ig-edges").textContent=nf(g.edges.length);
 for(const n of [...g.nodes.values()].sort((a,b)=>a.name.localeCompare(b.name)))sel.append(new Option(n.name,n.id));
 for(const [k,v] of Object.entries(types))kind.append(new Option(v,k));
 const {lookup,resolve}=issuerResolver(companyIndex(d)||[]);
 const ticker=params.get("ticker"),issuer=lookup(ticker);
 const matches=issuer?[...g.nodes.values()].filter(n=>resolve(n)===issuer):[];
 const requested=params.get("entity")||(issuer?(matches.length===1?matches[0].id:null):rel.entityForListing(d.relationships,ticker));
 sel.value=g.nodes.has(requested)?requested:g.nodes.has("nvidia")?"nvidia":[...g.nodes.keys()][0];
 function draw(){
  const id=sel.value,n=rel.neighborhood(g,id,kind.value,Number(depth.value)),center=g.nodes.get(id);
  $("ig-commercial-status").textContent="Compiled "+d.relationships.compiledOn+" · "+nf(n.edges.length)+" matching disclosed relationships";
  const net=node("div",undefined,"ig-network");
  for(const direction of ["incoming","center","outgoing"]){
   const col=node("div");if(direction==="center"){
    const company=resolve(center);
    col.className="ig-center";
    col.append(node("small","Selected entity"),node("strong",center.name),node("small",company?.id||center.listingId||"No mapped stock listing"));
    if(company)col.append(local("Open company map",companyUrl(company.id)+"#intelligence-map"));
    else if(center.listingId)col.append(local("Search company research","company-preview.html?q="+encodeURIComponent(center.listingId)));
   }
   else{col.append(node("strong",direction==="incoming"?"Incoming →":"→ Outgoing"));const edges=n.edges.filter(e=>direction==="incoming"?e.to===id:e.from===id);if(!edges.length)col.append(note("No documented connections in this direction."));for(const e of edges){const other=g.nodes.get(direction==="incoming"?e.from:e.to);const button=node("button",other.name+" · "+types[e.type],"nk-button nk-button--ghost");button.type="button";button.dataset.entity=other.id;button.onclick=()=>{sel.value=other.id;draw()};col.append(button,note(e.subject));}}
   net.append(col);
  }
  $("ig-network").replaceChildren(net);
  $("ig-photo").innerHTML=center.listingId?rel.photo(d.photos,center.listingId):"";
  const records=$("ig-records");records.replaceChildren();
  for(const e of n.edges){const c=card(node("small",types[e.type]+" · disclosed "+e.disclosedOn),node("strong",g.nodes.get(e.from).name+" → "+g.nodes.get(e.to).name),node("p",e.subject),node("b",rel.amountLabel(e.amount)),node("small","Status: "+(e.status||"not reported")+" · reviewed "+e.reviewedOn));c.dataset.edge=e.id;if(e.conditions)c.append(note(e.conditions));if(e.deliveryWindow)c.append(note("Expected delivery: "+e.deliveryWindow));c.append(external(e.sourceLocator,e.sourceUrl));records.append(c);}
  if(!n.edges.length)empty(records,"No documented relationships match this filter.");
 }
 for(const el of [sel,kind,depth])el.onchange=draw;draw();
}
function instruments(d){
 const live=new Map((d.signals?.companies||[]).map(x=>[x.ticker,x]));
 const monitored=(d.watchlist?.tickers||[]).map(w=>live.has(w.ticker)?{...w,...live.get(w.ticker)}:w);
 const base=[...researchUniverse(monitored,d.targets,d.coverage),...referenceCatalogRows(d.expansion)];
 const ids=new Set(base.map(r=>r.ticker)),list=[...base,...gridListingRows(d.grid).filter(r=>!ids.has(r.ticker))].sort((a,b)=>a.name.localeCompare(b.name));
 if(!list.length){$("ig-instrument-status").textContent="Curated listing data unavailable.";return}
 const graph=intelligenceGraph(list,d.config,d.identities,d.investments),byId=new Map(list.map(r=>[r.ticker,r]));
 $("ig-listings").textContent=nf(list.length);
 const missing=["watchlist","targets","coverage","expansion","grid","config","identities","investments"].filter(k=>!d[k]);
 $("ig-instrument-status").textContent=nf(graph.nodes.length)+" typed nodes · "+nf(graph.edges.length)+" evidence and context links · "+nf(graph.nodes.filter(n=>n.type==="dataset").length)+" context series"+(missing.length?" · Unavailable: "+missing.join(", "):"");
 const query=$("ig-query"),sel=$("ig-listing");let current=byId.has(params.get("ticker"))?params.get("ticker"):byId.has("FRO.OL")?"FRO.OL":list[0].ticker,peerLimit=12,version=0;
 const options=()=>{const q=norm(query.value);const found=list.filter(r=>norm(r.name+" "+r.ticker+" "+(r.symbol||"")).includes(q));sel.replaceChildren(...found.map(r=>new Option(r.name+" · "+r.ticker,r.ticker)));if(found.some(r=>r.ticker===current))sel.value=current;else current=sel.value;};
 const pick=id=>{current=id;query.value="";options();peerLimit=12;draw()};
 const cache=new Map(),get=path=>{if(!/^data\/(?:economic-feeds|open-data|shipping-open|shipping-ports|shipping-connectivity|entsoe-open|free-research)\.json$/.test(path||""))return Promise.resolve(null);if(!cache.has(path))cache.set(path,load(path));return cache.get(path)};
 const ownership=reportedInvestments(d.investments);
 function draw(){
  const rev=++version,n=graphNeighborhood(graph,current),r=byId.get(current);
  for(const id of ["ig-instrument","ig-ownership","ig-context","ig-drivers","ig-peers"])$(id).replaceChildren();
  $("ig-more").hidden=true;$("ig-peer-status").textContent="";
  if(!n||!r||!sel.options.length){empty($("ig-instrument"),"No matching listings.");return}
  const center=card(node("small",r.referenceOnly?"Reference only":"Monitored listing"),local(n.center.label,listingLink(r)),note("Selected instrument record · "+r.ticker));center.classList.add("ig-center");
  const branches=node("div",undefined,"ig-grid");
  for(const x of n.direct){branches.append(card(node("small",({identifier:"Unverified identifier candidate",sector:"Editorial sector",issuer:"Reported investment",venue:"Directory venue"})[x.type]||x.type),node("strong",x.label),note(x.evidence)));}
  $("ig-instrument").append(center,branches,note("Venue is not domicile; sector and identifier candidates are not evidence of ownership or transactions."));
  const holdings=ownership.filter(x=>x.ownerTickers.includes(current)||x.targetTicker===current);
  for(const x of holdings){const last=x.ownership.at(-1),profit=x.profitContribution.at(-1),c=card(node("strong",x.ownerName+" → "+x.targetName),node("b",nf(last.percent,2)+"% ownership · "+last.asOf),note(x.relationship.replaceAll("_"," ")+" · published "+last.publishedOn));if(profit)c.append(note("Equity-accounted profit contribution: USD "+nf(profit.usdMillion,1)+"m · "+profit.periodEnd));if(x.bookValue)c.append(note("Accounting book value: USD "+nf(x.bookValue.usdMillion,1)+"m · "+x.bookValue.periodEnd));const detail=node("details");detail.append(node("summary","Ownership observations"));for(const h of x.ownership)detail.append(note(h.asOf+" · "+nf(h.percent,2)+"% · published "+h.publishedOn),external(h.sourceLocator,h.sourceUrl));c.append(detail,external(last.sourceLocator,last.sourceUrl));const outgoing=x.ownerTickers.includes(current),target=outgoing?x.targetTicker:x.ownerTickers[0],quote=live.get(target);
  if(quote&&Number.isFinite(quote.close)&&quote.date)c.append(note("Related share price: "+nf(quote.close,3)+" "+(quote.currency||"currency not reported")+" · "+quote.date));
  else c.append(note("Related dated share price unavailable."));
  const rate=outgoing&&x.targetTicker?companyOperatingRows(d.operating,x.targetTicker)[0]?.series.find(v=>v.key==="net_freight"):null,lastRate=rate?.observations.at(-1);
  if(lastRate)c.append(note("Investee "+rate.label+": "+nf(lastRate.value,3)+" "+rate.unit+" · "+lastRate.periodEnd),external(lastRate.sourceLocator,lastRate.sourceUrl),local("Investee freight history","company.html?ticker="+encodeURIComponent(x.targetTicker)+"#issuerOperatingMetrics"));
  if(x.targetTicker)c.append(local("Investee research",companyUrl(x.targetTicker)));$("ig-ownership").append(c);}
  if(!holdings.length)empty($("ig-ownership"),"No reviewed ownership records for this listing.");
  for(const x of n.context){const c=card(node("small",x.source),local(x.label,contextLink(x.href)),note(x.evidence),note("Checking published coverage…"));$("ig-context").append(c);get(x.file).then(payload=>{if(rev!==version)return;const desc=industry.describe(x,payload);c.lastElementChild.textContent=desc.status+" · "+(desc.count??0)+" records"+(desc.period?" · "+desc.period:"")+(desc.unit?" · "+desc.unit:"");if(desc.license)c.append(note(desc.license));if(desc.source)c.append(external("Original source",desc.source));});}
  if(!n.context.length)empty($("ig-context"),"No curated contextual series. No exposure inferred.");
  industry.mount($("ig-drivers"),{config:d.config,sector:n.direct.find(x=>x.type==="sector")?.label,ticker:current,load:get});
  $("ig-peer-status").textContent=nf(n.peers.length)+" sector peers · classification only";
  for(const x of n.peers.slice(0,peerLimit)){const b=node("button",x.label,"nk-button nk-button--ghost");b.type="button";b.onclick=()=>pick(x.ticker);$("ig-peers").append(card(b,note(x.referenceOnly?"Reference only":"Monitored listing")));}
  $("ig-more").hidden=n.peers.length<=peerLimit;
 }
 query.oninput=()=>{options();peerLimit=12;draw()};sel.onchange=()=>{current=sel.value;peerLimit=12;draw()};$("ig-more").onclick=()=>{peerLimit+=12;draw()};options();draw();
}
function us(d){const records=usSeedRows(d.us),host=$("ig-us");let limit=12;$("ig-us-status").textContent=d.us?nf(records.length)+" SEC-associated reference listings · not connected prices":"US reference snapshot unavailable";function draw(){host.replaceChildren();for(const r of records.slice(0,limit))host.append(card(local(r.name,"company.html?ticker="+encodeURIComponent(r.id)),note(r.exchange+" · "+r.symbol),note(r.group),external("SEC source",r.sourceUrl)));$("ig-us-more").hidden=records.length<=limit;}$("ig-us-more").onclick=()=>{limit+=12;draw()};draw();}
async function start(){
 const d=await loadAll({issuersV1:"data/company-directory-v1.json",onboard:"data/onboarding-registry.json",relationships:"data/company-relationships.json",review:"data/relationship-review.json",photos:"data/company-image-catalog.json",watchlist:"watchlist.json",signals:"data/signals.json",targets:"data/research-targets.json",coverage:"data/research-coverage.json",expansion:"data/research-expansion.json",grid:"data/grid-listing-expansion-v1.json",config:"data/intelligence-context.json",identities:"data/registered-source-status.json",investments:"data/issuer-investments.json",operating:"data/company-operating-metrics.json",us:"data/us-equity-seed.json"});
 for(const [fn,status] of [[commercial,"ig-commercial-status"],[instruments,"ig-instrument-status"],[us,"ig-us-status"]]){try{fn(d)}catch{$(status).textContent="Source data unavailable or invalid; no records inferred.";}}
 $("pg-fresh").lastElementChild.textContent="Source-dated research";
}
start();
