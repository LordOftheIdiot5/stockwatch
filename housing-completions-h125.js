/* H125: independently validated source-defined completed dwelling counts. */
(()=>{
"use strict";
const $=id=>document.getElementById("h125-"+id);if(!$("country"))return;
const hash=/^[0-9a-f]{64}$/,isDate=s=>typeof s==="string"&&/^20\d\d-\d\d-\d\dT/.test(s)&&Number.isFinite(Date.parse(s));
const receipt=d=>hash.test(d.sourceSha256)&&hash.test(d.normalizedSha256)&&isDate(d.retrievedAt);
// The files are renewed once a month (scripts/housing_refresh.py). After 45 days without a renewal the page says so.
const renewed=d=>{const days=Math.floor((Date.now()-Date.parse(d.retrievedAt))/86400000),on=new Date(d.retrievedAt).toLocaleDateString("en-GB",{day:"numeric",month:"long",year:"numeric",timeZone:"UTC"});return days>45?"Out of date: last renewed "+on+".":"Last renewed "+on+"."};
const config={
 FI:{name:"Finland",source:"Statistics Finland",freq:"monthly",series:20,url:"https://pxdata.stat.fi/PxWeb/pxweb/en/StatFin/StatFin__raku/156f.px/",terms:"https://stat.fi/en/services/statistical-data-services/open-data-and-interfaces",license:"CC BY 4.0",geo:"SSS",building:"SSS"},
 NO:{name:"Norway",source:"Statistics Norway",freq:"annual",series:21,url:"https://www.ssb.no/en/statbank/table/05940/",terms:"https://www.ssb.no/en/api",license:"CC BY 4.0",geo:"0",building:"111"},
 SE:{name:"Sweden",source:"Statistics Sweden",freq:"annual",series:8,url:"https://www.statistikdatabasen.scb.se/pxweb/en/ssd/START__BO__BO0101__BO0101A/LghReHustypAr/",terms:"https://www.scb.se/en/services/open-data-api/",license:"CC0",geo:"00",building:"FLERBO"}
};
const el=(tag,t)=>{const n=document.createElement(tag);if(t!=null)n.textContent=t;return n};
const svg=(tag,a,t)=>{const n=document.createElementNS("http://www.w3.org/2000/svg",tag);for(const [k,v] of Object.entries(a))n.setAttribute(k,String(v));if(t!=null)n.textContent=t;return n};
const fmt=v=>v.toLocaleString("en-GB");
const tick=(p,f)=>f==="monthly"?Number(p.slice(0,4))*12+Number(p.slice(5))-1:Number(p);
const period=p=>p.replace("M","-");
const fail=()=>{throw Error("Invalid completion snapshot")};
function validate(d,k){
 const c=config[k];
 if(d.schemaVersion!==1||d.country!==k||d.source!==c.source||d.frequency!==c.freq||d.unit!=="dwellings"||d.publication!=="public_statistical_projection"||!receipt(d)||d.sourceUrl!==c.url||d.terms!==c.terms||d.license!==c.license||d.sourceObservationCount!==d.observationCount+d.excludedObservationCount||typeof d.scope!=="string"||!Array.isArray(d.series)||d.series.length<c.series)fail();
 const keys=new Set();let total=0;
 for(const s of d.series){
  const key=s.geo+"|"+s.building;
  if(typeof s.geo!=="string"||typeof s.building!=="string"||typeof s.geoName!=="string"||typeof s.buildingName!=="string"||keys.has(key)||!Array.isArray(s.observations)||!s.observations.length||(k==="NO"&&s.geo!=="0"))fail();
  keys.add(key);let prev=-1;
  for(const r of s.observations){
   if(!Array.isArray(r)||r.length!==3||typeof r[0]!=="string"||!(c.freq==="monthly"?/^20\d\dM(0[1-9]|1[0-2])$/:/^20\d\d$/).test(r[0])||Number(r[0].slice(0,4))<2010||Number(r[0].slice(0,4))>Number(d.retrievedAt.slice(0,4))||!Number.isSafeInteger(r[1])||r[1]<0||typeof r[2]!=="string")fail();
   const t=tick(r[0],c.freq);if(t<=prev)fail();prev=t;total++;
  }
 }
 if(total!==d.observationCount||!keys.has(c.geo+"|"+c.building))fail();
 return d;
}
const data=new Map();
function options(n,items,preferred){n.replaceChildren(...items.map(([v,t])=>Object.assign(el("option",t),{value:v})));if(items.some(x=>x[0]===preferred))n.value=preferred;n.disabled=!items.length;}
function render(){
 const k=$("country").value,d=data.get(k);if(!d)return;
 const s=d.series.find(x=>x.geo===$("geo").value&&x.building===$("building").value);if(!s)return;
 const all=s.observations,end=all.at(-1),step=d.frequency==="monthly"?12:1,et=tick(end[0],d.frequency),old=all.find(r=>tick(r[0],d.frequency)===et-5*step);
 const rows=$("range").value==="max"?all:all.filter(r=>tick(r[0],d.frequency)>=et-Number($("range").value)*step);
 const broken=all.some(r=>tick(r[0],d.frequency)>et-5*step&&/b/i.test(r[2]));
 $("latest").textContent=fmt(end[1]);$("date").textContent=period(end[0])+" · "+d.frequency+(end[2]?" · flag "+end[2]:"");
 $("change").textContent=old&&old[1]>0&&!broken?((end[1]-old[1])/old[1]*100>0?"+":"")+((end[1]-old[1])/old[1]*100).toFixed(1)+"%":"Unavailable";
 $("change-note").textContent=broken?"Break in comparison interval.":old&&old[1]>0?period(old[0])+" → "+period(end[0]):"No nonzero exact reference.";
 $("scope").textContent=d.scope+" "+s.geoName+" · "+s.buildingName+". "+(d.frequency==="monthly"?"Monthly counts, not seasonally adjusted or annualized.":"Annual counts.");
 const first=tick(rows[0][0],d.frequency),missing=et-first+1-rows.length;
 $("period").textContent=period(rows[0][0])+" – "+period(end[0])+" · "+rows.length+" observations · "+missing+" missing periods within range.";
 const chart=$("chart"),high=Math.max(1,...rows.map(r=>r[1]))*1.1,x=t=>76+532*(t-first)/Math.max(1,et-first),y=v=>218-188*v/high;
 chart.replaceChildren();chart.setAttribute("aria-label",s.geoName+" "+s.buildingName+" completed dwellings "+period(rows[0][0])+" to "+period(end[0]));
 for(let i=0;i<=4;i++){const v=high*i/4;chart.append(svg("line",{x1:76,x2:608,y1:y(v),y2:y(v),class:"h116-grid"}),svg("text",{x:67,y:y(v)+4,"text-anchor":"end",class:"h116-axis"},fmt(Math.round(v))));}
 for(const [r,a] of [[rows[0],"start"],[rows[Math.floor(rows.length/2)],"middle"],[end,"end"]])chart.append(svg("text",{x:x(tick(r[0],d.frequency)),y:240,"text-anchor":a,class:"h116-axis"},period(r[0])));
 let path="",prev=-10;
 for(const r of rows){const t=tick(r[0],d.frequency);path+=(t===prev+1&&!/b/i.test(r[2])?"L":"M")+x(t).toFixed(2)+" "+y(r[1]).toFixed(2)+" ";prev=t;}
 chart.append(svg("path",{d:path,fill:"none",class:"h116-rate-line"}));
 for(const r of rows){const dot=svg("circle",{cx:x(tick(r[0],d.frequency)),cy:y(r[1]),r:rows.length>100?1.8:3,class:"h116-rate-point"});dot.append(svg("title",{},period(r[0])+" · "+fmt(r[1])+" dwellings"+(r[2]?" · "+r[2]:"")));chart.append(dot);}
 $("rows").replaceChildren(...rows.slice().reverse().map(r=>{const tr=el("tr");for(const v of [period(r[0]),fmt(r[1]),r[2]||"Not supplied"])tr.append(el("td",v));return tr;}));
 const source=$("source");source.replaceChildren(el("strong",renewed(d)),document.createTextNode(" "+d.source+" · "+d.license+" · accessed "+d.retrievedAt.slice(0,10)+" · "));
 for(const [label,url] of [["Source table",d.sourceUrl],["Reuse terms",d.terms]]){const a=el("a",label);a.href=url;source.append(a,document.createTextNode(" · "));}
 source.append(document.createTextNode(d.modifications));
}
function buildings(preferred){const d=data.get($("country").value);if(!d)return;options($("building"),d.series.filter(s=>s.geo===$("geo").value).map(s=>[s.building,s.buildingName]),preferred);render();}
function geos(){const k=$("country").value,d=data.get(k);if(!d)return;options($("geo"),[...new Map(d.series.map(s=>[s.geo,s.geoName]))],config[k].geo);buildings(config[k].building);}
$("country").addEventListener("change",geos);$("geo").addEventListener("change",()=>buildings($("building").value));$("building").addEventListener("change",render);$("range").addEventListener("change",render);
(async()=>{const keys=Object.keys(config);const res=await Promise.allSettled(keys.map(async k=>{const r=await fetch("data/housing-completions-"+k.toLowerCase()+"-h125.json",{credentials:"same-origin",cache:"no-cache",signal:AbortSignal.timeout(12000)});if(!r.ok)fail();return validate(await r.json(),k);}));
 keys.forEach((k,i)=>{if(res[i].status==="fulfilled")data.set(k,res[i].value);});
 const failed=keys.filter(k=>!data.has(k)),n=[...data.values()].reduce((v,d)=>v+d.observationCount,0);
 $("status").textContent=data.size?fmt(n)+" observed completion counts · "+data.size+" countries"+(failed.length?" · Unavailable: "+failed.map(k=>config[k].name).join(", "):""):"Completion statistics unavailable. No substitute observations displayed.";
 if(!data.size){$("latest").textContent="Unavailable";$("change").textContent="Unavailable";return;}
 options($("country"),[...data.keys()].map(k=>[k,config[k].name]),"NO");$("range").disabled=false;geos();
})();
})();
