import {$,esc,safeUrl,num,nf,pct,loadAll,universe,companyUrl,multiChart,drawer} from "./common-v2.js";
import {normalized,aligned,period} from "./re-calendar-v2.mjs";
import {buildMaritimePulse} from "../scripts/maritime-pulse-v121.mjs";
const root=$("re-content"), status=$("re-status"), kind=document.body.dataset.rebuild;
const empty="No eligible observations in this published snapshot.";
const arr=x=>Array.isArray(x)?x:[];
const missingSnapshots=new Set();
async function loadChecked(paths){const d=await loadAll(paths);for(const [key,path] of Object.entries(paths))if(d[key]===null)missingSnapshots.add(path);return d;}
const fmt=v=>num(v)===null?"Unavailable":nf(v,Math.abs(v)<100?2:0);
const src=(url,label="Source")=>safeUrl(url)?'<a href="'+esc(url)+'" target="_blank" rel="noopener noreferrer">'+esc(label)+' ↗</a>':esc(label);
const text=v=>esc(v??"Not reported");
const card=(title,desc,body)=>{const s=document.createElement("section");s.className="nk-card";s.innerHTML="<h2>"+esc(title)+"</h2><p class='re-note'>"+esc(desc)+"</p>"+body;root.append(s);return s;};
const kpis=items=>'<div class="re-kpis">'+items.map(([a,b,c])=>'<div class="re-kpi"><span class="nk-label">'+esc(a)+'</span><strong>'+esc(b)+'</strong><span class="nk-source">'+esc(c)+'</span></div>').join("")+'</div>';
function table(host,heads,rows,limit=35){
  limit=Math.min(limit,window.matchMedia("(max-width: 640px)").matches?10:20);
  let page=0;
  const draw=()=>{host.innerHTML='<div class="re-table" tabindex="0" role="region" aria-label="Research data table" style="--re-table-width:'+Math.max(300,heads.length*105)+'px"><table class="nk-table"><thead><tr>'+heads.map(h=>'<th scope="col">'+esc(h)+'</th>').join("")+'</tr></thead><tbody>'+rows.slice(page*limit,(page+1)*limit).map(r=>'<tr>'+r.map(v=>'<td>'+v+'</td>').join("")+'</tr>').join("")+'</tbody></table></div>'+(rows.length?'<div class="re-pager"><button type="button" data-prev>Previous</button><span>'+ (page*limit+1)+'–'+Math.min(rows.length,(page+1)*limit)+' of '+nf(rows.length)+'</span><button type="button" data-next>Next</button></div>':'<p class="re-note">'+empty+'</p>');
  const prev=host.querySelector("[data-prev]"),next=host.querySelector("[data-next]");
  if(prev){prev.disabled=page===0;next.disabled=(page+1)*limit>=rows.length;prev.onclick=()=>{page--;draw()};next.onclick=()=>{page++;draw()};}};
  draw();
}
const points=(history,frequency)=>normalized(history,frequency).points;
function choices(el,values){el.replaceChildren(...values.map(([id,label])=>new Option(label,id)));}
function seriesCard(title,note,series){
 const list=arr(series).filter(s=>points(s.history,s.frequency).length);
 const box=card(title,note,'<div class="re-controls"><label>Series <select data-series></select></label><label>Range <select data-range><option value="1">1 year</option><option value="3">3 years</option><option value="5">5 years</option><option value="10">10 years</option><option value="0" selected>All</option></select></label><label>Compare with <select data-compare></select></label></div><div data-latest></div><div data-chart></div><p data-source class="nk-source"></p><details><summary>Source observations</summary><div data-rows></div></details>');
 const a=box.querySelector("[data-series]"),b=box.querySelector("[data-compare]"),range=box.querySelector("[data-range]");
 choices(a,list.map((s,i)=>[i,s.label]));choices(b,[["","None"],...list.map((s,i)=>[i,s.label])]);
 const draw=()=>{const main=list[+a.value];if(!main){box.querySelector("[data-chart]").textContent=empty;return;}
 const other=b.value!==""?list[+b.value]:null;
 const selected=[main,...(other&&other!==main?[other]:[])],h=selected.map(s=>points(s.history,s.frequency));
 const indexed=selected.length>1&&!/percent|%/i.test(main.unit||"");
 const alignedData=aligned(selected,Number(range.value),{indexed}),base=alignedData.base||null;
 const chart=box.querySelector("[data-chart]");
 if(alignedData.error)chart.textContent=alignedData.error;
 else multiChart(chart,alignedData.labels,selected.map((s,i)=>({name:s.label,values:alignedData.values[i]})),{unit:base?"index":main.unit||"",base:base?100:null});
 box.querySelector("[data-latest]").innerHTML=kpis(selected.map((s,i)=>[s.label,fmt(h[i].at(-1)[1]),h[i].at(-1)[0]+" · "+(s.unit||"Unit not reported")]));
 box.querySelector("[data-source]").innerHTML=selected.map(s=>src(s.url,s.provider||"Original source")+" · "+esc(s.unit||"")).join(" · ")+(base?" · Common-period index = 100 on "+esc(base)+". Not a comparison of absolute levels.":"")+" · Missing periods remain gaps; no interpolation.";
 table(box.querySelector("[data-rows]"),["Period","Value","Unit","Source flag"],arr(main.history).slice().reverse().map(p=>[text(Array.isArray(p)?p[0]:p.date||p.period||p.periodEnd),fmt(Array.isArray(p)?p[1]:p.value),text(main.unit),text(Array.isArray(p)?p[2]:p.flag)]));
 };a.onchange=draw;b.onchange=draw;range.onchange=draw;draw();
}
const seriesFrom=d=>arr(d?.series).map(s=>({label:s.label,unit:s.unit,history:s.history,frequency:s.frequency,url:s.sourceUrl||d.sourceUrl,provider:s.provider||d.provider||d.source?.name||"Original source"}));
const geo={lon0:10,scale:2104.2275,x0:-5695.3652,y0:-2749.6217,w:11391,h:4982};
function project(lon,lat){const A1=1.340264,A2=-0.081106,A3=0.000893,A4=0.003796,M=Math.sqrt(3)/2,l=((((lon-geo.lon0+180)%360)+360)%360-180)*Math.PI/180,th=Math.asin(M*Math.sin(lat*Math.PI/180)),t2=th*th,t6=t2*t2*t2;return [2*l*Math.cos(th)/(Math.sqrt(3)*(A1+3*A2*t2+t6*(7*A3+9*A4*t2)))*geo.scale-geo.x0,-th*(A1+A2*t2+t6*(A3+A4*t2))*geo.scale-geo.y0];}

const coordinate=p=>Array.isArray(p)&&p.length===2&&num(p[0])!==null&&num(p[1])!==null&&Math.abs(p[0])<=180&&Math.abs(p[1])<=90;
function projectedPath(coords,closed=false){
 if(!arr(coords).length||!coords.every(coordinate))return "";
 let d="",prev=null;
 for(const p of coords){const [x,y]=project(...p);if(prev&&Math.abs(x-prev)>geo.w/2){if(closed)return "";d+="M";}else d+=prev?"L":"M";d+=x.toFixed(1)+","+y.toFixed(1)+" ";prev=x;}
 return d+(closed?"Z":"");
}
function mapCard(title,note,rows,source,{layers=null,borders=null,clusterPorts=false,onSelect=null}={}){
 const layerList=layers||[["Locations",rows]];
 const box=card(title,note,'<div class="re-controls">'+(layers?'<label>Map layer <select data-layer></select></label>':'')+'<label>Region / category <select data-group></select></label><label>Find a location <input type="search" data-find></label><button type="button" data-reset>World view</button><button type="button" data-zoom="in">Zoom in</button><button type="button" data-zoom="out">Zoom out</button>'+(borders?'<label><input type="checkbox" data-borders checked> Country boundaries</label>':'')+'</div><svg class="re-map" viewBox="0 0 11391 4982" role="group" aria-label="'+esc(title)+'"><image href="brand/world-equalearth-sw2.svg" width="11391" height="4982"/><g data-boundaries></g><g data-dots></g></svg><p class="re-map-info" data-info role="status">Select a location on the map or in the list.</p><div data-locations></div><p class="nk-source">'+src(source)+" · Natural Earth public-domain basemap</p>");
 const select=box.querySelector("[data-group]"),find=box.querySelector("[data-find]"),svg=box.querySelector("svg"),dots=box.querySelector("[data-dots]"),layer=box.querySelector("[data-layer]");
 let good=[],visible=[],clusters=[],view=[0,0,geo.w,geo.h];
 function setView(x,y,w){w=Math.max(700,Math.min(geo.w,w));const h=w*geo.h/geo.w;view=[Math.max(0,Math.min(geo.w-w,x-w/2)),Math.max(0,Math.min(geo.h-h,y-h/2)),w,h];svg.setAttribute("viewBox",view.join(" "));paint();}
 function reset(){view=[0,0,geo.w,geo.h];svg.setAttribute("viewBox","0 0 11391 4982");paint();}
 function focus(r){const [x,y]=project(r.lon,r.lat);setView(x,y,2400);box.querySelector("[data-info]").innerHTML=esc(r.label)+" · "+esc(r.group)+" · "+esc(r.detail||"Geographic reference only")+(r.sourceUrl?" · "+src(r.sourceUrl,r.source||"Source"):"");if(onSelect){const linked=onSelect(r);if(linked){const note=document.createElement("span");note.textContent=" · "+linked+" ";const a=document.createElement("a");a.href="#housing-series";a.textContent="View selected chart";box.querySelector("[data-info]").append(note,a);}}}
 if(borders){const g=box.querySelector("[data-boundaries]");g.innerHTML=arr(borders.features).flatMap(f=>f.geometry?.type==="LineString"?[f.geometry.coordinates]:f.geometry?.type==="MultiLineString"?f.geometry.coordinates:[]).map(p=>projectedPath(p)).filter(Boolean).map(d=>'<path d="'+d+'"/>').join("");box.querySelector("[data-borders]").onchange=e=>g.style.display=e.target.checked?"":"none";}
 if(layer)choices(layer,layerList.map(([n],i)=>[i,n]));
 function switchLayer(){good=arr(layerList[layer?+layer.value:0]?.[1]).filter(r=>coordinate([r.lon,r.lat]));visible=[];choices(select,[["","All"],...[...new Set(good.map(r=>r.group))].sort().map(x=>[x,x])]);reset();draw();}
 function paint(){
  clusters=[];
  const selected=visible,grouped=new Set();
  // Group only geographic ports, never country measurements or freight rates.
  if(clusterPorts&&(!layer||layer.value==="0")&&view[2]>2400&&!find.value.trim()){
   const radius=view[2]*.038;
   for(let i=0;i<selected.length;i++){const [x,y]=project(selected[i].lon,selected[i].lat);let g=clusters.find(g=>Math.hypot(x-g.x,y-g.y)<=radius);if(!g){g={x,y,indices:[]};clusters.push(g);}const n=g.indices.length;g.x=(g.x*n+x)/(n+1);g.y=(g.y*n+y)/(n+1);g.indices.push(i);}
   for(const g of clusters)if(g.indices.length>1)g.indices.forEach(i=>grouped.add(i));
  }
  dots.innerHTML=selected.map((r,i)=>{if(grouped.has(i))return "";
   const [x,y]=project(r.lon,r.lat),label=esc(r.label),id=' data-i="'+i+'"',tip='<title>'+label+'</title>';
   if(r.rings?.length){const d=r.rings.map(p=>projectedPath(p,true)).filter(Boolean).join(" ");if(d)return '<path class="re-district" fill-rule="evenodd" d="'+d+'"'+id+'>'+tip+'</path>';}
   let lane="";if(coordinate(r.to)){const [tx,ty]=project(...r.to);lane='<path class="re-lane" d="M'+x.toFixed(1)+','+y.toFixed(1)+' L'+tx.toFixed(1)+','+ty.toFixed(1)+'"'+id+'>'+tip+'</path><circle class="re-lane-end" cx="'+tx.toFixed(1)+'" cy="'+ty.toFixed(1)+'" r="44"'+id+'>'+tip+'</circle>';}
   return lane+'<circle cx="'+x.toFixed(1)+'" cy="'+y.toFixed(1)+'" r="'+(good.length>200?24:60)+'"'+id+'>'+tip+'</circle>';
  }).join("")+clusters.map((g,i)=>{if(g.indices.length<2)return "";const r=view[2]*.017;return '<g class="re-cluster" data-cluster="'+i+'" role="button" tabindex="0" aria-label="'+g.indices.length+' port references; zoom to inspect"><circle cx="'+g.x+'" cy="'+g.y+'" r="'+r+'"/><text x="'+g.x+'" y="'+(g.y+r*.32)+'" text-anchor="middle" font-size="'+r+'">'+g.indices.length+'</text></g>';}).join("");
 }
 function chooseCluster(i){const g=clusters[i];if(!g)return;const names=g.indices.map(i=>visible[i].label);setView(g.x,g.y,Math.min(2200,view[2]*.55));box.querySelector("[data-info]").textContent=names.length+" grouped port references · "+names.join(", ")+". Select an individual port for details.";}
 dots.onclick=e=>{const cluster=e.target.closest("[data-cluster]");if(cluster){chooseCluster(+cluster.dataset.cluster);return;}const i=e.target.closest("[data-i]")?.dataset.i;if(i!==undefined&&visible[+i])focus(visible[+i]);};
 dots.onkeydown=e=>{if((e.key==="Enter"||e.key===" ")&&e.target.matches("[data-cluster]")){e.preventDefault();chooseCluster(+e.target.dataset.cluster);}};
 function draw(fit=false){
  const q=find.value.toLowerCase(),selected=good.filter(r=>(!select.value||r.group===select.value)&&(!q||(r.label+" "+r.group+" "+r.detail).toLowerCase().includes(q)));
  visible=selected;
  if(fit&&selected.length&&select.value){const pts=selected.map(r=>project(r.lon,r.lat)),xs=pts.map(p=>p[0]),ys=pts.map(p=>p[1]),a=Math.min(...xs),b=Math.max(...xs),c=Math.min(...ys),d=Math.max(...ys);setView((a+b)/2,(c+d)/2,Math.max(1800,(b-a)*1.3,(d-c)*geo.w/geo.h*1.3));}else paint();
  const rowsHost=box.querySelector("[data-locations]");table(rowsHost,["Location","Category","Reference / observation"],selected.map((r,i)=>['<button type="button" data-location="'+i+'">'+esc(r.label)+'</button>',esc(r.group),esc(r.detail||"Geographic reference")+(r.sourceUrl?" · "+src(r.sourceUrl):"")]));
  rowsHost.onclick=e=>{const i=e.target.closest("[data-location]")?.dataset.location;if(i!==undefined)focus(selected[+i]);};
  box.querySelector("[data-info]").textContent=nf(selected.length)+" mapped records"+(selected.some(r=>r.rings)? " · "+selected.filter(r=>r.rings).length+" district polygons":"")+". "+(!good.length&&layerList[layer?+layer.value:0]?.[0].includes("AIS")?"No permitted AIS feed is connected; no vessel positions shown.":"Select a record for detail.");
 }
 if(layer)layer.onchange=switchLayer;select.onchange=()=>{if(!select.value)reset();draw(true);};find.oninput=()=>draw(false);box.querySelector("[data-reset]").onclick=reset;for(const btn of box.querySelectorAll("[data-zoom]"))btn.onclick=()=>setView(view[0]+view[2]/2,view[1]+view[3]/2,view[2]*(btn.dataset.zoom==="in"?0.65:1.55));switchLayer();return box;
}
// Ported from shipping-atlas-v118.js: original source/measure/date and route-anchor checks.
const byCountry={China:'CHN','South Korea':'KOR',Singapore:'SGP','United States':'USA',Malaysia:'MYS',Germany:'DEU',Norway:'NOR',Sweden:'SWE',Denmark:'DNK',India:'IND',Japan:'JPN','United Kingdom':'GBR','United Arab Emirates':'ARE','Viet Nam':'VNM'};
function makeRows(data,mode){
 const rows=[];
 if(mode==='ports')return data.geo.ports.map(p=>({id:p.id,lon:p.lon,lat:p.lat,title:p.name,metric:'Port reference location',value:null,period:'No market observation',unit:'approximate port-area point',kind:'geography',region:p.region,sourceUrl:data.geo.referenceUrl,source:'World Port Index geographical reference',note:'Location only, not an AIS ship, port-throughput report or verified navigational berth.'}));
 if(mode==='ais')return rows;
 const c=data.centers;
 if(mode==='containers'){
  const d=data.containers;
  if(!d||!Array.isArray(d.series)||!d.source?.sourceUrl)return rows;
  for(const x of d.series){
   if(x.unit!=='TEU'||x.frequency!=='annual'||!Number.isFinite(x.value)||x.value<0||!/^\d{4}$/.test(x.period))continue;
   const p=c.get(x.countryCode);if(!p)continue;
   rows.push({id:'container:'+x.countryCode,lon:p.lon,lat:p.lat,title:x.label.replace(/ container port throughput$/,''),metric:'Country container-port throughput',value:x.value,period:x.period,unit:'TEU / year',kind:'activity',region:regionFor(p.iso3),sourceUrl:x.sourceUrl||d.source.sourceUrl,source:x.provider||'World Bank / UNCTAD',note:'Annual country aggregate, not a number for the harbour at the marker. Includes empty/transshipment containers; no comparison with daily charter quotes.'});
  }
 }
 if(mode==='roro'){
  const d=data.roro;if(!d||d.provider!=='Eurostat'||d.datasetCode!=='mar_go_qmc'||!Array.isArray(d.series))return rows;
  const map={NO:'NOR',SE:'SWE',DK:'DNK',NL:'NLD',DE:'DEU',BE:'BEL',FI:'FIN',FR:'FRA',ES:'ESP',EU27_2020:'EU27_2020'};
  for(const x of d.series){
   if(x.unit!=='thousand tonnes'||x.frequency!=='quarterly'||!Number.isFinite(x.value)||x.value<0||!/^\d{4}-Q[1-4]$/.test(x.period))continue;
   const p=c.get(map[x.countryCode]);if(!p)continue;
   rows.push({id:'roro:'+x.countryCode,lon:p.lon,lat:p.lat,title:x.label,metric:'Ro-Ro cargo at main ports',value:x.value,period:x.period,unit:'thousand tonnes / quarter',kind:'activity',region:regionFor(p.iso3),sourceUrl:d.sourceUrl,source:'Eurostat mar_go_qmc',note:'Country/region aggregate, not an individual port value. EU-27 includes member-country values: never sum the aggregate with countries.'});
  }
 }
 if(mode==='connectivity'){
  const d=data.connectivity;if(!d||!Array.isArray(d.series))return rows;
  for(const x of d.series){
   const p=c.get(byCountry[x.country]);if(!p||!Number.isFinite(x.value)||x.value<0||!/^\d{4}-\d{2}$/.test(x.period)||!String(x.unit).includes('index'))continue;
   rows.push({id:'liner:'+x.country,lon:p.lon,lat:p.lat,title:x.country,metric:'Monthly liner shipping connectivity index',value:x.value,period:x.period,unit:'LSCI index',kind:'index',region:regionFor(p.iso3),sourceUrl:d.source.sourceUrl,source:'UNCTAD Data Hub',note:'Network integration index with Q1 2023 average baseline. Not boxes handled, vessel count, physical shipping demand or a price.'});
  }
 }
 if(mode==='lanes'){
  const d=data.lanes;if(!d||d.unit!=='USD/metric_ton'||!Array.isArray(d.rates)||!d.sourceUrl||d.isExecutableQuote!==false)return rows;
  const anchors=[{from:[-90.1,29.1],to:[139.7,35.5],name:'U.S. Gulf → Japan'},
   {from:[-123.2,46.1],to:[139.7,35.5],name:'Pacific Northwest → Japan'}];
  for(const x of d.rates){
   const a=anchors.find(v=>v.name===x.route);
   if(!a||!Number.isFinite(x.value)||x.value<=0||x.unit!=='USD/metric_ton')continue;
   rows.push({id:x.id,title:x.route,metric:'USDA published bulk-grain ocean freight',value:x.value,period:x.observationDate,unit:'USD / metric tonne',kind:'freight',region:'global',lon:a.from[0],lat:a.from[1],to:a.to,from:a.from,sourceUrl:d.sourceUrl,source:d.source+' — '+d.report, note:'Schematic origin–destination trade lane. This is a documented freight-price indication, not a physical sailed route, vessel observation, executable contract or container price.'});
  }
 }
 return rows;
}
function regionFor(code){
 if(['NOR','SWE','DNK','FIN'].includes(code))return 'nordic';
 if(['NLD','DEU','GBR','BEL','FRA','ESP','EU27_2020'].includes(code))return 'europe';
 if(['CHN','SGP','JPN','KOR','IND','ARE','VNM','MYS'].includes(code))return 'asia';
 if(['USA'].includes(code))return 'americas';
 return 'global';
}

function shippingMap(d){
 const centers=new Map(arr(d.atlas?.countryCenters).map(p=>[p.iso3,p]));
 const data={geo:d.atlas||{ports:[]},centers,containers:d.ports,roro:d.roro,connectivity:d.network,lanes:d.rates};
 const layers=[["Ports & hubs","ports"],["Container throughput (country)","containers"],["Ro-Ro cargo (country)","roro"],["Liner connectivity (country)","connectivity"],["USDA grain lanes (schematic)","lanes"],["AIS — no connected feed","ais"]].map(([label,mode])=>[label,makeRows(data,mode).map(r=>({lon:r.lon,lat:r.lat,to:r.to,label:r.title,group:r.region,detail:[r.metric,r.value===null?null:fmt(r.value)+" "+r.unit,r.period,r.note].filter(Boolean).join(" · "),sourceUrl:r.sourceUrl,source:r.source}))]);
 return mapCard("Global maritime atlas","Choose port references, source-dated country aggregates or schematic grain lanes. No live AIS vessel positions. A country marker does not describe the harbour at that marker.",[],d.atlas?.referenceUrl,{layers,borders:d.borders,clusterPorts:true});
}
function maritimePulse(d){
 const result=buildMaritimePulse({freight:d.cost,connectivity:d.network,roro:d.roro,ports:d.ports,company:d.operating,rates:d.rates});
 const items=arr(result.signals);
 const box=card("What changed in maritime markets?","Exact comparable-period calculations from the established maritime pulse engine. Not causal signals, forecasts or trade advice.",'<div class="re-grid">'+items.map(s=>'<article class="re-kpi"><h3>'+esc(s.title)+'</h3><p class="nk-label">'+esc(s.period)+'</p><p>'+esc(s.headline)+'</p><p class="re-note">'+esc(s.caveat)+'</p><p class="nk-source">'+src(s.sourceUrl,s.source)+'</p></article>').join("")+'</div>'+(items.length?"":'<p class="re-note">'+empty+'</p>'));
 return box;
}
function companyEvidence(d,driverIds,relationshipIds){
 const universeIds=new Set(universe(d).map(x=>x.id)),profiles=d.drivers?.profiles||{},sources=d.drivers?.sources||{},entities=new Map(arr(d.relations?.entities).map(x=>[x.id,x]));
 const link=(name,id)=>id&&universeIds.has(id)?'<a href="'+esc(companyUrl(id))+'">'+esc(name)+'</a>':esc(name);
 const drivers=driverIds.flatMap(id=>{const p=profiles[id];return p?Object.entries(p.drivers||{}).filter(([,v])=>sources[v.source]?.url).map(([k,v])=>[link(p.name,id),text(v.sub||k),text(v.description),v.metric?fmt(v.metric.value)+" "+text(v.metric.unit)+" · "+text(v.metric.periodEnd):"No observed metric",text(v.missing||"No additional gap noted"),src(sources[v.source].url,sources[v.source].label)]):[];});
 const relations=arr(d.relations?.relationships).filter(r=>r.evidenceStatus==="issuer_disclosed"&&(relationshipIds.includes(r.from)||relationshipIds.includes(r.to))&&r.disclosedOn&&safeUrl(r.sourceUrl)&&entities.has(r.from)&&entities.has(r.to)).map(r=>{const a=entities.get(r.from),b=entities.get(r.to);return [link(a.name,a.listingId),link(b.name,b.listingId),text(r.subject),text(r.status),text(r.disclosedOn),src(r.sourceUrl,r.sourceLocator||"Disclosure")];});
 if(drivers.length){const s=card("Source-linked company drivers","Existing reviewed company profiles, with original disclosures and explicit missing evidence. Not quantified exposure.",'<div data-table></div>');table(s.querySelector("[data-table]"),["Company","Research driver","Evidence context","Reported metric / period","Data gap","Source"],drivers);}
 const s=card("Documented company relationships","Only existing issuer-disclosed relationships; no link inferred from geography, sector or similar names.",'<div data-table></div>');table(s.querySelector("[data-table]"),["From","To","Relationship","Status","Disclosed","Original evidence"],relations);
}
const listings={listing:"data/listing-coverage-v1.json",grid:"data/grid-listing-expansion-v1.json",signals:"data/signals.json",ms:"data/marketstack-closes-v1.json",en:"data/euronext-closes-v1.json",us:"data/us-closes-v1.json",no:"data/nordic-closes-v1.json",as:"data/asia-closes-v1.json",ca:"data/canada-closes-v1.json",hr:"data/croatia-closes-v1.json",ni:"data/india-closes-v1.json",cb:"data/cboe-eod-closes-v1.json",drivers:"data/company-driver-profiles-v1.json",relations:"data/company-relationships.json"};
function companyList(d,pattern,title){const rows=universe(d).filter(r=>pattern.test(r.sector||r.c?.sector||""));const s=card(title,"Sector-classified research candidates, not proof of direct commodity exposure or facility ownership.",'<div data-table></div>');table(s.querySelector("[data-table]"),["Company","Sector","Venue","Last scan observation"],rows.map(r=>['<a href="'+companyUrl(r.id)+'">'+esc(r.name)+'</a>',text(r.sector||r.c?.sector),text(r.venue),r.c?.date?esc(r.c.date):"No dated scan"]));}

function mortgageScenario(series){
 const c=card("Mortgage scenario","User-entered repayment model. No currency conversion, fees, tax, insurance or individual mortgage quote.",'<div class="re-controls"><label>Currency <select data-currency><option>NOK</option><option>EUR</option><option>GBP</option><option>SEK</option><option>DKK</option></select></label><label>Property price <input data-price type="number" min="1" step="any" placeholder="Enter price"></label><label>Deposit (%) <input data-deposit type="number" min="0" max="100" step="any" value="15"></label><label>Annual rate (%) <input data-rate type="number" min="0" max="40" step="any" placeholder="Enter rate"></label><label>Term (years) <input data-term type="number" min="1" max="50" step="1" value="25"></label></div><div class="re-controls"><label>Use a dated source rate <select data-source-rate></select></label><button type="button" data-apply-rate>Use selected rate</button></div><p data-assumption class="nk-source">Enter your own assumptions. Deposit and term defaults are editable scenario inputs, not market observations.</p><div data-payment role="status">Enter valid financing assumptions.</div>');
 const get=n=>c.querySelector("[data-"+n+"]"),source=get("source-rate"),currency=get("currency"),rate=get("rate");
 choices(source,[["","Choose an observed rate"],...series.filter(s=>points(s.history).length).map(s=>[series.indexOf(s),s.label+" · "+points(s.history).at(-1)[0]])]);
 const draw=()=>{const fields=["price","deposit","rate","term"].map(get);if(fields.some(f=>!f.value.trim()||!f.validity.valid)){get("payment").textContent="Enter valid financing assumptions.";return;}const [p,d,r,y]=fields.map(f=>f.valueAsNumber),loan=p*(1-d/100),n=y*12,i=r/1200,pmt=i===0?loan/n:loan*i/(-Math.expm1(-n*Math.log1p(i)));if(!Number.isFinite(pmt)){get("payment").textContent="Scenario is outside the supported numeric range.";return;}const money=v=>new Intl.NumberFormat("en-GB",{style:"currency",currency:currency.value,maximumFractionDigits:2}).format(v);get("payment").innerHTML=kpis([["Monthly repayment",money(pmt),"Principal and interest"],["Loan principal",money(loan),"After deposit"],["Total interest",money(Math.max(0,pmt*n-loan)),y+" years at constant rate"]]);};
 for(const n of ["price","deposit","rate","term"])get(n).oninput=()=>{if(n==="rate")get("assumption").textContent="User-entered rate assumption. Not an individual quote.";draw();};
 currency.onchange=()=>{get("price").value="";rate.value="";get("assumption").textContent="Currency changed. Enter new assumptions; no conversion applied.";draw();};
 get("apply-rate").onclick=()=>{if(source.value==="")return;const s=series[+source.value],latest=points(s.history).at(-1);if(!latest||latest[1]<0||latest[1]>40)return;const next=s.currency;if(currency.value!==next){currency.value=next;get("price").value="";}rate.value=String(latest[1]);get("assumption").innerHTML="Scenario rate from "+src(s.url,s.label)+" · "+esc(latest[0])+" · "+esc(String(latest[1]))+"%. Not an individual offer.";draw();};
}
function mineralHistory(d){
 const rows=arr(d?.rows),numeric=s=>typeof s==="string"&&/^[-+]?(?:\d{1,3}(?:,\d{3})+|\d+)(?:\.\d+)?$/.test(s.trim())?Number(s.replaceAll(",","")):null;
 const c=card("Historical mineral trends","Compare identical source measures and units. Estimates and missing or withheld values are not invented.",'<div class="re-controls"><label>Commodity chapter <select data-chapter></select></label><label>Source measure <select data-measure></select></label><label>Geography <select data-place></select></label><label>Compare geography <select data-other></select></label></div><div data-plot></div><p data-span class="nk-source"></p><div data-history></div><p class="nk-source">'+src(d?.sourceUrl,"USGS original source")+'</p>');
 const get=n=>c.querySelector("[data-"+n+"]"),ch=get("chapter"),me=get("measure"),pl=get("place"),ot=get("other");
 const key=r=>JSON.stringify([r[1],r[2],r[4],r[5],r[6]]);
 const unique=a=>[...new Set(a)].sort();let sub=[];
 choices(ch,unique(rows.map(r=>r[0])).map(k=>[k,k]));if([...ch.options].some(o=>o.value==="COPPER"))ch.value="COPPER";
 function measure(){const a=rows.filter(r=>r[0]===ch.value);choices(me,unique(a.map(key)).map(k=>[k,JSON.parse(k).filter(Boolean).join(" · ")]));places();}
 function places(){sub=rows.filter(r=>r[0]===ch.value&&key(r)===me.value);const names=unique(sub.filter(r=>numeric(r[8])!==null).map(r=>r[3]));choices(pl,names.map(x=>[x,x]));choices(ot,[["","None"],...names.map(x=>[x,x])]);draw();}
 function draw(){const names=[pl.value,...(ot.value&&ot.value!==pl.value?[ot.value]:[])].filter(Boolean),hist=names.map(n=>{const a=sub.filter(r=>r[3]===n),counts=new Map();for(const r of a)counts.set(r[7],(counts.get(r[7])||0)+1);return new Map(a.filter(r=>counts.get(r[7])===1&&/^\d{4}$/.test(r[7])&&numeric(r[8])!==null).map(r=>[r[7],numeric(r[8])]))});const years=hist.flatMap(m=>[...m.keys()]).sort(),unit=sub[0]?.[6]||"";
 if(years.length){const first=+years[0],last=+years.at(-1),labels=Array.from({length:Math.min(150,last-first+1)},(_,i)=>String(first+i));multiChart(get("plot"),labels,names.map((n,i)=>({name:n,values:labels.map(y=>hist[i].get(y)??null)})),{unit});get("span").textContent=years[0]+" to "+years.at(-1)+" · "+unit+" · actual available periods only. Missing years remain gaps.";}else{get("plot").textContent=empty;get("span").textContent="No comparable numeric history.";}
 table(get("history"),["Geography","Year","Reported value","Unit","Source notes"],sub.filter(r=>names.includes(r[3])).sort((a,b)=>b[7].localeCompare(a[7])).map(r=>[text(r[3]),text(r[7]),text(r[8]||"Not reported"),text(r[6]),text([r[9],r[11]].filter(Boolean).join(" · "))]));}
 ch.onchange=measure;me.onchange=places;pl.onchange=draw;ot.onchange=draw;measure();
}
function voyageScenario(){
 const c=card("Voyage economics","Dry-bulk / weight-based scenario. Existing validated Stockwatch voyage model; assumptions are supplied by the visitor.",'<div data-voyage-mount></div>');
 if(window.StockwatchVoyage?.mount)window.StockwatchVoyage.mount(c.querySelector("[data-voyage-mount]"));else c.querySelector("[data-voyage-mount]").textContent="Scenario module unavailable. Use the classic Shipping page.";
}


function regionalShipping(d){
 const codes=["NO","SE","DK","NL","DE","EU27_2020"],r=d.roro,p=d.ports;
 const valid=r?.schemaVersion===1&&r.provider==="Eurostat"&&r.datasetCode==="mar_go_qmc";
 const rows=valid?arr(r.series).filter(s=>codes.includes(s.countryCode)&&s.key==="eurostat:mar_go_qmc:RO_TOT:"+s.countryCode&&s.unit==="thousand tonnes"&&s.frequency==="quarterly").map(s=>{
  const h=normalized(arr(s.history).filter(x=>Number.isFinite(x.value)&&x.value>=0),"quarterly"),last=h.points.at(-1);
  if(!last)return null;const prev=h.points.find(x=>x[0]===String(+last[0].slice(0,4)-1)+last[0].slice(4));return {code:s.countryCode,label:s.label,period:last[0],value:last[1],delta:prev&&prev[1]>0?100*(last[1]/prev[1]-1):null};
 }).filter(Boolean).sort((a,b)=>codes.indexOf(a.code)-codes.indexOf(b.code)):[];
 const nor=p?.source?.sourceUrl==="https://data.worldbank.org/indicator/IS.SHP.GOOD.TU"?arr(p.series).find(s=>s.countryCode==="NOR"&&s.unit==="TEU"&&s.frequency==="annual"&&/^\d{4}$/.test(s.period)&&Number.isFinite(s.value)&&s.value>0):null;
 const cards=["NO","SE","EU27_2020"].map(code=>rows.find(x=>x.code===code)).filter(Boolean).map(x=>[x.label,fmt(x.value/1000)+"m",x.period+" · million tonnes"]);
 if(nor)cards.push(["Norway · container throughput",fmt(nor.value),nor.period+" · TEU / year"]);
 const box=card("Nordic and European shipping pulse","Latest source-reported country and region aggregates. Reporting quarters may differ. EU-27 overlaps its member countries; never add them. Annual container throughput and quarterly Ro-Ro cargo are distinct measures.",kpis(cards)+'<div data-regional-table></div><p class="nk-source">'+src(r?.sourceUrl,"Eurostat original series")+' · '+src(p?.source?.sourceUrl,"World Bank / UNCTAD")+' · '+src("https://kystdatahuset.kystverket.no/ws/swagger/index.html","Kystverket coastal data API")+' · '+src("https://www.ssb.no/en/statbank1/table/09518/","SSB port calls")+' · '+src("https://www.ssb.no/en/statbank1/table/08923/","SSB maritime goods")+'</p>');
 table(box.querySelector("[data-regional-table]"),["Country / region","Latest quarter","Thousand tonnes","Same-quarter annual change"],rows.map(x=>[text(x.label),text(x.period),fmt(x.value),x.delta===null?"Unavailable":fmt(x.delta)+"%"]));
}
function offshoreScenario(d){
 const sources=new Map(arr(d?.sources).map(s=>[s.id,s]));
 const rows=d?.schemaVersion===1&&d.brokerSpotRatesLicensed===0?arr(d.observations).filter(r=>r.rateType==="issuer_reported_quarterly_average"&&r.sourceFactStatus==="original_issuer_disclosed"&&r.isBrokerSpotQuote===false&&r.unit==="USD/day"&&/^\d{4}-Q[1-4]$/.test(r.period)&&Number.isFinite(r.value)&&r.value>0&&safeUrl(sources.get(r.sourceId)?.url)).sort((a,b)=>b.period.localeCompare(a.period)):[];
 const fields=[["serviceDays","Service days",30,1,365],["billableDays","Billable days",25,1,365],["transitDays","Unpaid transit days",3,0,100],["dailyOpex","Assumed OPEX (USD/day)",12000,0,200000],["fuelTonnesPerDay","Assumed fuel (tonnes/day)",5,0,200],["bunkerUsdPerTonne","Assumed bunker cost (USD/tonne)",600,0,50000],["portCosts","Port and mobilization fees (USD)",20000,0,50000000],["otherCosts","Other costs (USD)",0,0,50000000],["commissionPct","Commission (%)",2,0,99],["contingencyPct","Cost contingency (%)",5,0,100]];
 const box=card("Offshore charter economics","Existing NavProfit-derived scenario model. Original issuer dayrate is a historical starting point, not a broker quotation. Assumptions are hypothetical; contribution excludes capital cost, taxes, financing, depreciation and corporate overhead.",'<form data-osv-form><div class="re-controls"><label>Issuer-reported basis <select data-osv-basis required></select></label><label>Scenario dayrate (USD/day) <input data-osv-rate type="number" min="1" max="2000000" step="any" required></label></div><p data-osv-source class="nk-source"></p><div class="re-controls">'+fields.map(([k,label,value,min,max])=>'<label>'+esc(label)+'<input name="'+k+'" type="number" step="any" value="'+value+'" min="'+min+'" max="'+max+'" required></label>').join("")+'</div><button type="submit">Calculate illustrative contribution</button><div data-osv-result role="status"></div></form><p class="re-note">'+src("https://github.com/LordOfTheIdiot5/navprofit","NavProfit research project")+'</p>');
 const form=box.querySelector("form"),basis=box.querySelector("[data-osv-basis]"),rate=box.querySelector("[data-osv-rate]"),citation=box.querySelector("[data-osv-source]"),result=box.querySelector("[data-osv-result]"),compute=window.StockwatchOSVEconomics?.compute;
 const money=new Intl.NumberFormat("en-US",{style:"currency",currency:"USD",maximumFractionDigits:0});
 choices(basis,rows.map((r,i)=>[i,sources.get(r.sourceId).issuer+" · "+r.vesselClass+" · "+r.region+" · "+r.period]));
 if(!rows.length||typeof compute!=="function"){form.querySelectorAll("input,select,button").forEach(e=>e.disabled=true);citation.textContent="Original issuer-rate basis or scenario engine unavailable.";return;}
 function sync(){const r=rows[+basis.value],s=sources.get(r.sourceId);rate.value=String(r.value);citation.innerHTML=src(s.url,s.issuer+" original disclosure")+" · "+esc(r.period)+" · "+esc(money.format(r.value))+"/day (reported average). Scenario values may be edited.";result.replaceChildren();}
 basis.onchange=sync;sync();
 form.onsubmit=e=>{e.preventDefault();if(!form.reportValidity())return;const r=rows[+basis.value],v={rate:rate.valueAsNumber};for(const [k] of fields)v[k]=form.elements.namedItem(k).valueAsNumber;const o=compute(v);if(!o){result.textContent="Check assumptions: billable days must not exceed service days; rate and service days must be positive.";return;}result.innerHTML=kpis([["Gross revenue",money.format(o.gross),"Hypothetical charter"],["Fuel cost",money.format(o.bunkerCost),"Assumed fuel"],["Operating cost",money.format(o.operatingCost),"Assumed OPEX"],["Commission, other and contingency",money.format(o.commission+o.otherCosts+o.contingencyCost),"Scenario expenses"],["Operating contribution",money.format(o.contribution),"Illustrative, not accounting profit"],["Break-even dayrate",money.format(o.breakEvenDayrate),"USD/day"]])+'<p class="nk-source">User-entered scenario · reported basis '+esc(r.period)+' · not a live quote or reported margin.</p>';};
}

async function shipping(){
 const d=await loadChecked({...listings,atlas:"data/shipping-world-atlas-v118.json",borders:"data/shipping-world-borders-v119.json",ports:"data/shipping-ports.json",network:"data/shipping-connectivity.json",roro:"data/shipping-roro-traffic.json",offshore:"data/offshore-rate-evidence-v117s.json",rates:"data/shipping-usda-ocean-rates-s1.json",routes:"data/freight-routes.json",cost:"data/shipping-open.json",operating:"data/company-operating-metrics.json",investment:"data/issuer-investments.json"});
 shippingMap(d);
 regionalShipping(d);
 maritimePulse(d);
 seriesCard("Ocean grain transport costs",d.cost?.notice||"USDA cost indices, not executable rates.",seriesFrom(d.cost));
 seriesCard("Liner network connectivity",d.network?.notice||"Monthly connectivity index, not freight rates.",seriesFrom(d.network));
 seriesCard("Container port throughput",d.ports?.notice||"Annual country throughput, not vessel traffic.",seriesFrom(d.ports));
 seriesCard("Ro-Ro cargo activity",d.roro?.notice||"Quarterly gross cargo weight.",seriesFrom(d.roro));
 const rate=card("Published freight-rate indications","Government report observations, not live or executable broker quotations.",'<div data-table></div><p class="nk-source">'+src(d.rates?.sourceUrl,d.rates?.source||"USDA report")+'</p>');
 table(rate.querySelector("[data-table]"),["Route","Rate","Unit","Observation"],arr(d.rates?.rates).map(r=>[text(r.route),fmt(r.value),text(r.unit),text(r.observationDate)]));
 const off=card("Offshore operating dayrates",d.offshore?.methodology||"Issuer-disclosed operating averages, not spot charter rates.",'<div data-table></div>');
 const sources=new Map(arr(d.offshore?.sources).map(s=>[s.id,s]));
 table(off.querySelector("[data-table]"),["Segment / class","Region","Period","Rate","Original disclosure"],arr(d.offshore?.observations).map(r=>[text(r.segment+" · "+r.vesselClass),text(r.region),text(r.period),fmt(r.value)+" "+text(r.unit),src(sources.get(r.sourceId)?.url,sources.get(r.sourceId)?.issuer||"Disclosure")]));
 const routes=card("Freight route directory","Definitions only unless publication rights and a dated rate are confirmed.",'<div data-table></div>');
 table(routes.querySelector("[data-table]"),["Code","Route","Vessel","Unit","Rate / date","Source"],arr(d.routes?.routes).map(r=>[text(r.code),text(r.name),text(r.vessel),text(r.unit),r.redistributionPermitted===true&&num(r.quote)!==null&&r.asOf?fmt(r.quote)+" · "+text(r.asOf):"Not licensed / unavailable",src(r.sourceUrl)]));
 seriesCard("Issuer operating history","Corporate operating metrics are specific to issuer and reporting period.",arr(d.operating?.companies).flatMap(c=>arr(c.series).map(s=>({label:c.issuer+" · "+s.label,unit:s.unit,history:s.observations,frequency:s.frequency,url:s.observations?.at(-1)?.sourceUrl,provider:c.issuer}))));
 const inv=card("Reported investment relationships","Dated issuer-reported ownership of investments, not an inferred exposure.",'<div data-table></div>');
 table(inv.querySelector("[data-table]"),["Owner","Investment","Relationship","Reported equity","Date","Disclosure"],arr(d.investment?.owners).flatMap(o=>arr(o.investments).flatMap(i=>arr(i.ownership).map(p=>[text(o.name),text(i.targetName),text(i.relationship),fmt(p.percent)+"%",text(p.asOf),src(p.sourceUrl)]))));
 companyList(d,/shipping|maritime|offshore|marine|tanker|freight/i,"Listed maritime companies");
 companyEvidence(d,["FRO.OL"],["hoegh","dof","subsea7"]);
 offshoreScenario(d.offshore);
 voyageScenario();
}
function materialDriverSelection(d,choicesList,title){
 const profiles=d.drivers?.profiles||{},sources=d.drivers?.sources||{},ids=new Set(universe(d).map(x=>x.id));
 const panel=card(title,"Exact reviewed driver links only. Sector membership is not proof of material exposure, ownership or a price sensitivity.",'<div class="re-controls"><label>Material / benchmark <select data-material-driver></select></label></div><div data-material-evidence></div><p data-material-note class="nk-source"></p>');
 const select=panel.querySelector("[data-material-driver]"),host=panel.querySelector("[data-material-evidence]");
 choices(select,choicesList.map(([label])=>[label,label]));
 function draw(){
  const item=choicesList.find(x=>x[0]===select.value),matches=arr(item?.[1]).flatMap(([id,driver,context])=>{const p=profiles[id],v=p?.drivers?.[driver],s=sources[v?.source];return v&&safeUrl(s?.url)?[[ids.has(id)?'<a href="'+esc(companyUrl(id))+'">'+esc(p.name)+'</a>':esc(p.name),text(v.sub),text(context),text(v.description),src(s.url,s.label)]]:[];});
  table(host,["Company","Reviewed driver","Relationship scope","Research context","Original source"],matches);
  panel.querySelector("[data-material-note]").textContent=matches.length?"Source-linked research context only; no numerical price sensitivity or investment conclusion established.":"No reviewed company-driver link for this exact material in the current evidence register. Related sector candidates below are not verified exposure.";
 }
 select.onchange=draw;draw();
}
async function commodities(){
 const d=await loadChecked({...listings,context:"data/context.json",official:"data/economic-feeds.json",open:"data/open-data.json"});
 const rows=arr(d.context?.commodities),box=card("Market references","Saved observations from existing Stockwatch context. Proxy and retained values are explicitly marked.",'<div class="re-controls"><label>Market group <select data-group></select></label></div><div data-tiles></div><div data-table></div>');
 const select=box.querySelector("select");choices(select,[["","All markets"],...[...new Set(rows.map(r=>r.group))].map(x=>[x,x])]);function draw(){const list=rows.filter(r=>!select.value||r.group===select.value);box.querySelector("[data-tiles]").innerHTML=kpis(list.map(r=>[r.name,fmt(r.last),(r.unit||"")+" · "+(r.date||"Date unavailable")+" · "+(r.proxy?"Proxy":r.observationStatus==="retained"?"Last known":"Market reference")]));table(box.querySelector("[data-table]"),["Market","Last saved","Reported 1D","Reported 1M","52-week range","Observation type"],list.map(r=>[text(r.name)+" · "+text(r.ticker),fmt(r.last)+" "+text(r.unit)+" · "+text(r.date),esc(pct(r.changePct)),esc(pct(r.monthPct)),fmt(r.yearLow)+"–"+fmt(r.yearHigh),r.proxy?"Proxy":r.observationStatus==="retained"?"Retained prior observation":"Market reference"]));}select.onchange=draw;draw();
 seriesCard("Official commodity-related history","Only genuinely dated official series; price observations and producer-price indices are distinct measures.",seriesFrom(d.official).filter(s=>/crude|steel|fertili[sz]er|freight/i.test(s.label)));
 materialDriverSelection(d,rows.map(r=>[r.name,r.name==="Aluminium"?[["NHY.OL","prices","Aluminium and electricity price research"]]:r.name==="Brent crude"?[["FRO.OL","prices","Oil-market context only; Brent is not tanker freight or bunker cost"]]:[]]),"Company research by commodity");
 companyList(d,/oil|gas|energy|metal|mining|steel|fertili[sz]er|commodity|forest|paper|agricultur/i,"Related industry research");
 companyEvidence(d,["NHY.OL","FRO.OL","XOSL:MOWI"],[]);
}
async function materials(){
 const d=await loadChecked({...listings,geo:"data/mineral-geography-n82.json",summary:"data/mineral-facility-summary-n78.json",global:"data/global-facilities-h95-pilot.json",stats:"data/materials-n77.json"});
 const p=arr(d.geo?.rows).filter(r=>r.kind==="POINT"||r.kind==="POLYGON").map(r=>({lon:r.kind==="POINT"?r.coordinates?.[0]?.[0]:r.properties?.LONGITUDE,lat:r.kind==="POINT"?r.coordinates?.[0]?.[1]:r.properties?.LATITUDE,label:r.properties?.DEPOSIT_NA||r.id,group:r.properties?.CRITICAL_M||"Unclassified",detail:[r.kind==="POLYGON"?"District polygon":"Deposit point",r.properties?.LOCATION,r.properties?.DEPOSIT_TY,d.geo?.referencePeriod||"Historical period unavailable"].filter(Boolean).join(" · "),rings:r.kind==="POLYGON"?arr(r.parts).map((a,i)=>r.coordinates.slice(a,r.parts[i+1]??r.coordinates.length)):null,sourceUrl:d.geo?.sourceUrl}));
 mapCard("Global mineral deposit geography","Historical USGS deposit points and district polygons, not current operating mine locations. Geometry is reproduced from the published source.",p,d.geo?.sourceUrl,{layers:[["All geography",p],["Deposit points",p.filter(r=>!r.rings)],["District polygons",p.filter(r=>r.rings)]]});
 const sum=d.summary;card("United States facility inventory","USGS distinct facilities and overlapping category counts; not a current operational certification.",kpis([["Source records",sum?.sourceRows??"Unavailable","USGS"],["Distinct facility IDs",sum?.uniqueFacilityIds??"Unavailable","USGS"],["Commodity labels",sum?.commodityLabels??"Unavailable","Overlapping groups"]])+'<p class="nk-source">'+src(sum?.source,"USGS original inventory")+'</p>');
 for(const [key,groups] of Object.entries(sum?.groups||{})){const s=card("US facility summary · "+key,"Category counts overlap; do not sum them as unique facilities.",'<div data-table></div>');table(s.querySelector("[data-table]"),["Category","Reported count"],Object.entries(groups).map(([k,v])=>[text(k),fmt(v)]));}
 const f=d.global;
 const facilityValid=f?.schemaVersion===1&&f.encoding==="string-dictionary-v1"&&f.license==="CC0-1.0"&&Array.isArray(f.fields)&&f.fields.length===44&&Array.isArray(f.strings)&&f.strings.every(s=>typeof s==="string")&&Array.isArray(f.records)&&f.records.every(r=>Array.isArray(r)&&r.length===44&&r.every(i=>Number.isInteger(i)&&i>=0&&i<f.strings.length));
 const fieldValue=s=>!s||s.trim()==="-999"||s.trim().toUpperCase()==="NA"?"":s;
 const records=facilityValid?f.records.map(r=>r.map(i=>fieldValue(f.strings[i]))):[];
 const facilityCount=new Set(records.map(r=>r[1]).filter(Boolean)).size;
 const box=card("Global facility evidence","USGS 2024 International Minerals Yearbook. Historical reported facilities and products, not a current mine register.",kpis([["Distinct facility IDs",facilityValid?nf(facilityCount):"Unavailable","Source-reported IDs"],["Source records",facilityValid?nf(records.length):"Unavailable","Records can repeat facilities"]])+'<p data-facility-count class="nk-source"></p><div class="re-controls"><label>Search facility, operator or material <input data-q type="search"></label><label>Country <select data-c></select></label><label>Commodity <select data-m></select></label></div><div data-table></div><div data-detail></div><p class="nk-source">'+src(f?.sourceUrl,"USGS yearbook")+'</p>');
 const c=box.querySelector("[data-c]"),m=box.querySelector("[data-m]"),q=box.querySelector("[data-q]");for(const [el,i] of [[c,4],[m,5]])choices(el,[["","All"],...[...new Set(records.map(r=>r[i]).filter(Boolean))].sort().map(v=>[v,v])]);
 function draw(){const filtered=records.filter(r=>(!c.value||r[4]===c.value)&&(!m.value||r[5]===m.value)&&(!q.value||r.join(" ").toLowerCase().includes(q.value.toLowerCase())));const host=box.querySelector("[data-table]");box.querySelector("[data-facility-count]").textContent=nf(filtered.length)+" source records match";table(host,["Facility","Country","Commodity","Reported operator","Capacity / unit","Status"],filtered.map((r,i)=>['<button data-record="'+i+'">'+text(r[2]||r[1])+'</button>',text(r[4]),text(r[5]),text(r[23]),text(r[13])+" "+text(r[14]),text(r[18])]));host.onclick=e=>{const i=e.target.closest("[data-record]")?.dataset.record;if(i===undefined)return;const r=filtered[+i];box.querySelector("[data-detail]").innerHTML="<h3>"+text(r[2])+"</h3><dl class='re-detail'>"+arr(f.fields).map((field,k)=>"<dt>"+esc(field)+"</dt><dd>"+text(r[k]||"Not reported")+"</dd>").join("")+"</dl><p class='re-note'>Source-reported operator and operator equity owners; no direct mine ownership or current stability inferred.</p><p class='nk-source'>"+[r[26],r[27]].filter(Boolean).map(v=>src(v,safeUrl(v)?"Original disclosure":v)).join(" · ")+"</p>";};box.querySelector("[data-detail]").textContent="Select a record for original facility fields.";};c.onchange=draw;m.onchange=draw;q.oninput=draw;draw();
 const stats=card("Mineral production and reserves","USGS selected source observations; values retain original units, estimate notes and periods.",'<div class="re-controls"><label>Search material or geography <input data-q type="search"></label></div><div data-table></div><p class="nk-source">'+src(d.stats?.sourceUrl,"USGS commodity summaries")+'</p>');
 function filter(){const q=stats.querySelector("[data-q]").value.toLowerCase();const rows=arr(d.stats?.rows).filter(r=>!q||r.join(" ").toLowerCase().includes(q));table(stats.querySelector("[data-table]"),arr(d.stats?.fields),rows.map(r=>r.map(text)));}stats.querySelector("[data-q]").oninput=filter;filter();
 mineralHistory(d.stats);
 materialDriverSelection(d,[["Bauxite and alumina",[["NHY.OL","prices","Alumina input and aluminium research context"]]],["Aluminium",[["NHY.OL","prices","Aluminium market and electricity research"]]],...["Cobalt","Copper","Iron ore","Lithium","Nickel","Rare earths"].map(x=>[x,[]])],"Company research by material");
 companyList(d,/mining|metal|steel|material|alumin|copper|chemical/i,"Materials industry research");
 companyEvidence(d,["NHY.OL"],[]);
}
const countries={FI:"Finland",FII:"Finland",FIA:"Finland",NO:"Norway",NOI:"Norway",NOFQ:"Norway",NOFA:"Norway",SE:"Sweden",DK:"Denmark",NL:"Netherlands",UK:"United Kingdom",EU:"Eurostat"};
const priceMetrics={"annual-change":"Annual change (%)","sales-agents":"Agent-reported transactions","sales-tax":"Asset-transfer-tax transactions","sales-tax-pre2020":"Historical asset-transfer-tax transactions","price":"EUR/m²","price-nok":"NOK/m²","price-dkk":"DKK/m², transactions","asking-initial-dkk":"DKK/m², initial asking","asking-delisting-dkk":"DKK/m², delisting asking","price-gbp":"GBP/dwelling","price-sek-thousands":"thousand SEK/dwelling","price-eur-dwelling":"EUR/dwelling","price-nok-freeholder":"NOK/m², historical freeholder basis","index-fi-long":"Index (2015=100)","index-fi-real":"Real index (2015=100)","index-no":"Index (2015=100)","index-no-sa":"Seasonally adjusted index (2015=100)","index-uk":"UK HPI","index":"Source-defined index","sales":"Transactions"};
function priceSeries(docs){
 const merged=new Map();
 for(const doc of docs.filter(Boolean)){
  const local=new Map();
  function add(key,p,v,flag,doc){if(!Array.isArray(key)||key.length<6||num(v)===null)return;const [source,code,city,type,segment,metric]=key;const id=JSON.stringify(key.slice(0,6));let s=local.get(id);if(!s){const z=doc.sources?.[source];s={source,code,city,type,segment,metric,label:city+" · "+segment+" · "+metric,unit:priceMetrics[metric]||metric,provider:z?.name,url:z?.url,notes:z?.notes,license:z?.license,attribution:z?.attribution,history:[]};local.set(id,s);}s.history.push([p,v,flag]);}
  for(const r of arr(doc.rows))add([r[0],r[1],r[2],r[3],r[4],r[6]],r[5],r[7],[r[8],r[9]].filter(Boolean).join(" · "),doc);
  for(const [k,obs] of arr(doc.groups))for(const p of arr(obs))add(k,p[0],p[1],[k[6]||p[2]||doc.rowSuffix?.[0],k[7]||doc.rowSuffix?.[1]].filter(Boolean).join(" · "),doc);
  // One snapshot per exact series, longest validated observation span wins;
  // never splice conflicting releases or synthesize missing periods.
  for(const [id,s] of local){const n=points(s.history).length;if(n>(merged.get(id)?.count||0))merged.set(id,{s,count:n});}
 }
 return [...merged.values()].map(x=>x.s);
}
// The seven housing files are renewed once a month; after 45 days without a renewal the card says so.
function renewedNote(x){
 const at=Date.parse(x.retrievedAt);if(!Number.isFinite(at))return "Renewal date unknown.";
 const on=new Date(at).toLocaleDateString("en-GB",{day:"numeric",month:"long",year:"numeric",timeZone:"UTC"});
 return (Date.now()-at)/86400000>=46?"Out of date: last renewed "+on+".":"Last renewed "+on+".";
}
async function housing(){
 const names=["housing-n77","housing-norway-n77","housing-denmark-n80","housing-sweden-n79","housing-netherlands-n85","housing-finland-h110","housing-history-h109","housing-uk-h93-compact","housing-uk-n78","housing-mortgage-h113","housing-mortgage-h114","housing-rents-h119","housing-permits-h119","housing-income-h122","housing-overburden-h122","housing-completions-no-h125","housing-completions-se-h125","housing-completions-fi-h125","housing-geography-n77"];
 const d=await loadChecked({...listings,...Object.fromEntries(names.map(n=>[n,"data/"+n+".json"]))});
 const prices=priceSeries(names.slice(0,9).map(n=>d[n])).filter(s=>points(s.history).length);
 const c=card("Choose a housing market","Source definitions remain separate: completed transactions, asking prices, indexes and transaction counts are different measures.",'<div class="re-controls"><label>Country / source <select data-country></select></label><label>Measurement <select data-metric></select></label><label>Property type <select data-type></select></label><label>City / region <select data-city></select></label><label>Compare another city <select data-compare></select></label><label>Range <select data-range><option value="1">1Y</option><option value="3">3Y</option><option value="5">5Y</option><option value="10">10Y</option><option value="0" selected>All</option></select></label></div><div data-latest></div><div data-chart></div><p data-source class="nk-source"></p><div data-table></div><details data-ranked><summary>Compare locations in the same reporting period</summary><p class="re-note">Only matching source, measure, property type, geography level and reporting period. No mixed currencies or imputed observations.</p><div class="re-controls"><label>Reporting period <select data-rank-period></select></label></div><p data-rank-status class="nk-source"></p><div data-rank-table></div></details>');
 c.id="housing-series";
 const get=n=>c.querySelector("[data-"+n+"]"),co=get("country"),me=get("metric"),ty=get("type"),city=get("city"),cmp=get("compare"),range=get("range");
 const u=xs=>[...new Set(xs)].sort();choices(co,u(prices.map(s=>s.source)).map(s=>[s,(countries[s]||s)+" · "+s]));
 let selected=[];
 function filter(preferred=null){const country=prices.filter(s=>s.source===co.value);choices(me,u(country.map(s=>s.metric)).map(s=>[s,priceMetrics[s]||s]));if(preferred&&country.some(s=>s.metric===preferred.metric))me.value=preferred.metric;type(preferred);}
 function type(preferred=null){const list=prices.filter(s=>s.source===co.value&&s.metric===me.value);choices(ty,u(list.map(s=>s.segment)).map(s=>[s,s]));if(preferred&&list.some(s=>s.segment===preferred.segment))ty.value=preferred.segment;places(preferred);}
 function places(preferred=null){selected=prices.filter(s=>s.source===co.value&&s.metric===me.value&&s.segment===ty.value);choices(city,selected.map((s,i)=>[i,s.city+" · "+s.code+" · "+s.type]));choices(cmp,[["","None"],...selected.map((s,i)=>[i,s.city+" · "+s.code])]);const idx=selected.indexOf(preferred);if(idx>=0)city.value=String(idx);draw();}
 let rankContext="";
 function ranking(a){
  const n=normalized(a.history),peers=selected.filter(s=>s.type===a.type&&s.unit===a.unit).map(s=>({s,n:normalized(s.history)})).filter(x=>x.n.kind===n.kind&&x.n.points.length);
  const periods=[...new Set(peers.flatMap(x=>x.n.points.map(p=>p[0])))].sort().reverse();
  const key=[a.source,a.metric,a.segment,a.type,n.kind].join("|"),pick=get("rank-period"),previous=pick.value;
  choices(pick,periods.map(p=>[p,p]));if(rankContext===key&&periods.includes(previous))pick.value=previous;rankContext=key;
  function show(){
   const p=period(pick.value),rows=p?peers.flatMap(({s,n})=>{const v=n.values.get(p.n);return typeof v==="number"?[{s,v,flags:[...new Set(s.history.filter(r=>period(r[0])?.key===p.key).map(r=>r[2]).filter(Boolean))].join(" · ")}]:[];}).sort((a,b)=>b.v-a.v||a.s.city.localeCompare(b.s.city)):[];
   get("rank-status").textContent=rows.length+" / "+peers.length+" locations · "+(pick.value||"No observations")+" · "+a.unit+" · "+a.type+" · "+a.segment+". Sorted by reported measure, not investment attractiveness.";
   const host=get("rank-table");table(host,["Location","Reported value","Source flag"],rows.map(({s,v,flags})=>['<button type="button" data-rank-city="'+selected.indexOf(s)+'">'+esc(s.city)+'</button>',fmt(v)+" "+esc(s.unit),text(flags||"Not flagged")]));
   host.onclick=e=>{const i=e.target.closest("[data-rank-city]")?.dataset.rankCity;if(i===undefined)return;city.value=i;draw();};
  }
  pick.onchange=show;show();
 }
 function draw(){const a=selected[+city.value],b=cmp.value===""?null:selected[+cmp.value];if(!a){get("chart").textContent=empty;return;}const list=[a,...(b&&b!==a?[b]:[])],h=list.map(s=>points(s.history)),maps=h.map(x=>new Map(x)),last=h[0].at(-1);if(!last){get("chart").textContent=empty;return;}const chartData=aligned(list,Number(range.value),{indexed:list.length>1}),base=chartData.base||null;get("latest").innerHTML=kpis(list.map((s,i)=>[s.city,fmt(h[i].at(-1)?.[1]),(h[i].at(-1)?.[0]||"No date")+" · "+s.unit]));
 if(chartData.error)get("chart").textContent=chartData.error;else multiChart(get("chart"),chartData.labels,list.map((s,i)=>({name:s.city,values:chartData.values[i]})),{unit:base?"index":a.unit,base:base?100:null});
 get("source").innerHTML=src(a.url,a.provider||"Source")+(a.license?" · "+esc(a.license):"")+(a.attribution?" · "+esc(a.attribution):"")+(a.notes?" · "+esc(a.notes):"")+(base?" · Rebased to 100 at "+esc(base):"")+" · Source flags retained; missing periods remain gaps. Each series uses one published snapshot.";
 table(get("table"),["Period","Value","Measurement","Source flag"],a.history.slice().sort((x,y)=>String(y[0]).localeCompare(String(x[0]))).map(r=>[text(r[0]),fmt(r[1]),text(a.unit),text(r[2])]));ranking(a);}
 co.onchange=()=>filter();me.onchange=()=>type();ty.onchange=()=>places();city.onchange=draw;cmp.onchange=draw;range.onchange=draw;filter();
 const e=d["housing-mortgage-h113"],n=d["housing-mortgage-h114"];
 const mortgageSeries=[...arr(e?.groups).map(([k,h])=>({label:k+" · ECB new housing loans",unit:e.unit,history:h,frequency:"monthly",url:e.sourceUrl,provider:e.source,currency:"EUR"})),...arr(n?.groups).map(([k,h])=>({label:"Norway · "+k.join(" · "),unit:"percent per annum",history:h,frequency:"monthly",url:n.sourceUrl,provider:n.source,currency:"NOK"}))];
 seriesCard("Mortgage financing","ECB euro-area new housing loans and Norwegian loan types. Different loan definitions and currencies; not personal borrowing quotes.",mortgageSeries);
 mortgageScenario(mortgageSeries);
 const geography=d["housing-geography-n77"];
 const geoRows=arr(geography?.rows),priceCandidates=r=>prices.filter(s=>s.city===r.geography&&(countries[s.source]===r.country||s.source==="EU"&&geoRows.filter(g=>g.geography===r.geography).length===1));
 const located=geoRows.map(r=>({r,candidates:priceCandidates(r)})).filter(x=>x.candidates.length);
 const housingMap=mapCard("European housing geography","Select a map location or the matching list row to open its historical series. Representative populated-place points, not property locations or boundaries. "+located.length+" of "+geoRows.length+" reference records have matching published series.",located.map(({r,candidates})=>({lon:r.lon,lat:r.lat,label:r.geography,group:r.country,detail:(r.scope||"Geographic reference")+" · "+candidates.length+" available source-defined series",candidates})),geography?.sourceUrl,{onSelect:r=>{
  const current=selected[+city.value],candidates=r.candidates||[],match=candidates.find(s=>current&&s.source===current.source&&s.metric===current.metric&&s.segment===current.segment);
  const preferred=match||candidates.slice().sort((a,b)=>{const rank=s=>s.metric==="price"||s.metric==="price-nok"||s.metric==="price-dkk"||s.metric==="price-gbp"||s.metric==="price-eur-dwelling"||s.metric==="price-sek-thousands"?0:s.metric.includes("index")?1:2;return rank(a)-rank(b)||points(b.history).length-points(a.history).length;})[0];
  if(!preferred)return "";co.value=preferred.source;filter(preferred);return "Selected "+preferred.city+" · "+preferred.segment+" · "+preferred.unit;
 }});
 root.insertBefore(housingMap,c);
 for(const [key,title,unit] of [["housing-rents-h119","Rental market","Source rent index"],["housing-permits-h119","Residential building permits","Source permits index"],["housing-income-h122","Household income","EUR/equivalised person"],["housing-overburden-h122","Housing cost overburden","percent"],["housing-completions-no-h125","Completed dwellings · Norway","dwellings"],["housing-completions-se-h125","Completed dwellings · Sweden","dwellings"],["housing-completions-fi-h125","Completed dwellings · Finland","dwellings"]]){const x=d[key];seriesCard(title,x?.scope?renewedNote(x)+" "+x.scope:"Source snapshot unavailable.",arr(x?.series).map(s=>({label:(s.geoName||s.geo)+(s.buildingName?" · "+s.buildingName:""),history:s.observations,frequency:x.frequency,unit:x.unit||unit,url:x.sourceDataBrowser||x.sourceUrl,provider:x.source})));}
 companyList(d,/real estate|property|construction|building|homebuild/i,"Listed housing and construction research");
 companyEvidence(d,[],["skanska-land","fastpartner"]);
}
function sectionNavigation(){
 const sections=[...root.querySelectorAll(":scope > section.nk-card")];
 if(!sections.length)return;
 const nav=document.createElement("nav");nav.className="re-section-nav nk-card";nav.setAttribute("aria-label","Research sections");
 const label=document.createElement("label");label.textContent="Jump to research section";
 const select=document.createElement("select");select.setAttribute("aria-label","Jump to research section");select.append(new Option("Choose a section",""));
 sections.forEach((s,i)=>{if(!s.id)s.id="re-section-"+(i+1);select.append(new Option(s.querySelector("h2")?.textContent||"Section "+(i+1),s.id));});
 const go=document.createElement("button");go.type="button";go.textContent="Go";go.disabled=true;
 select.onchange=()=>{go.disabled=!select.value;};go.onclick=()=>{const section=document.getElementById(select.value);if(!section)return;const h=section.querySelector("h2");if(h){h.tabIndex=-1;h.focus({preventScroll:true});}section.scrollIntoView({block:"start"});};
 label.append(select);nav.append(label,go);
 const hint=document.createElement("span");hint.className="nk-source";hint.textContent=sections.length+" research sections · all source records remain accessible through pagination.";
 nav.append(hint);root.prepend(nav);
}
drawer();
const run={shipping,commodities,materials,housing}[kind];
if(run)run().then(()=>{sectionNavigation();status.textContent="Existing public source snapshots loaded where available. Dates are observation periods, not live refresh promises."+(missingSnapshots.size?" Unavailable snapshots: "+[...missingSnapshots].join(", "):"");const f=$("pg-fresh");if(f)f.lastElementChild.textContent="Source-dated evidence";}).catch(()=>{status.textContent="Some source data could not be rendered. Use the classic page for complete research tools.";});
