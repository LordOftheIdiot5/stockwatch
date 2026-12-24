/* H122: national household income and housing cost pressure, independent of city prices. */
(()=>{
"use strict";
const $=id=>document.getElementById(id);
if(!$("h122-country"))return;
const el=(tag,text)=>{const n=document.createElement(tag);if(text!=null)n.textContent=text;return n};
const svg=(tag,attrs,text)=>{const n=document.createElementNS("http://www.w3.org/2000/svg",tag);for(const [k,v] of Object.entries(attrs))n.setAttribute(k,String(v));if(text!=null)n.textContent=text;return n};
const countries={AT:"Austria",BE:"Belgium",BG:"Bulgaria",CH:"Switzerland",CY:"Cyprus",CZ:"Czechia",DE:"Germany",DK:"Denmark",EE:"Estonia",EL:"Greece",ES:"Spain",FI:"Finland",FR:"France",HR:"Croatia",HU:"Hungary",IE:"Ireland",IS:"Iceland",IT:"Italy",LI:"Liechtenstein",LT:"Lithuania",LU:"Luxembourg",LV:"Latvia",MT:"Malta",NL:"Netherlands",NO:"Norway",PL:"Poland",PT:"Portugal",RO:"Romania",SE:"Sweden",SI:"Slovenia",SK:"Slovakia"};
const hash=/^[0-9a-f]{64}$/,isDate=s=>typeof s==="string"&&/^20\d\d-\d\d-\d\dT/.test(s)&&Number.isFinite(Date.parse(s));
const receipt=d=>hash.test(d.sourceSha256)&&hash.test(d.normalizedSha256)&&isDate(d.retrievedAt);
// The files are renewed once a month (scripts/housing_refresh.py). After 45 days without a renewal the page says so.
const renewed=d=>{const days=Math.floor((Date.now()-Date.parse(d.retrievedAt))/86400000),on=new Date(d.retrievedAt).toLocaleDateString("en-GB",{day:"numeric",month:"long",year:"numeric",timeZone:"UTC"});return days>45?"Out of date: last renewed "+on+".":"Last renewed "+on+"."};
const configs=[
 {id:"income",dataset:"ilc_di03",title:"Median disposable income",unit:"EUR",scope:"Annual median equivalised disposable net income in EUR per equivalised person. Survey year, not gross wages, household total or purchasing-power-adjusted income."},
 {id:"overburden",dataset:"ilc_lvho07a",title:"Housing-cost overburden",unit:"%",scope:"Share of people living in households whose housing costs net of allowances exceed 40% of disposable household income net of allowances. All ages and income groups."}
];
const fmt=(v,c)=>c.id==="income"?new Intl.NumberFormat("en-GB",{style:"currency",currency:"EUR",maximumFractionDigits:0}).format(v):v.toLocaleString("en-GB",{minimumFractionDigits:1,maximumFractionDigits:1})+"%";
const breakFlag=f=>f.toLowerCase().includes("b");
function validate(d,c){
 if(d.schemaVersion!==1||d.source!=="Eurostat"||d.dataset!==c.dataset||d.publication!=="public_statistical_projection"||!receipt(d)||!Array.isArray(d.series)||d.series.length<28||d.sourceDataBrowser!=="https://ec.europa.eu/eurostat/databrowser/view/"+c.dataset+"/default/table?lang=en")throw Error("receipt");
 const out=new Map();let total=0;
 for(const s of d.series){
  if(!Object.hasOwn(countries,s.geo)||out.has(s.geo)||!Array.isArray(s.observations)||!s.observations.length)throw Error("series");
  let prev=0;const rows=s.observations.map(r=>{
   if(!Array.isArray(r)||r.length!==3)throw Error("row shape");
   const [date,value,flag]=r,t=Number(date);
   if(typeof date!=="string"||!/^20\d\d$/.test(date)||t<2010||t>Number(d.retrievedAt.slice(0,4))||t<=prev||typeof value!=="number"||!Number.isFinite(value)||(c.id==="income"?value<=0||value>1000000:value<0||value>100)||typeof flag!=="string")throw Error("observation");
   prev=t;total++;return {date,t,value,flag};
  });out.set(s.geo,rows);
 }
 if(total!==d.observationCount)throw Error("count");
 $("h122-"+c.id+"-renewed").textContent=d.retrievedAt.slice(0,10)+". "+renewed(d);
 return out;
}
const data=new Map(),select=$("h122-country"),range=$("h122-range");
function clear(c){
 for(const suffix of ["latest","date","change","note","period"])$("h122-"+c.id+"-"+suffix).textContent=suffix==="latest"||suffix==="change"?"Unavailable":"";
 $("h122-"+c.id+"-chart").replaceChildren();
 $("h122-"+c.id+"-rows").replaceChildren();
}
function renderSeries(c,rows){
 if(!rows?.length){clear(c);return;}
 const end=rows.at(-1),old=rows.find(r=>r.t===end.t-5);
 const selected=range.value==="max"?rows:rows.filter(r=>r.t>=end.t-Number(range.value));
 const flagged=rows.some(r=>r.t>end.t-5&&r.t<=end.t&&breakFlag(r.flag));
 const change=old&&!flagged?(c.id==="income"?100*(end.value/old.value-1):end.value-old.value):null;
 $("h122-"+c.id+"-latest").textContent=fmt(end.value,c);
 $("h122-"+c.id+"-date").textContent="Survey year "+end.date+(end.flag?" · source flag "+end.flag:"");
 $("h122-"+c.id+"-change").textContent=change===null?"Unavailable":(change>0?"+":"")+change.toFixed(1)+(c.id==="income"?"%":" pp");
 $("h122-"+c.id+"-note").textContent=flagged?"Source-reported break inside comparison interval.":old?old.date+" → "+end.date+(old.flag||end.flag?" · flagged endpoints":""):"Exact five-year reference missing.";
 $("h122-"+c.id+"-period").textContent=selected[0].date+" – "+end.date+" · "+selected.length+" annual observations · "+(end.t-selected[0].t+1-selected.length)+" missing years within interval. Lines break at gaps and source-reported breaks.";
 const chart=$("h122-"+c.id+"-chart"),low=0,high=Math.max(1,...selected.map(r=>r.value))*1.12;
 const x=t=>78+530*(t-selected[0].t)/Math.max(1,end.t-selected[0].t),y=v=>216-188*(v-low)/(high-low);
 chart.replaceChildren();chart.setAttribute("aria-label",countries[select.value]+" "+c.title+" "+selected[0].date+" to "+end.date);
 for(let i=0;i<=4;i++){const v=high*i/4;chart.append(svg("line",{x1:78,x2:608,y1:y(v),y2:y(v),class:"h116-grid"}),svg("text",{x:69,y:y(v)+4,"text-anchor":"end",class:"h116-axis"},fmt(v,c)));}
 for(const [r,a] of [[selected[0],"start"],[selected[Math.floor(selected.length/2)],"middle"],[end,"end"]])chart.append(svg("text",{x:x(r.t),y:240,"text-anchor":a,class:"h116-axis"},r.date));
 let path="",prev=-10;
 for(const r of selected){path+=(r.t===prev+1&&!breakFlag(r.flag)?"L":"M")+x(r.t).toFixed(2)+" "+y(r.value).toFixed(2)+" ";prev=r.t;}
 chart.append(svg("path",{d:path,fill:"none",class:"h116-rate-line"}));
 for(const r of selected){const dot=svg("circle",{cx:x(r.t),cy:y(r.value),r:3,class:"h116-rate-point"});dot.append(svg("title",{},r.date+" · "+fmt(r.value,c)+(r.flag?" · "+r.flag:"")));chart.append(dot);}
 $("h122-"+c.id+"-rows").replaceChildren(...selected.slice().reverse().map(r=>{const tr=el("tr");for(const v of [r.date,fmt(r.value,c),r.flag||"Not supplied"])tr.append(el("td",v));return tr;}));
}
function render(){
 const geo=select.value;
 for(const c of configs)renderSeries(c,data.get(c.id)?.get(geo));
 const income=data.get("income")?.get(geo),burden=data.get("overburden")?.get(geo);
 const same=income&&burden?income.filter(r=>burden.some(b=>b.t===r.t)).at(-1):null;
 if(!same){$("h122-aligned").textContent="No matching survey year available across both measures.";return;}
 const other=burden.find(r=>r.t===same.t);
 $("h122-aligned").textContent="Latest shared survey year "+same.date+": "+fmt(same.value,configs[0])+" median equivalised disposable income; "+fmt(other.value,configs[1])+" housing-cost overburden"+(same.flag||other.flag?" · source flags "+[same.flag,other.flag].filter(Boolean).join(", "):"")+". Separate indicators; no household-level ratio or buyer-market classification inferred.";
}
select.addEventListener("change",render);range.addEventListener("change",render);
(async()=>{
 const results=await Promise.allSettled(configs.map(async c=>{const r=await fetch("data/housing-"+c.id+"-h122.json",{credentials:"same-origin",cache:"no-cache",signal:AbortSignal.timeout(12000)});if(!r.ok)throw Error("HTTP");return validate(await r.json(),c);}));
 configs.forEach((c,i)=>{if(results[i].status==="fulfilled")data.set(c.id,results[i].value);});
 const failed=configs.filter(c=>!data.has(c.id)),geos=new Set();let total=0;
 for(const m of data.values())for(const [geo,rows] of m){geos.add(geo);total+=rows.length;}
 $("h122-status").textContent=geos.size?total.toLocaleString("en-GB")+" observed annual values · "+geos.size+" countries"+(failed.length?" · Unavailable: "+failed.map(c=>c.title).join(", "):""):"Household statistics unavailable. No substitute observations displayed.";
 if(!geos.size){for(const c of configs)clear(c);return;}
 select.replaceChildren(...[...geos].sort((a,b)=>countries[a].localeCompare(countries[b])).map(g=>Object.assign(el("option",countries[g]),{value:g})));
 if(geos.has("NO"))select.value="NO";
 select.disabled=false;range.disabled=false;render();
})();
})();
