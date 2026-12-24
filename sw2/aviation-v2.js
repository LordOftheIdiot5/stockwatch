import {drawer,lineChart} from "./common-v2.js";
drawer();
const chart=document.getElementById("av-fuel-chart"), status=document.getElementById("av-fuel-status"), controls=document.getElementById("av-range"), body=document.querySelector("#fuel tbody"), summary=document.getElementById("av-fuel-summary");
const monthIndex=p=>Number(p.slice(0,4))*12+Number(p.slice(5,7))-1;
function valid(series){
  if(!series||series.id!=="EER_EPJK_PF4_RGC_DPG"||series.unit!=="USD per US gallon"||series.frequency!=="monthly"||series.region!=="US Gulf Coast"||!Array.isArray(series.observations)||series.observations.length<120)return false;
  const rows=series.observations;
  return rows.every((r,i)=>r&&typeof r.period==="string"&&/^\d{4}-(0[1-9]|1[0-2])$/.test(r.period)&&typeof r.value==="number"&&Number.isFinite(r.value)&&r.value>0&&(!i||monthIndex(r.period)===monthIndex(rows[i-1].period)+1));
}
function render(rows,range){
  const selected=range==="all"?rows:rows.slice(-Number(range));
  const last=rows.at(-1),prior=rows.find(r=>monthIndex(r.period)===monthIndex(last.period)-1),year=rows.find(r=>monthIndex(r.period)===monthIndex(last.period)-12);
  const change=r=>r&&r.value>0?((last.value/r.value-1)*100>=0?"+":"")+((last.value/r.value-1)*100).toFixed(1)+"%":"Unavailable";
  const put=(id,t)=>{document.getElementById(id).textContent=t;};
  put("av-latest","$"+last.value.toFixed(3));put("av-latest-date",last.period+" · USD per US gallon");
  put("av-mom",change(prior));put("av-yoy",change(year));
  put("av-average","$"+(selected.reduce((n,r)=>n+r.value,0)/selected.length).toFixed(3));
  document.getElementById("av-fuel-insights").hidden=false;

  lineChart(chart,selected.map(r=>({date:r.period,value:r.value})),{unit:"USD/US gal",label:"US Gulf Coast jet fuel spot price"});
  const fragment=document.createDocumentFragment();
  for(const r of selected){
    const tr=document.createElement("tr"),th=document.createElement("th"),td=document.createElement("td");
    th.scope="row";th.textContent=r.period;td.textContent=r.value.toFixed(3);tr.append(th,td);fragment.append(tr);
  }
  body.replaceChildren(fragment);
  summary.textContent=selected.length+" monthly observations";
  status.textContent=selected[0].period+" to "+selected.at(-1).period+" · "+selected.length+" observations · monthly, not live";
  controls.querySelectorAll("button").forEach(b=>b.setAttribute("aria-pressed",String(b.dataset.months===range)));
}
async function initialize(){
  try{
    const response=await fetch("data/aviation-av01.json",{cache:"no-cache"});
    if(!response.ok)throw Error("Snapshot unavailable");
    const data=await response.json(), series=data.series?.find(s=>s.id==="EER_EPJK_PF4_RGC_DPG");
    if(!valid(series))throw Error("Invalid monthly history");
    const fallback=[...body.rows].map(tr=>({period:tr.cells[0].textContent,value:Number(tr.cells[1].textContent)}));
    const tail=series.observations.slice(-fallback.length);
    if(JSON.stringify(tail)!==JSON.stringify(fallback))throw Error("Embedded and archived observations disagree");
    render(series.observations,"23");
    controls.hidden=false;
    controls.addEventListener("click",event=>{
      const b=event.target.closest("button[data-months]");
      if(b&&controls.contains(b))render(series.observations,b.dataset.months);
    });
  }catch{
    status.textContent="Extended history unavailable or inconsistent. Retaining the embedded dated 23-observation snapshot.";
  }
}
initialize();
