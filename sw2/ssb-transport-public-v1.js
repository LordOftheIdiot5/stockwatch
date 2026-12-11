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
function label(k){return k.map(x=>String(x??"not applicable").replaceAll("_"," ")).join(" · ");}
function link(parent,url,t){const u=new URL(url);if(u.protocol!=="https:"||u.username||u.password)throw Error();const a=make("a",t);a.href=u.href;a.rel="noopener noreferrer";a.target="_blank";parent.append(a);}
async function main(){
 try{
  const res=await fetch("data/ssb-transport-public-v1.json",{cache:"no-cache"});if(!res.ok)throw Error();const d=await res.json(),g=validate(d),sel=$("ssb-series"),range=$("ssb-range");
  const keys=[...g.keys()].sort((a,b)=>g.get(b).length-g.get(a).length||a.localeCompare(b));
  for(const k of keys){const o=make("option",label(JSON.parse(k)));o.value=k;sel.append(o);}
  function draw(){
   const all=[...g.get(sel.value)].sort((a,b)=>a.period.localeCompare(b.period)),latest=all.at(-1),rows=range.value==="all"?all:all.filter(r=>+r.period.slice(0,4)>=+latest.period.slice(0,4)-Number(range.value)+1);
   const source=d.sources[latest.source],chart=$("ssb-chart"),body=$("ssb-rows"),provenance=$("ssb-source");chart.replaceChildren();body.replaceChildren();provenance.replaceChildren();
   $("ssb-selected").textContent=rows.length+" observations · latest retained "+latest.period+": "+fmt(latest.value)+" "+latest.unit.replaceAll("_"," ");
   const unique=new Set(rows.map(r=>r.period)).size===rows.length,contiguous=rows.every((r,i)=>!i||periodIndex(r.period)===periodIndex(rows[i-1].period)+1);
   if(unique&&contiguous&&rows.length>=2)lineChart(chart,rows.map(r=>({date:r.period,value:r.value})),{unit:latest.unit.replaceAll("_"," "),label:latest.metric.replaceAll("_"," ")});
   else chart.append(make("p","Continuous historical chart unavailable for this selection; retained observations are listed below."));
   for(const r of rows){const tr=make("tr");for(const v of [r.period,fmt(r.value),r.unit.replaceAll("_"," ")])tr.append(make("td",v));body.append(tr);}
   provenance.append(make("p",source.attribution+" · "+source.locator+" · Published "+source.published+" · Retrieved "+source.retrievedOn+" · "+source.transformation));
   link(provenance,source.url,"Official SSB source");provenance.append(document.createTextNode(" · "));link(provenance,source.licenseUrl,source.license);
  }
  sel.addEventListener("change",draw);range.addEventListener("change",draw);draw();
  $("ssb-total").textContent=String(d.observations.length);$("ssb-status").textContent=d.observations.length+" official observations · "+g.size+" separate series · snapshot "+d.asOf;
  $("ssb-controls").hidden=false;$("ssb-detail").hidden=false;
 }catch{
  $("ssb-total").textContent="Unavailable";$("ssb-status").textContent="Official transport statistics unavailable."; $("ssb-controls").hidden=true;$("ssb-detail").hidden=true;
 }
}
main();
