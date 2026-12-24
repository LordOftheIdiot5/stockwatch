import {lineChart} from "./common-v2.js";
const $=id=>document.getElementById(id);
const make=(tag,t)=>{const n=document.createElement(tag);if(t!==undefined)n.textContent=String(t);return n;};
const fmt=v=>v.toLocaleString("en-GB",{maximumFractionDigits:3});
const periodIndex=p=>{const m=/^(\d{4})(?:-Q([1-4]))?$/.exec(p);return m?+m[1]*(m[2]?4:1)+(m[2]?+m[2]-1:0):null;};
function validate(d){
 if(d?.kind!=="ssb_transport_public_projection"||d.schemaVersion!==1||d.sourceBlob!=="1f1c87962c1f4405f6127e6caa3c980827f0a4c2"||!Array.isArray(d.observations)||d.observations.length!==150||!d.sources)throw Error();
 const seen=new Set(),groups=new Map();
 for(const r of d.observations){
  const s=d.sources[r.source];
  if(!s||s.publisher!=="Statistics Norway"||s.license!=="CC BY 4.0"||!s.attribution||!Number.isFinite(r.value)||r.status!=="observed"||seen.has(r.id)||periodIndex(r.period)===null||!["year","quarter"].includes(r.periodFrequency)||((r.periodFrequency==="quarter")!==r.period.includes("-Q")))throw Error();
  seen.add(r.id);const k=JSON.stringify([r.source,r.scope,r.metric,r.unit,r.periodFrequency,r.priceBasis]);if(!groups.has(k))groups.set(k,[]);groups.get(k).push(r);
 }
 return groups;
}
const pretty=s=>String(s??"").replaceAll("_"," ");
const scopes={NO_lorries_national:"Norwegian lorries · national transport",NO_lorries_international:"Norwegian lorries · international transport",rail_all_routes:"Railway · all routes",all_passenger:"Domestic · all passenger transport",rail_bound_passenger:"Domestic · rail-bound passengers",road_passenger:"Domestic · road passengers",mainland_freight:"Domestic · mainland freight",rail_freight:"Domestic · rail freight",road_freight:"Domestic · road freight"};
const metrics={vehicle_distance:"Vehicle distance",freight_mass:"Freight mass",freight_work:"Freight transport work",empty_distance_share:"Empty running share",average_haul:"Average haul",boardings:"Passenger boardings",passenger_work:"Passenger transport work"};
const why={vehicle_distance:"Distance travelled indicates activity and demand for vehicle servicing and road capacity.",freight_mass:"Tonnage measures physical goods movement; not freight revenue.",freight_work:"Tonne-kilometres combine load and distance, showing demand for transport capacity.",empty_distance_share:"Empty running measures vehicle utilisation, not profit margin.",average_haul:"Average haul indicates journey distance and logistics intensity.",boardings:"Boardings indicate passenger demand; not unique people or ticket revenue.",passenger_work:"Passenger-kilometres measure passenger movement over distance, not fare income."};
function label(k){return [scopes[k[1]]||pretty(k[1]),metrics[k[2]]||pretty(k[2]),pretty(k[3]),k[4]==="year"?"Annual":"Quarterly"].join(" · ");}
function category(k,c){const [source,scope,metric]=k;if(c==="all")return true;if(c==="road")return source==="lorry"||scope.startsWith("road_");if(c==="rail")return source==="rail"||scope.startsWith("rail_");if(c==="freight")return source==="lorry"||metric.startsWith("freight_");if(c==="passenger")return ["boardings","passenger_work"].includes(metric);return false;}
function link(parent,url,t){const u=new URL(url);if(u.protocol!=="https:"||u.username||u.password)throw Error();const a=make("a",t);a.href=u.href;a.rel="noopener noreferrer";a.target="_blank";parent.append(a);}
async function main(){
 try{
  const res=await fetch("data/ssb-transport-public-v1.json",{cache:"no-cache"});if(!res.ok)throw Error();const d=await res.json(),g=validate(d),sel=$("ssb-series"),range=$("ssb-range");
  const keys=[...g.keys()].sort((a,b)=>g.get(b).length-g.get(a).length||a.localeCompare(b));
  const filter=$("ssb-category"),frequency=$("ssb-frequency");
  function options(){const old=sel.value;sel.replaceChildren();for(const k of keys){const def=JSON.parse(k);if(!category(def,filter.value)||(frequency.value!=="all"&&def[4]!==frequency.value))continue;const o=make("option",label(def));o.value=k;sel.append(o);}if([...sel.options].some(o=>o.value===old))sel.value=old;sel.disabled=!sel.options.length;draw();}
  for(const [id,scope,metric,source] of [["ssb-road-kpi","NO_lorries_national","freight_mass","lorry"],["ssb-rail-kpi","rail_all_routes","freight_mass","rail"],["ssb-passenger-kpi","rail_all_routes","boardings","rail"]]){const r=d.observations.find(r=>r.scope===scope&&r.metric===metric&&r.source===source&&r.period==="2025");if(r)$(id).textContent=fmt(r.value)+" "+pretty(r.unit);}

  function draw(){
   if(!g.has(sel.value)){$("ssb-selected").textContent="No observations match these filters.";$("ssb-chart").replaceChildren();$("ssb-rows").replaceChildren();$("ssb-source").replaceChildren();$("ssb-explain").textContent="Try another research topic or frequency.";$("ssb-change").textContent="Unavailable";return;}
   const all=[...g.get(sel.value)].sort((a,b)=>a.period.localeCompare(b.period)),latest=all.at(-1),rows=range.value==="all"?all:all.filter(r=>+r.period.slice(0,4)>=+latest.period.slice(0,4)-Number(range.value)+1);
   const source=d.sources[latest.source],chart=$("ssb-chart"),body=$("ssb-rows"),provenance=$("ssb-source");chart.replaceChildren();body.replaceChildren();provenance.replaceChildren();
   $("ssb-selected").textContent=rows.length+" observations · latest retained "+latest.period+": "+fmt(latest.value)+" "+latest.unit.replaceAll("_"," ");
   $("ssb-explain").textContent=why[latest.metric]||"Source-defined observed transport statistics.";
   const prior=all.find(r=>periodIndex(r.period)===periodIndex(latest.period)-(latest.periodFrequency==="quarter"?4:1));
   $("ssb-change").textContent=prior&&prior.value!==0?(latest.unit==="percent"?((latest.value-prior.value)>=0?"+":"")+fmt(latest.value-prior.value)+" percentage points":((latest.value/prior.value-1)*100>=0?"+":"")+((latest.value/prior.value-1)*100).toFixed(1)+"%")+" vs "+prior.period:"Comparable prior-year observation unavailable";
   const unique=new Set(rows.map(r=>r.period)).size===rows.length,contiguous=rows.every((r,i)=>!i||periodIndex(r.period)===periodIndex(rows[i-1].period)+1);
   if(unique&&contiguous&&rows.length>=2)lineChart(chart,rows.map(r=>({date:r.period,value:r.value})),{unit:latest.unit.replaceAll("_"," "),label:latest.metric.replaceAll("_"," ")});
   else chart.append(make("p","Continuous historical chart unavailable for this selection; retained observations are listed below."));
   for(const r of rows){const tr=make("tr");for(const v of [r.period,fmt(r.value),r.unit.replaceAll("_"," ")])tr.append(make("td",v));body.append(tr);}
   provenance.append(make("p",source.attribution+" · "+source.locator+" · Published "+source.published+" · Retrieved "+source.retrievedOn+" · "+source.transformation));
   link(provenance,source.url,"Official SSB source");provenance.append(document.createTextNode(" · "));link(provenance,source.licenseUrl,source.license);
  }
  sel.addEventListener("change",draw);range.addEventListener("change",draw);filter.addEventListener("change",options);frequency.addEventListener("change",options);for(const b of document.querySelectorAll("[data-ssb-topic]"))b.addEventListener("click",()=>{filter.value=b.dataset.ssbTopic;frequency.value="all";options();$("investment").scrollIntoView({block:"start"});sel.focus({preventScroll:true});});options();
  $("ssb-total").textContent=String(d.observations.length);$("ssb-status").textContent=d.observations.length+" official observations · "+g.size+" separate series · snapshot "+d.asOf;
  $("ssb-controls").hidden=false;$("ssb-detail").hidden=false;
 }catch{
  $("ssb-total").textContent="Unavailable";$("ssb-status").textContent="Official transport statistics unavailable."; $("ssb-controls").hidden=true;$("ssb-detail").hidden=true;
 }
}
main();
