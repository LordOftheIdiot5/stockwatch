/* H116 — source-defined housing-loan rate history, no inferred rates. */
(()=>{
"use strict";
const $=id=>document.getElementById(id);
if(!$("mort-data-series"))return;
const node=(tag,text)=>{const e=document.createElement(tag);if(text!=null)e.textContent=text;return e};
const svg=(tag,attrs,text)=>{const e=document.createElementNS("http://www.w3.org/2000/svg",tag);for(const [k,v] of Object.entries(attrs))e.setAttribute(k,String(v));if(text!=null)e.textContent=text;return e};
const nations={AT:"Austria",BE:"Belgium",CY:"Cyprus",DE:"Germany",EE:"Estonia",ES:"Spain",FI:"Finland",FR:"France",GR:"Greece",HR:"Croatia",IE:"Ireland",IT:"Italy",LT:"Lithuania",LU:"Luxembourg",LV:"Latvia",MT:"Malta",NL:"Netherlands",PT:"Portugal",SI:"Slovenia",SK:"Slovakia",U2:"Euro area (aggregate)"};
const loans=["Credit lines, secured on dwellings","Loans secured on dwellings in total","Repayment loans secured on dwellings"];
const configs=[
 {id:"ECB",path:"data/housing-mortgage-h113.json",name:"ECB MFI interest rate statistics (MIR)",sha:"6e10df6620da8fe82ea13156426d9a9b19435bd71fc902900f7aee49ccf00eb9",count:3994,groups:21,currency:"EUR",url:"https://data.ecb.europa.eu/data/datasets/MIR",scope:"New household housing loans in euro, all fixation periods; annualised agreed rate/narrowly defined effective rate, not APRC."},
 {id:"NO",path:"data/housing-mortgage-h114.json",name:"Statistics Norway StatBank 10729",sha:"b4db83f381480b3f633f347afe65b8896bc00e08b2487226e48a8472f37007bf",count:465,groups:3,currency:"NOK",url:"https://www.ssb.no/en/statbank/table/10729",scope:"Sample of banks and mortgage companies; new loans to households secured on dwellings. Loan categories remain separate."}
];
const month=p=>Number(p.slice(0,4))*12+Number(p.slice(-2))-1;
const fmt=v=>v.toLocaleString("en-GB",{minimumFractionDigits:2,maximumFractionDigits:2});
const signed=v=>(v>0?"+":"")+fmt(v);
const money=(v,c)=>new Intl.NumberFormat("en-GB",{style:"currency",currency:c,maximumFractionDigits:0}).format(v);
const payment=(r)=>{const i=r/1200;return i===0?100000/300:100000*i/(1-(1+i)**-300)};
const validate=(d,c)=>{
 if(d.schemaVersion!==1||d.source!==c.name||d.sourceSha256!==c.sha||d.observationCount!==c.count||d.retrievedAt!=="2026-12-05"||!Array.isArray(d.groups)||d.groups.length!==c.groups)throw Error("receipt");
 if(c.id==="ECB"?(d.unit!=="percent per annum"||d.missingCells!==225||d.terms!=="https://www.ecb.europa.eu/services/using-our-site/disclaimer/html/index.en.html"):(d.license!=="CC BY 4.0"||d.missingCells!==0||d.metadataSha256!=="0a9dd803a7832a578b302c93f665ae4c33e7e105669378e0ccfd7e143a28b4ae"))throw Error("source scope");
 const keys=new Set(),out=[];
 let total=0;
 for(const [key,raw] of d.groups){
  let k,label;
  if(c.id==="ECB"){k=key;if(typeof k!=="string"||!Object.hasOwn(nations,k))throw Error("area");label=nations[k];}
  else{if(!Array.isArray(key)||key.length!==3||key[0]!=="Households"||key[2]!=="Interest rates on new loans"||!loans.includes(key[1]))throw Error("loan");k=String(loans.indexOf(key[1]));label="Norway · "+key[1];}
  if(keys.has(k)||!Array.isArray(raw)||!raw.length||raw.length>(c.id==="ECB"?202:155))throw Error("series");keys.add(k);
  let prev=-1;const rows=[];
  for(const [p,v,flag] of raw){
   if(typeof p!=="string"||!(c.id==="ECB"?/^20\d\d-(0[1-9]|1[0-2])$/:/^20\d\dM(0[1-9]|1[0-2])$/).test(p)||typeof v!=="number"||!Number.isFinite(v)||v< -5||v>40||typeof flag!=="string")throw Error("observation");
   const date=p.replace("M","-"),m=month(date);
   if(m<=prev||date<(c.id==="ECB"?"2010-01":"2013-12")||date>"2026-10")throw Error("period");prev=m;rows.push({date,m,value:v,flag});total++;
  }
  out.push({id:c.id+":"+k,label,c,rows});
 }
 if(total!==c.count||keys.size!==c.groups)throw Error("count");
 return out;
};
let all=[],current=null;
const select=$("mort-data-series"),range=$("mort-data-range"),chart=$("mort-data-chart"),table=$("mort-data-rows");
function render(){
 current=all.find(s=>s.id===select.value)||null;if(!current)return;
 const s=current,end=s.rows.at(-1),earlier=s.rows.find(r=>r.m===end.m-60);
 const rows=range.value==="max"?s.rows:s.rows.filter(r=>r.m>=end.m-12*Number(range.value));
 $("mort-data-latest").textContent=fmt(end.value)+"%";
 $("mort-data-date").textContent=end.date+(end.flag?" · source flag "+end.flag:"");
 $("mort-data-change").textContent=earlier?signed(end.value-earlier.value)+" pp":"Unavailable";
 $("mort-data-change-date").textContent=earlier?earlier.date+" → "+end.date:"Exact matching month missing";
 $("mort-data-payment").textContent=money(payment(end.value),s.c.currency)+"/month";
 $("mort-data-payment-note").textContent="Per 100,000 "+s.c.currency+" borrowed · 25 years · "+end.date+(earlier?" · "+money(payment(earlier.value),s.c.currency)+"/month in "+earlier.date:"");
 $("mort-data-scope").textContent=s.c.scope+" Observations are national or euro-area aggregate, not city or individual loan offers.";
 $("mort-data-source").replaceChildren(node("span",s.c.name+" · retrieved 2026-12-05 · "),Object.assign(node("a","Original source ↗"),{href:s.c.url}),node("span"," · "),Object.assign(node("a","Reuse terms ↗"),{href:s.c.id==="ECB"?"https://www.ecb.europa.eu/services/using-our-site/disclaimer/html/index.en.html":"https://creativecommons.org/licenses/by/4.0/"}));
 $("mort-data-period").textContent=rows[0].date+" to "+end.date+" · "+rows.length+" monthly observations · "+(end.m-rows[0].m+1-rows.length)+" missing months within shown interval. Lines break at gaps.";
 const low=Math.min(0,...rows.map(r=>r.value)),high=Math.max(1,...rows.map(r=>r.value)),max=Math.ceil(high),min=Math.floor(low);
 const x=m=>54+560*(m-rows[0].m)/Math.max(1,end.m-rows[0].m),y=v=>214-190*(v-min)/(max-min||1);
 chart.replaceChildren();chart.setAttribute("aria-label",s.label+" housing loan rates, "+rows[0].date+" to "+end.date);
 for(let i=0;i<=4;i++){const v=min+(max-min)*i/4;chart.append(svg("line",{x1:54,x2:614,y1:y(v),y2:y(v),class:"h116-grid"}),svg("text",{x:45,y:y(v)+4,"text-anchor":"end",class:"h116-axis"},v.toFixed(1)+"%"));}
 const ticks=[rows[0].m,Math.round((rows[0].m+end.m)/2),end.m];for(let i=0;i<ticks.length;i++){const m=ticks[i];chart.append(svg("text",{x:x(m),y:240,"text-anchor":i===0?"start":i===2?"end":"middle",class:"h116-axis"},Math.floor(m/12)+"-"+String(m%12+1).padStart(2,"0")));}
 let path="",prev=-10;
 for(const r of rows){path+=(r.m===prev+1?"L":"M")+x(r.m).toFixed(2)+" "+y(r.value).toFixed(2)+" ";prev=r.m;}
 chart.append(svg("path",{d:path,fill:"none",class:"h116-rate-line"}));
 for(const r of rows){const dot=svg("circle",{cx:x(r.m),cy:y(r.value),r:rows.length>100?1.5:2.5,class:"h116-rate-point"});dot.append(svg("title",{},r.date+" · "+fmt(r.value)+"%"+(r.flag?" · "+r.flag:"")));chart.append(dot);}
 table.replaceChildren(...rows.slice().reverse().map(r=>{const tr=node("tr");for(const v of [r.date,fmt(r.value)+"%",r.flag||"Not supplied"])tr.append(node("td",v));return tr;}));
 $("mort-data-apply").disabled=false;
}
select.addEventListener("change",render);range.addEventListener("change",render);
$("mort-data-apply").addEventListener("click",()=>{
 if(!current)return;const s=current,end=s.rows.at(-1),currency=$("mort-currency");
 if(currency.value!==s.c.currency){currency.value=s.c.currency;currency.dispatchEvent(new Event("change"));}
 $("mort-rate").value=String(end.value);$("mort-rate").dispatchEvent(new Event("input"));
 $("mort-scenario-source").textContent="Scenario assumption from "+s.label+" · "+end.date+" · "+fmt(end.value)+"%. Not an individual mortgage quote.";
 $("mort-price").focus({preventScroll:true});$("mort-price").scrollIntoView({block:"center",behavior:"instant"});
});
(async()=>{
 const results=await Promise.allSettled(configs.map(async c=>{const response=await fetch(c.path,{credentials:"same-origin",cache:"no-cache",signal:AbortSignal.timeout(12000)});if(!response.ok)throw Error("HTTP");return validate(await response.json(),c);}));
 all=results.flatMap(r=>r.status==="fulfilled"?r.value:[]);
 const failed=configs.filter((_,i)=>results[i].status!=="fulfilled");
 $("mort-data-status").textContent=all.length?all.reduce((n,s)=>n+s.rows.length,0).toLocaleString("en-GB")+" verified observations · "+all.length+" source series"+(failed.length?" · Unavailable: "+failed.map(c=>c.name).join("; "):""):"Mortgage history unavailable. Original source links below; no substitute rates displayed.";
 if(!all.length)return;
 for(const s of all){const o=node("option",s.label);o.value=s.id;select.append(o);}
 select.value=all.some(s=>s.id==="NO:2")?"NO:2":all.some(s=>s.id==="ECB:FI")?"ECB:FI":all[0].id;
 select.disabled=false;range.disabled=false;render();
})();
})();
