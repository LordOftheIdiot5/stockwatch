(()=>{"use strict";
const $=id=>document.getElementById(id),root=$("n99-radar");if(!root)return;
const node=(tag,t)=>{const e=document.createElement(tag);if(t!==undefined)e.textContent=t;return e};
const a=(title,url)=>{const e=node("a",title);e.href=url;return e};
const areas=[
["energy","Energy & electrification",["Grid & energy","Energy producers","Energy services","Energy & grid infrastructure"],"https://energy.nordl.dev/","Power demand, oil and gas prices, generation, equipment orders","Issuer volumes, hedges, margins and investment returns"],
["tech","Technology & AI",["Tech & space","Technology & software"],"stocks.html","Technology investment, chips, cloud and industrial demand","Segment revenue, customer concentration, capex and utilization"],
["industry","Industrial manufacturing",["Industry & defence","Industrial investments","Automotive","Environmental services","Business services"],"stocks.html","Industrial production, equipment demand and input costs","Orders, backlog, capacity, cash conversion and business mix"],
["materials","Materials & mining",["Mining & minerals","Materials"],"materials.html","Mineral production, capacity, energy and commodity markets","Verified asset ownership, realized prices, costs and reserves"],
["property","Real estate & construction",["Property","Construction"],"real-estate.html","Housing prices, transactions and affordability","Issuer geography, rental cash flows, debt maturities and development costs"],
["shipping","Shipping & logistics",["Shipping & offshore","Transport & logistics","Aviation"],"shipping.html","Freight, fleet, ports and operating costs","Vessel-level economics, charter coverage and cargo demand"],
["finance","Financial services",["Banks & insurance"],"stocks.html","Interest rates, credit, employment and financial conditions","Capital, credit losses, underwriting and book value"],
["health","Healthcare",["Pharma & medtech","Healthcare services"],"stocks.html","Healthcare demand and company disclosures","Pipeline, approvals, reimbursement, patent expiry and product sales"],
["consumer","Consumer businesses",["Luxury","Retail","Consumer staples","Consumer durables","Consumer discretionary","Media & entertainment"],"stocks.html","Retail demand, inflation, income and confidence","Volume, price/mix, inventories and brand economics"],
["defence","Defence & aerospace",[],"stocks.html","Public procurement and disclosed contracts","Contract funding, delivery schedules, capacity and segment exposure"],
["telecom","Telecommunications & utilities",["Telecommunications"],"https://energy.nordl.dev/","Networks, regulated infrastructure and electricity","Subscribers, churn, tariffs, regulated returns, capex and debt"],
["food","Agriculture & food",["Aquaculture","Food & agriculture"],"commodities.html","Food, fertilizer, harvests and transport","Biological risks, yield, input costs and realized prices"],
["other","Mixed / unclassified",[],"directory.html","Business classification needs review","Verified business segments and issuer identity"]];
const overrides={"ASML.AS":"tech","AIR.PA":"defence","AKRBP.OL":"energy","EMBRAC-B.ST":"consumer","IFX.DE":"tech","SAP.DE":"tech","SAND.ST":"industry","SUBC.OL":"shipping","VOLV-B.ST":"industry","YAR.OL":"food","SAAB-B.ST":"defence","ref:XOSL:KOG":"defence","ref:XETR:RHM":"defence","ref:XOSL:KMAR":"shipping","XNYS:LMT":"defence","XNYS:RTX":"defence","XNYS:NOC":"defence","XNYS:GE":"defence","XNYS:DE":"food","XNYS:NEE":"telecom","XNYS:VST":"telecom","XNAS:CEG":"telecom","grid:XNYS:CLF":"materials"};
const areaFor=r=>overrides[r.id]||areas.find(x=>x[2].includes(r.sector))?.[0]||"other";
const validUrl=s=>{try{return new URL(s).protocol==="https:"}catch{return false}};
const fmt=(n)=>new Intl.NumberFormat("en-GB",{maximumFractionDigits:2}).format(n);
async function load(path){const r=await fetch("data/"+path,{credentials:"same-origin",cache:"no-cache"});if(!r.ok)throw Error(path);return r.json()}
function setup(base,grid,us,sec,fund,ops,drivers,gridFinancial,gridUpdates){
 if(base.schemaVersion!==1||grid.schemaVersion!==1||us.schemaVersion!==1||!Array.isArray(base.records)||!Array.isArray(grid.records)||!Array.isArray(us.records))throw Error("inventory schema");
 const inventory=new Map();for(const [source,records] of [["Baseline",base.records],["Grid expansion",grid.records],["US reference",us.records]])for(const r of records){if(typeof r.id!=="string"||!r.id||typeof r.name!=="string")throw Error("identity");if(!inventory.has(r.id))inventory.set(r.id,{...r,source,area:areaFor(r)});}
 if(inventory.size>2000)throw Error("inventory bound");
 const secIndex=new Map();if(sec?.schemaVersion===1)for(const [cik,v] of Object.entries(sec.issuers||{}))if(/^\d{10}$/.test(cik)&&v.status==="ok"&&v.records>0)for(const id of v.listingIds||[]){if(secIndex.has(id)&&secIndex.get(id)?.cik!==cik)secIndex.set(id,null);else if(!secIndex.has(id))secIndex.set(id,{...v,cik});}
 const operating=new Map((ops?.companies||[]).map(x=>[x.ticker,x]));
 const gridFacts=new Map([...(gridFinancial?.rows||[]),...(gridUpdates?.additionalFinancials||[])].map(x=>[x.listingId,x]));
 const rows=[...inventory.values()].map(r=>({...r,sec:secIndex.get(r.id),fund:fund?.companies?.[r.id],op:operating.get(r.id),profile:drivers?.profiles?.[r.id],gf:gridFacts.get(r.id)}));
 const evidence=r=>Boolean(r.fund||r.op||r.profile||r.gf||r.sec);
 const metrics=r=>Boolean(r.fund||r.op||r.profile||r.gf);
 const name=key=>areas.find(x=>x[0]===key)?.[1]||key;
 const byArea=new Map(areas.map(x=>[x[0],rows.filter(r=>r.area===x[0])]));
 const area=$("n99-area"),stage=$("n99-stage"),query=$("n99-query");
 area.replaceChildren(new Option("All business areas","all"),...areas.map(x=>new Option(x[1]+" ("+byArea.get(x[0]).length+")",x[0])));
 for(const x of areas){const group=byArea.get(x[0]),card=node("article");card.append(node("h3",x[1]),node("p",group.length+" references · "+group.filter(evidence).length+" with issuer evidence"),node("small","Research context: "+x[4]),node("p","Missing / to verify: "+x[5]),a("Research workspace ↗",x[3]));const button=node("button","Explore "+x[1]);button.type="button";button.addEventListener("click",()=>{area.value=x[0];stage.value="all";draw();$("n99-query").focus()});card.append(button);$("n99-sectors").append(card)}
 const unavailable=[["SEC facts",sec],["financial snapshots",fund],["operating metrics",ops],["driver profiles",drivers],["grid financials",gridFinancial],["grid updates",gridUpdates]].filter(x=>!x[1]).map(x=>x[0]);
 $("n99-summary").textContent=rows.length+" exact listing references · "+rows.filter(evidence).length+" with issuer evidence · "+rows.filter(metrics).length+" with curated financial / operating / driver evidence · 0 with verified valuation in this module. "+(unavailable.length?"Unavailable inputs: "+unavailable.join(", ")+". ":"")+"Inventory: "+base.records.length+" baseline, "+grid.records.length+" grid expansion, "+us.records.length+" US references (possible issuer/listing aliases; no unique issuer claim).";
 let page=0,filtered=[];const pageSize=12;
 function addMetric(card,label,value,unit,period,url){if(!Number.isFinite(value)||!validUrl(url))return;const p=node("p",label+": "+fmt(value)+" "+unit+" · "+period+" ");p.append(a("Source ↗",url));card.append(p)}
 function card(r){const c=node("article");c.dataset.listingId=r.id;c.append(node("small",name(r.area)+" · "+r.source),node("h3",r.name),node("small",r.id),node("p",metrics(r)?"Curated issuer evidence available":r.sec?"SEC filing facts available; financial review pending":"Research gap · sector context only"));
 if(r.fund&&validUrl(r.fund.sourceUrl)){for(const [k,v] of Object.entries(r.fund.metrics||{}).slice(0,3))addMetric(c,k,v,r.fund.currency||"",r.fund.period||r.fund.asOf,r.fund.sourceUrl);}
 if(r.gf){for(const [k,v,u] of (r.gf.metrics||[]).slice(0,2))addMetric(c,k,v,u,r.gf.period,r.gf.source);c.append(node("small",r.gf.scope||"Reported scope"))}
 const p=r.profile?.drivers?.numbers,m=p?.metric,src=drivers?.sources?.[p?.source];if(m&&src)addMetric(c,m.label,m.value,m.unit,m.periodEnd,src.url);
 if(r.op){for(const s of (r.op.series||[]).slice(0,2)){const o=[...(s.observations||[])].sort((a,b)=>b.periodEnd.localeCompare(a.periodEnd))[0];if(o)addMetric(c,s.label,o.value,s.unit,o.periodEnd,o.sourceUrl)}c.append(node("small",r.op.scope||"Operating metrics"))}
 if(r.sec){c.append(node("p","SEC normalized source records: "+r.sec.records+" (not a count of comparable financial metrics)"),a("SEC filer evidence ↗","https://www.sec.gov/edgar/browse/?CIK="+r.sec.cik));window.NordlFinancialHistory?.mount(c,r.sec)}
 const def=areas.find(x=>x[0]===r.area);c.append(node("p","Research next: "+def[5]),node("p","Valuation not verified · no opportunity score"));
 const url=r.group==="registry"&&r.figi?"directory.html?q="+encodeURIComponent(r.figi):"company.html?ticker="+encodeURIComponent(r.id);
 c.append(a("Company research ↗",url));return c}
 function render(){const start=page*pageSize;$("n99-results").replaceChildren(...filtered.slice(start,start+pageSize).map(card));$("n99-prev").disabled=page===0;$("n99-next").disabled=start+pageSize>=filtered.length;$("n99-status").textContent=filtered.length? (start+1)+"–"+Math.min(start+pageSize,filtered.length)+" of "+filtered.length+" matching references":"No matching references";}
 function draw(){const q=query.value.trim().toLowerCase();filtered=rows.filter(r=>(area.value==="all"||r.area===area.value)&&(stage.value==="all"||stage.value==="evidence"&&evidence(r)||stage.value==="gap"&&!evidence(r))&&(!q||[r.name,r.id,r.sector,name(r.area)].join(" ").toLowerCase().includes(q))).sort((a,b)=>Number(metrics(b))-Number(metrics(a))||Number(evidence(b))-Number(evidence(a))||a.name.localeCompare(b.name));page=0;render()}
 for(const e of [area,stage,query]){e.disabled=false;e.addEventListener(e===query?"input":"change",draw)}$("n99-prev").addEventListener("click",()=>{if(page>0){page--;render()}});$("n99-next").addEventListener("click",()=>{if((page+1)*pageSize<filtered.length){page++;render()}});draw();
}
Promise.all([load("listing-coverage-v1.json"),load("grid-listing-expansion-v1.json"),load("us-equity-seed.json"),...["sec-companyfacts/index.json","fundamentals.json","company-operating-metrics.json","company-driver-profiles-v1.json","grid-financial-evidence-n55c.json","grid-company-updates-n57d.json"].map(p=>load(p).catch(()=>null))]).then(x=>setup(...x)).catch(()=>{$("n99-summary").textContent="Cross-sector source inventory unavailable. Existing reviewed grid research remains below.";});
})();
