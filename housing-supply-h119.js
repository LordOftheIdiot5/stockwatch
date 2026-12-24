/* H119: national source-defined rent and supply indices, not city rent or completions. */
(()=>{
"use strict";
const $=id=>document.getElementById(id);
if(!$("h119-series"))return;
const el=(tag,text)=>{const n=document.createElement(tag);if(text!=null)n.textContent=text;return n};
const svg=(tag,attrs,text)=>{const n=document.createElementNS("http://www.w3.org/2000/svg",tag);for(const [k,v] of Object.entries(attrs))n.setAttribute(k,String(v));if(text!=null)n.textContent=text;return n};
const countries={AT:"Austria",BE:"Belgium",BG:"Bulgaria",CH:"Switzerland",CY:"Cyprus",CZ:"Czechia",DE:"Germany",DK:"Denmark",EE:"Estonia",EL:"Greece",ES:"Spain",FI:"Finland",FR:"France",HR:"Croatia",HU:"Hungary",IE:"Ireland",IS:"Iceland",IT:"Italy",LI:"Liechtenstein",LT:"Lithuania",LU:"Luxembourg",LV:"Latvia",MT:"Malta",NL:"Netherlands",NO:"Norway",PL:"Poland",PT:"Portugal",RO:"Romania",SE:"Sweden",SI:"Slovenia",SK:"Slovakia"};
const hash=/^[0-9a-f]{64}$/,isDate=s=>typeof s==="string"&&/^20\d\d-\d\d-\d\dT/.test(s)&&Number.isFinite(Date.parse(s));
const receipt=d=>hash.test(d.sourceSha256)&&hash.test(d.normalizedSha256)&&isDate(d.retrievedAt);
// The files are renewed once a month (scripts/housing_refresh.py). After 45 days without a renewal the page says so.
const renewed=d=>{const days=Math.floor((Date.now()-Date.parse(d.retrievedAt))/86400000),on=new Date(d.retrievedAt).toLocaleDateString("en-GB",{day:"numeric",month:"long",year:"numeric",timeZone:"UTC"});return days>45?"Out of date: last renewed "+on+".":"Last renewed "+on+"."};
const configs=[
 {id:"rents",title:"Rental payments",dataset:"prc_hicp_minr",groups:28,frequency:12,basis:"2025 = 100",scope:"HICP actual rental payments for housing. National price index, not asking rents or an amount in currency."},
 {id:"permits",title:"Building permits",dataset:"sts_cobp_q",groups:26,frequency:4,basis:"2021 = 100",scope:"Residential building permits for dwellings, excluding community residences, unadjusted. National index, not counts, starts or completions."}
];
const period=(p,c)=>Number(p.slice(0,4))*c.frequency+Number(p.slice(c.frequency===12?5:6))-1;
const fmt=v=>v.toLocaleString("en-GB",{maximumFractionDigits:2});
const signed=v=>(v>0?"+":"")+fmt(v)+"%";
function validate(d,c){
 if(d.schemaVersion!==1||d.source!=="Eurostat"||d.dataset!==c.dataset||d.publication!=="public_statistical_projection"||!receipt(d)||!Array.isArray(d.series)||d.series.length<c.groups||d.sourceDataBrowser!=="https://ec.europa.eu/eurostat/databrowser/view/"+c.dataset+"/default/table?lang=en")throw Error("receipt");
 const seen=new Set(),out=[];let total=0;
 for(const s of d.series){
  if(!Object.hasOwn(countries,s.geo)||seen.has(s.geo)||!Array.isArray(s.observations)||!s.observations.length)throw Error("geography");
  seen.add(s.geo);let prev=-1;
  const rows=s.observations.map(r=>{
   if(!Array.isArray(r)||r.length!==3)throw Error("observation shape");
   const [date,value,flag]=r;
   if(typeof date!=="string"||!(c.frequency===12?/^20\d\d-(0[1-9]|1[0-2])$/:/^20\d\d-Q[1-4]$/).test(date)||date<"2010"||Number(date.slice(0,4))>Number(d.retrievedAt.slice(0,4))||typeof value!=="number"||!Number.isFinite(value)||value<0||(c.frequency===12&&value===0)||typeof flag!=="string")throw Error("observation");
   const t=period(date,c);if(t<=prev)throw Error("order");prev=t;total++;return {date,t,value,flag};
  });
  out.push({id:c.id+":"+s.geo,c,geo:s.geo,rows,renewed:renewed(d),accessed:d.retrievedAt.slice(0,10)});
 }
 if(total!==d.observationCount)throw Error("count");
 return out;
}
let all=[];
const type=$("h119-type"),series=$("h119-series"),range=$("h119-range"),chart=$("h119-chart"),rowsEl=$("h119-rows");
function render(){
 const s=all.find(s=>s.id===series.value);if(!s)return;
 const {c}=s,end=s.rows.at(-1),start=s.rows[0];
 const rows=range.value==="max"?s.rows:s.rows.filter(r=>r.t>=end.t-c.frequency*Number(range.value));
 const change=years=>{const old=s.rows.find(r=>r.t===end.t-years*c.frequency);return old&&old.value>0?signed((end.value/old.value-1)*100):"Unavailable"};
 $("h119-latest").textContent=fmt(end.value);$("h119-date").textContent=end.date+" · "+c.basis+(end.flag?" · "+end.flag:"");
 $("h119-yoy").textContent=change(1);$("h119-five").textContent=change(5);
 $("h119-scope").textContent=c.scope+" Changes compare the exact matching month or quarter; a missing comparison stays unavailable.";
 $("h119-period").textContent=rows[0].date+" – "+end.date+" · "+rows.length+" observations · "+(end.t-rows[0].t+1-rows.length)+" missing periods within displayed interval.";
 $("h119-source").replaceChildren(el("strong",s.renewed+" "),el("span","Source: Eurostat, "),Object.assign(el("a",c.dataset),{href:"https://ec.europa.eu/eurostat/databrowser/view/"+c.dataset+"/default/table?lang=en"}),el("span",", accessed "+s.accessed+". Selected national series normalized by Nordl; Eurostat is not responsible for this adaptation. "),Object.assign(el("a","Reuse policy"),{href:"https://ec.europa.eu/eurostat/help/copyright-notice"}));
 const low=Math.min(...rows.map(r=>r.value)),high=Math.max(...rows.map(r=>r.value)),pad=Math.max(1,(high-low)*.08),min=Math.max(0,low-pad),max=high+pad;
 const x=t=>60+550*(t-rows[0].t)/Math.max(1,end.t-rows[0].t),y=v=>216-188*(v-min)/(max-min||1);
 chart.replaceChildren();chart.setAttribute("aria-label",countries[s.geo]+" "+c.title+" index, "+rows[0].date+" to "+end.date);
 for(let i=0;i<=4;i++){const v=min+(max-min)*i/4;chart.append(svg("line",{x1:60,x2:610,y1:y(v),y2:y(v),class:"h116-grid"}),svg("text",{x:51,y:y(v)+4,"text-anchor":"end",class:"h116-axis"},fmt(v)));}
 for(const [r,anchor] of [[rows[0],"start"],[rows[Math.floor(rows.length/2)],"middle"],[end,"end"]])chart.append(svg("text",{x:x(r.t),y:240,"text-anchor":anchor,class:"h116-axis"},r.date));
 let d="",prev=-10;
 for(const r of rows){d+=(r.t===prev+1?"L":"M")+x(r.t).toFixed(2)+" "+y(r.value).toFixed(2)+" ";prev=r.t;}
 chart.append(svg("path",{d,fill:"none",class:"h116-rate-line"}));
 for(const r of rows){const dot=svg("circle",{cx:x(r.t),cy:y(r.value),r:rows.length>100?1.5:2.5,class:"h116-rate-point"});dot.append(svg("title",{},r.date+" · "+fmt(r.value)+(r.flag?" · "+r.flag:"")));chart.append(dot);}
 rowsEl.replaceChildren(...rows.slice().reverse().map(r=>{const tr=el("tr");for(const v of [r.date,fmt(r.value),r.flag||"Not supplied"])tr.append(el("td",v));return tr;}));
}
function selectType(){
 const old=series.value.split(":")[1]||"NO";
 const options=all.filter(s=>s.c.id===type.value).sort((a,b)=>countries[a.geo].localeCompare(countries[b.geo]));
 series.replaceChildren(...options.map(s=>Object.assign(el("option",countries[s.geo]),{value:s.id})));
 if(options.some(s=>s.geo===old))series.value=type.value+":"+old;
 else if(options.some(s=>s.geo==="FI"))series.value=type.value+":FI";
 series.disabled=!options.length;range.disabled=!options.length;render();
}
type.addEventListener("change",selectType);series.addEventListener("change",render);range.addEventListener("change",render);
(async()=>{
 const results=await Promise.allSettled(configs.map(async c=>{const r=await fetch("data/housing-"+c.id+"-h119.json",{credentials:"same-origin",cache:"no-cache",signal:AbortSignal.timeout(12000)});if(!r.ok)throw Error("HTTP");return validate(await r.json(),c);}));
 all=results.flatMap(r=>r.status==="fulfilled"?r.value:[]);
 const failed=configs.filter((_,i)=>results[i].status!=="fulfilled");
 $("h119-status").textContent=all.length?fmt(all.reduce((n,s)=>n+s.rows.length,0))+" observed index values · "+all.length+" national source series"+(failed.length?" · Unavailable: "+failed.map(c=>c.title).join(", "):""):"Rental and permit histories unavailable. No substitute observations displayed.";
 if(!all.length)return;
 type.replaceChildren(...configs.filter(c=>all.some(s=>s.c.id===c.id)).map(c=>Object.assign(el("option",c.title+" · "+c.basis),{value:c.id})));
 type.disabled=false;selectType();
})();
})();
