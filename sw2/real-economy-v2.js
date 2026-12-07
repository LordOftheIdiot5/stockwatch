import {$,esc,safeUrl,num,nf,pct,loadAll,universe,companyUrl,multiChart,drawer} from "./common-v2.js";
const root=$("re-content"), status=$("re-status"), kind=document.body.dataset.rebuild;
const empty="No eligible observations in this published snapshot.";
const arr=x=>Array.isArray(x)?x:[];
const fmt=v=>num(v)===null?"Unavailable":nf(v,Math.abs(v)<100?2:0);
const src=(url,label="Source")=>safeUrl(url)?'<a href="'+esc(url)+'" target="_blank" rel="noopener noreferrer">'+esc(label)+' ↗</a>':esc(label);
const text=v=>esc(v??"Not reported");
const card=(title,desc,body)=>{const s=document.createElement("section");s.className="nk-card";s.innerHTML="<h2>"+esc(title)+"</h2><p class='re-note'>"+esc(desc)+"</p>"+body;root.append(s);return s;};
const kpis=items=>'<div class="re-kpis">'+items.map(([a,b,c])=>'<div class="re-kpi"><span class="nk-label">'+esc(a)+'</span><strong>'+esc(b)+'</strong><span class="nk-source">'+esc(c)+'</span></div>').join("")+'</div>';
function table(host,heads,rows,limit=35){
  let page=0;
  const draw=()=>{host.innerHTML='<div class="re-table"><table class="nk-table"><thead><tr>'+heads.map(h=>'<th scope="col">'+esc(h)+'</th>').join("")+'</tr></thead><tbody>'+rows.slice(page*limit,(page+1)*limit).map(r=>'<tr>'+r.map(v=>'<td>'+v+'</td>').join("")+'</tr>').join("")+'</tbody></table></div>'+(rows.length?'<div class="re-pager"><button type="button" data-prev>Previous</button><span>'+ (page*limit+1)+'–'+Math.min(rows.length,(page+1)*limit)+' of '+nf(rows.length)+'</span><button type="button" data-next>Next</button></div>':'<p class="re-note">'+empty+'</p>');
  const prev=host.querySelector("[data-prev]"),next=host.querySelector("[data-next]");
  if(prev){prev.disabled=page===0;next.disabled=(page+1)*limit>=rows.length;prev.onclick=()=>{page--;draw()};next.onclick=()=>{page++;draw()};}};
  draw();
}
function points(history){const m=new Map();for(const p of arr(history)){const d=Array.isArray(p)?p[0]:p.date||p.period||p.periodEnd,v=Array.isArray(p)?p[1]:p.value;if(typeof d==="string"&&/^\d{4}(?:[-]?(?:Q[1-4]|M?\d{2})(?:-\d{2})?)?$/.test(d)&&num(v)!==null){const old=m.get(d);if(old!==undefined&&old!==v)m.set(d,null);else if(!m.has(d))m.set(d,v);}}return [...m].filter(([,v])=>v!==null).sort((a,b)=>a[0].localeCompare(b[0]));}
function periodDay(s){const m=/^(\d{4})(?:-?(?:Q([1-4])|M?(\d{2}))(?:-(\d{2}))?)?$/.exec(s);if(!m)return NaN;return Date.UTC(+m[1],m[2]?+m[2]*3-1:m[3]?+m[3]-1:11,m[4]?+m[4]:1);}
function inRange(s,last,years){if(!years)return true;const d=new Date(periodDay(last));d.setUTCFullYear(d.getUTCFullYear()-years);return periodDay(s)>=+d;}
function choices(el,values){el.replaceChildren(...values.map(([id,label])=>new Option(label,id)));}
function seriesCard(title,note,series){
 const list=arr(series).filter(s=>points(s.history).length);
 const box=card(title,note,'<div class="re-controls"><label>Series <select data-series></select></label><label>Range <select data-range><option value="1">1 year</option><option value="3">3 years</option><option value="5">5 years</option><option value="10">10 years</option><option value="0" selected>All</option></select></label><label>Compare with <select data-compare></select></label></div><div data-latest></div><div data-chart></div><p data-source class="nk-source"></p><details><summary>Source observations</summary><div data-rows></div></details>');
 const a=box.querySelector("[data-series]"),b=box.querySelector("[data-compare]"),range=box.querySelector("[data-range]");
 choices(a,list.map((s,i)=>[i,s.label]));choices(b,[["","None"],...list.map((s,i)=>[i,s.label])]);
 const draw=()=>{const main=list[+a.value];if(!main){box.querySelector("[data-chart]").textContent=empty;return;}
 const other=b.value!==""?list[+b.value]:null;
 const selected=[main,...(other&&other!==main?[other]:[])],h=selected.map(s=>points(s.history));
 const latest=h[0].at(-1);
 const labels=[...new Set(h.flatMap(v=>v.map(p=>p[0])))].filter(d=>inRange(d,latest[0],Number(range.value))).sort();
 let indexed=false,base=null;const maps=h.map(x=>new Map(x));
 if(selected.length>1){base=labels.find(d=>maps.every(m=>num(m.get(d))!==null&&m.get(d)>0));indexed=!!base;}
 const chart=box.querySelector("[data-chart]");
 if(selected.length>1&&!base){chart.textContent="No shared positive observation period. Select a comparable series.";}
 else{const lab=base?labels.filter(d=>d>=base):labels;multiChart(chart,lab,selected.map((s,i)=>({name:s.label,values:lab.map(d=>maps[i].has(d)?indexed?maps[i].get(d)/maps[i].get(base)*100:maps[i].get(d):null)})),{unit:indexed?"index":main.unit||"",base:indexed?100:null});}
 box.querySelector("[data-latest]").innerHTML=kpis(selected.map((s,i)=>[s.label,fmt(h[i].at(-1)[1]),h[i].at(-1)[0]+" · "+(s.unit||"Unit not reported")]));
 box.querySelector("[data-source]").innerHTML=selected.map(s=>src(s.url,s.provider||"Original source")+" · "+esc(s.unit||"")).join(" · ")+(indexed?" · Common-period index = 100 on "+esc(base)+". Not a comparison of absolute levels.":"");
 table(box.querySelector("[data-rows]"),["Period","Value","Unit","Source flag"],arr(main.history).slice().reverse().map(p=>[text(Array.isArray(p)?p[0]:p.date||p.period||p.periodEnd),fmt(Array.isArray(p)?p[1]:p.value),text(main.unit),text(Array.isArray(p)?p[2]:p.flag)]));
 };a.onchange=draw;b.onchange=draw;range.onchange=draw;draw();
}
const seriesFrom=d=>arr(d?.series).map(s=>({label:s.label,unit:s.unit,history:s.history,url:s.sourceUrl||d.sourceUrl,provider:s.provider||d.provider||d.source?.name||"Original source"}));
const geo={lon0:10,scale:2104.2275,x0:-5695.3652,y0:-2749.6217,w:11391,h:4982};
function project(lon,lat){const A1=1.340264,A2=-0.081106,A3=0.000893,A4=0.003796,M=Math.sqrt(3)/2,l=((((lon-geo.lon0+180)%360)+360)%360-180)*Math.PI/180,th=Math.asin(M*Math.sin(lat*Math.PI/180)),t2=th*th,t6=t2*t2*t2;return [2*l*Math.cos(th)/(Math.sqrt(3)*(A1+3*A2*t2+t6*(7*A3+9*A4*t2)))*geo.scale-geo.x0,-th*(A1+A2*t2+t6*(A3+A4*t2))*geo.scale-geo.y0];}
function mapCard(title,note,rows,source){
 const good=rows.filter(r=>num(r.lon)!==null&&num(r.lat)!==null&&Math.abs(r.lon)<=180&&Math.abs(r.lat)<=90);
 const box=card(title,note,'<div class="re-controls"><label>Category <select data-group></select></label><label>Find a location <input type="search" data-find></label><button type="button" data-reset>World view</button></div><svg class="re-map" viewBox="0 0 11391 4982" role="group" aria-label="'+esc(title)+'"><image href="brand/world-equalearth-sw2.svg" width="11391" height="4982"/><g data-dots></g></svg><p class="re-map-info" data-info role="status">Select a location on the map or in the list.</p><div data-locations></div><p class="nk-source">'+src(source)+" · Natural Earth public-domain basemap</p>");
 const select=box.querySelector("[data-group]"),find=box.querySelector("[data-find]"),svg=box.querySelector("svg"),dots=box.querySelector("[data-dots]");
 choices(select,[["","All"],...[...new Set(good.map(r=>r.group))].sort().map(x=>[x,x])]);
 function focus(r){const [x,y]=project(r.lon,r.lat),w=2400,h=1050;svg.setAttribute("viewBox",[Math.max(0,Math.min(geo.w-w,x-w/2)),Math.max(0,Math.min(geo.h-h,y-h/2)),w,h].join(" "));box.querySelector("[data-info]").textContent=r.label+" · "+r.group+" · "+(r.detail||"Geographic reference only");}
 function draw(){const q=find.value.toLowerCase(),selected=good.filter(r=>(!select.value||r.group===select.value)&&(!q||(r.label+" "+r.group+" "+r.detail).toLowerCase().includes(q)));dots.innerHTML=selected.map((r,i)=>{const [x,y]=project(r.lon,r.lat);return '<circle cx="'+x.toFixed(1)+'" cy="'+y.toFixed(1)+'" r="'+(good.length>200?24:60)+'" data-i="'+i+'"><title>'+esc(r.label)+'</title></circle>';}).join("");dots.onclick=e=>{const i=e.target.getAttribute("data-i");if(i!==null&&selected[+i])focus(selected[+i]);};
 const rowsHost=box.querySelector("[data-locations]");table(rowsHost,["Location","Category","Reference"],selected.map((r,i)=>['<button type="button" data-location="'+i+'">'+esc(r.label)+'</button>',esc(r.group),esc(r.detail||"Geographic reference")]));
 rowsHost.onclick=e=>{const i=e.target.closest("[data-location]")?.dataset.location;if(i!==undefined)focus(selected[+i]);};box.querySelector("[data-info]").textContent=nf(selected.length)+" mapped reference locations. Select a location for detail.";
 }select.onchange=draw;find.oninput=draw;box.querySelector("[data-reset]").onclick=()=>svg.setAttribute("viewBox","0 0 11391 4982");draw();
}
const listings={listing:"data/listing-coverage-v1.json",grid:"data/grid-listing-expansion-v1.json",signals:"data/signals.json",ms:"data/marketstack-closes-v1.json"};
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

async function shipping(){
 const d=await loadAll({...listings,atlas:"data/shipping-world-atlas-v118.json",ports:"data/shipping-ports.json",network:"data/shipping-connectivity.json",roro:"data/shipping-roro-traffic.json",offshore:"data/offshore-rate-evidence-v117s.json",rates:"data/shipping-usda-ocean-rates-s1.json",routes:"data/freight-routes.json",cost:"data/shipping-open.json",operating:"data/company-operating-metrics.json",investment:"data/issuer-investments.json"});
 mapCard("Global maritime atlas","Approximate port-area references, not live AIS or shipment locations. "+(d.atlas?.vesselSourceStatus?.message||"Live vessel positions unavailable."),arr(d.atlas?.ports).map(p=>({lon:p.lon,lat:p.lat,label:p.name,group:p.region,detail:p.geometryQuality})),d.atlas?.referenceUrl);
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
 seriesCard("Issuer operating history","Corporate operating metrics are specific to issuer and reporting period.",arr(d.operating?.companies).flatMap(c=>arr(c.series).map(s=>({label:c.issuer+" · "+s.label,unit:s.unit,history:s.observations,url:s.observations?.at(-1)?.sourceUrl,provider:c.issuer}))));
 const inv=card("Reported investment relationships","Dated issuer-reported ownership of investments, not an inferred exposure.",'<div data-table></div>');
 table(inv.querySelector("[data-table]"),["Owner","Investment","Relationship","Reported equity","Date","Disclosure"],arr(d.investment?.owners).flatMap(o=>arr(o.investments).flatMap(i=>arr(i.ownership).map(p=>[text(o.name),text(i.targetName),text(i.relationship),fmt(p.percent)+"%",text(p.asOf),src(p.sourceUrl)]))));
 companyList(d,/shipping|maritime|offshore|marine|tanker|freight/i,"Listed maritime companies");
 voyageScenario();
}
async function commodities(){
 const d=await loadAll({...listings,context:"data/context.json",official:"data/economic-feeds.json",open:"data/open-data.json"});
 const rows=arr(d.context?.commodities),box=card("Market references","Saved observations from existing Stockwatch context. Proxy and retained values are explicitly marked.",'<div class="re-controls"><label>Market group <select data-group></select></label></div><div data-tiles></div><div data-table></div>');
 const select=box.querySelector("select");choices(select,[["","All markets"],...[...new Set(rows.map(r=>r.group))].map(x=>[x,x])]);function draw(){const list=rows.filter(r=>!select.value||r.group===select.value);box.querySelector("[data-tiles]").innerHTML=kpis(list.map(r=>[r.name,fmt(r.last),(r.unit||"")+" · "+(r.date||"Date unavailable")+" · "+(r.proxy?"Proxy":r.observationStatus==="retained"?"Last known":"Market reference")]));table(box.querySelector("[data-table]"),["Market","Last saved","Reported 1D","Reported 1M","52-week range","Observation type"],list.map(r=>[text(r.name)+" · "+text(r.ticker),fmt(r.last)+" "+text(r.unit)+" · "+text(r.date),esc(pct(r.changePct)),esc(pct(r.monthPct)),fmt(r.yearLow)+"–"+fmt(r.yearHigh),r.proxy?"Proxy":r.observationStatus==="retained"?"Retained prior observation":"Market reference"]));}select.onchange=draw;draw();
 seriesCard("Official commodity-related history","Only genuinely dated official series; price observations and producer-price indices are distinct measures.",seriesFrom(d.official).filter(s=>/crude|steel|fertili[sz]er|freight/i.test(s.label)));
 companyList(d,/oil|gas|energy|metal|mining|steel|fertili[sz]er|commodity|forest|paper|agricultur/i,"Related industry research");
}
async function materials(){
 const d=await loadAll({...listings,geo:"data/mineral-geography-n82.json",summary:"data/mineral-facility-summary-n78.json",global:"data/global-facilities-h95-pilot.json",stats:"data/materials-n77.json"});
 const p=arr(d.geo?.rows).filter(r=>r.kind==="POINT").map(r=>({lon:r.properties?.LONGITUDE,lat:r.properties?.LATITUDE,label:r.properties?.DEPOSIT_NA||r.id,group:r.properties?.CRITICAL_M||"Unclassified",detail:(r.properties?.LOCATION||"")+" · "+(d.geo?.referencePeriod||"Historical reference period unavailable")}));
 mapCard("Global mineral deposit geography","Historical USGS deposit/district points; not current operating mine locations. Polygon records remain in the classic atlas.",p,d.geo?.sourceUrl);
 const sum=d.summary;card("United States facility inventory","USGS distinct facilities and overlapping category counts; not a current operational certification.",kpis([["Source records",sum?.sourceRows??"Unavailable","USGS"],["Distinct facility IDs",sum?.uniqueFacilityIds??"Unavailable","USGS"],["Commodity labels",sum?.commodityLabels??"Unavailable","Overlapping groups"]])+'<p class="nk-source">'+src(sum?.source,"USGS original inventory")+'</p>');
 for(const [key,groups] of Object.entries(sum?.groups||{})){const s=card("US facility summary · "+key,"Category counts overlap; do not sum them as unique facilities.",'<div data-table></div>');table(s.querySelector("[data-table]"),["Category","Reported count"],Object.entries(groups).map(([k,v])=>[text(k),fmt(v)]));}
 const f=d.global,records=arr(f?.records).map(r=>r.map(i=>f.strings?.[i]??""));
 const box=card("Global facility evidence","USGS 2024 International Minerals Yearbook. Historical reported facilities and products, not a current mine register.",'<div class="re-controls"><label>Search facility, operator or material <input data-q type="search"></label><label>Country <select data-c></select></label><label>Commodity <select data-m></select></label></div><div data-table></div><div data-detail></div><p class="nk-source">'+src(f?.sourceUrl,"USGS yearbook")+'</p>');
 const c=box.querySelector("[data-c]"),m=box.querySelector("[data-m]"),q=box.querySelector("[data-q]");for(const [el,i] of [[c,4],[m,5]])choices(el,[["","All"],...[...new Set(records.map(r=>r[i]).filter(Boolean))].sort().map(v=>[v,v])]);
 function draw(){const filtered=records.filter(r=>(!c.value||r[4]===c.value)&&(!m.value||r[5]===m.value)&&(!q.value||r.join(" ").toLowerCase().includes(q.value.toLowerCase())));const host=box.querySelector("[data-table]");table(host,["Facility","Country","Commodity","Reported operator","Capacity / unit","Status"],filtered.map((r,i)=>['<button data-record="'+i+'">'+text(r[2]||r[1])+'</button>',text(r[4]),text(r[5]),text(r[23]),text(r[13])+" "+text(r[14]),text(r[18])]));host.onclick=e=>{const i=e.target.closest("[data-record]")?.dataset.record;if(i===undefined)return;const r=filtered[+i];box.querySelector("[data-detail]").innerHTML="<h3>"+text(r[2])+"</h3><dl class='re-detail'>"+arr(f.fields).map((field,k)=>"<dt>"+esc(field)+"</dt><dd>"+text(r[k]||"Not reported")+"</dd>").join("")+"</dl><p class='re-note'>Source-reported operator and operator equity owners; no direct mine ownership or current stability inferred.</p>";};box.querySelector("[data-detail]").textContent="Select a record for original facility fields.";};c.onchange=draw;m.onchange=draw;q.oninput=draw;draw();
 const stats=card("Mineral production and reserves","USGS selected source observations; values retain original units, estimate notes and periods.",'<div class="re-controls"><label>Search material or geography <input data-q type="search"></label></div><div data-table></div><p class="nk-source">'+src(d.stats?.sourceUrl,"USGS commodity summaries")+'</p>');
 function filter(){const q=stats.querySelector("[data-q]").value.toLowerCase();const rows=arr(d.stats?.rows).filter(r=>!q||r.join(" ").toLowerCase().includes(q));table(stats.querySelector("[data-table]"),arr(d.stats?.fields),rows.map(r=>r.map(text)));}stats.querySelector("[data-q]").oninput=filter;filter();
 mineralHistory(d.stats);
 companyList(d,/mining|metal|steel|material|alumin|copper|chemical/i,"Materials industry research");
}
const countries={FI:"Finland",FII:"Finland",FIA:"Finland",NO:"Norway",NOI:"Norway",NOFQ:"Norway",NOFA:"Norway",SE:"Sweden",DK:"Denmark",NL:"Netherlands",UK:"United Kingdom",EU:"Eurostat"};
const priceMetrics={"price":"EUR/m²","price-nok":"NOK/m²","price-dkk":"DKK/m², transactions","asking-initial-dkk":"DKK/m², initial asking","asking-delisting-dkk":"DKK/m², delisting asking","price-gbp":"GBP/dwelling","price-sek-thousands":"thousand SEK/dwelling","price-eur-dwelling":"EUR/dwelling","price-nok-freeholder":"NOK/m², historical freeholder basis","index-fi-long":"Index (2015=100)","index-fi-real":"Real index (2015=100)","index-no":"Index (2015=100)","index-no-sa":"Seasonally adjusted index (2015=100)","index-uk":"UK HPI","index":"Source-defined index","sales":"Transactions"};
function priceSeries(docs){
 const m=new Map();
 function add(key,p,v,flag,doc){if(!Array.isArray(key)||key.length<6||num(v)===null)return;const [source,code,city,type,segment,metric]=key;const id=JSON.stringify(key.slice(0,6));let s=m.get(id);if(!s){const z=doc.sources?.[source];s={source,code,city,type,segment,metric,label:city+" · "+segment+" · "+metric,unit:priceMetrics[metric]||metric,provider:z?.name,url:z?.url,history:[]};m.set(id,s);}s.history.push([p,v,flag]);}
 for(const d of docs.filter(Boolean)){for(const r of arr(d.rows))add([r[0],r[1],r[2],r[3],r[4],r[6]],r[5],r[7],r[8],d);for(const [k,obs] of arr(d.groups))for(const p of arr(obs))add(k,p[0],p[1],k[6]||p[2],d);}
 return [...m.values()];
}
async function housing(){
 const names=["housing-n77","housing-norway-n77","housing-denmark-n80","housing-sweden-n79","housing-netherlands-n85","housing-finland-h110","housing-history-h109","housing-uk-h93-compact","housing-uk-n78","housing-mortgage-h113","housing-mortgage-h114","housing-rents-h119","housing-permits-h119","housing-income-h122","housing-overburden-h122","housing-completions-no-h125","housing-completions-se-h125","housing-completions-fi-h125","housing-geography-n77"];
 const d=await loadAll(Object.fromEntries(names.map(n=>[n,"data/"+n+".json"])));
 const prices=priceSeries(names.slice(0,9).map(n=>d[n])).filter(s=>points(s.history).length);
 const c=card("Choose a housing market","Source definitions remain separate: completed transactions, asking prices, indexes and transaction counts are different measures.",'<div class="re-controls"><label>Country / source <select data-country></select></label><label>Measurement <select data-metric></select></label><label>Property type <select data-type></select></label><label>City / region <select data-city></select></label><label>Compare another city <select data-compare></select></label><label>Range <select data-range><option value="1">1Y</option><option value="3">3Y</option><option value="5">5Y</option><option value="10">10Y</option><option value="0" selected>All</option></select></label></div><div data-latest></div><div data-chart></div><p data-source class="nk-source"></p><div data-table></div>');
 const get=n=>c.querySelector("[data-"+n+"]"),co=get("country"),me=get("metric"),ty=get("type"),city=get("city"),cmp=get("compare"),range=get("range");
 const u=xs=>[...new Set(xs)].sort();choices(co,u(prices.map(s=>s.source)).map(s=>[s,(countries[s]||s)+" · "+s]));
 let selected=[];
 function filter(){const country=prices.filter(s=>s.source===co.value);choices(me,u(country.map(s=>s.metric)).map(s=>[s,priceMetrics[s]||s]));type();}
 function type(){const list=prices.filter(s=>s.source===co.value&&s.metric===me.value);choices(ty,u(list.map(s=>s.segment)).map(s=>[s,s]));places();}
 function places(){selected=prices.filter(s=>s.source===co.value&&s.metric===me.value&&s.segment===ty.value);choices(city,selected.map((s,i)=>[i,s.city+" · "+s.code]));choices(cmp,[["","None"],...selected.map((s,i)=>[i,s.city+" · "+s.code])]);draw();}
 function draw(){const a=selected[+city.value],b=cmp.value===""?null:selected[+cmp.value];if(!a){get("chart").textContent=empty;return;}const list=[a,...(b&&b!==a?[b]:[])],h=list.map(s=>points(s.history)),maps=h.map(x=>new Map(x)),last=h[0].at(-1);if(!last){get("chart").textContent=empty;return;}const labels=[...new Set(h.flatMap(x=>x.map(p=>p[0])))].filter(p=>inRange(p,last[0],Number(range.value))).sort(),base=list.length>1?labels.find(p=>maps.every(m=>num(m.get(p))!==null&&m.get(p)>0)):null;get("latest").innerHTML=kpis(list.map((s,i)=>[s.city,fmt(h[i].at(-1)?.[1]),(h[i].at(-1)?.[0]||"No date")+" · "+s.unit]));
 if(list.length>1&&!base)get("chart").textContent="No comparable shared observation period.";else{const lab=base?labels.filter(p=>p>=base):labels;multiChart(get("chart"),lab,list.map((s,i)=>({name:s.city,values:lab.map(p=>maps[i].has(p)?base?maps[i].get(p)/maps[i].get(base)*100:maps[i].get(p):null)})),{unit:base?"index":a.unit,base:base?100:null});}
 get("source").innerHTML=src(a.url,a.provider||"Source")+(base?" · Rebased to 100 at "+esc(base):"")+" · Existing source flags and observation periods retained below.";
 table(get("table"),["Period","Value","Measurement","Source flag"],a.history.slice().sort((x,y)=>String(y[0]).localeCompare(String(x[0]))).map(r=>[text(r[0]),fmt(r[1]),text(a.unit),text(r[2])]));}
 co.onchange=filter;me.onchange=type;ty.onchange=places;city.onchange=draw;cmp.onchange=draw;range.onchange=draw;filter();
 const e=d["housing-mortgage-h113"],n=d["housing-mortgage-h114"];
 const mortgageSeries=[...arr(e?.groups).map(([k,h])=>({label:k+" · ECB new housing loans",unit:e.unit,history:h,url:e.sourceUrl,provider:e.source,currency:"EUR"})),...arr(n?.groups).map(([k,h])=>({label:"Norway · "+k.join(" · "),unit:"percent per annum",history:h,url:n.sourceUrl,provider:n.source,currency:"NOK"}))];
 seriesCard("Mortgage financing","ECB euro-area new housing loans and Norwegian loan types. Different loan definitions and currencies; not personal borrowing quotes.",mortgageSeries);
 mortgageScenario(mortgageSeries);
 const geography=d["housing-geography-n77"];
 mapCard("European housing geography","Representative populated-place reference points for source geographies, not individual properties, boundaries or transaction locations.",arr(geography?.rows).map(r=>({lon:r.lon,lat:r.lat,label:r.geography,group:r.country,detail:r.scope||"Geographic reference"})),geography?.sourceUrl);
 for(const [key,title,unit] of [["housing-rents-h119","Rental market","Source rent index"],["housing-permits-h119","Residential building permits","Source permits index"],["housing-income-h122","Household income","EUR/equivalised person"],["housing-overburden-h122","Housing cost overburden","percent"],["housing-completions-no-h125","Completed dwellings · Norway","dwellings"],["housing-completions-se-h125","Completed dwellings · Sweden","dwellings"],["housing-completions-fi-h125","Completed dwellings · Finland","dwellings"]]){const x=d[key];seriesCard(title,x?.scope||"Source snapshot unavailable.",arr(x?.series).map(s=>({label:(s.geoName||s.geo)+(s.buildingName?" · "+s.buildingName:""),history:s.observations,unit:x.unit||unit,url:x.sourceDataBrowser||x.sourceUrl,provider:x.source})));}
}
drawer();
const run={shipping,commodities,materials,housing}[kind];
if(run)run().then(()=>{status.textContent="Existing public source snapshots loaded where available. Dates are observation periods, not live refresh promises.";const f=$("pg-fresh");if(f)f.lastElementChild.textContent="Source-dated evidence";}).catch(()=>{status.textContent="Some source data could not be rendered. Use the classic page for complete research tools.";});
