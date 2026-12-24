// Aggregate only: no quote values, private identity receipts or raw source data.
const esc=x=>String(x??"").replace(/[&<>"']/g,c=>({"&":"&amp;","<":"&lt;",">":"&gt;",'"':"&quot;","'":"&#39;"}[c]));
const day=s=>typeof s==="string"&&/^\d{4}-\d{2}-\d{2}$/.test(s)&&Number.isFinite(Date.parse(s))&&new Date(s).toISOString().slice(0,10)===s;
export function coverageReport(inventory,groups,targets,now){
 const ids=new Map(inventory.map(r=>[r.id,r]));
 if(ids.size!==inventory.length)throw Error("duplicate inventory");
 const mapped=new Set(targets.map(r=>r.listingId));
 const sets=Object.fromEntries(Object.entries(groups).map(([k,rows])=>[k,new Set(rows.filter(r=>ids.has(r.listingId)).map(r=>r.listingId))]));
 const checkedAt=new Date(now).toISOString(),today=checkedAt.slice(0,10);
 const baseline=new Set(inventory.filter(r=>day(r.priceDate)&&r.priceDate<=today).map(r=>r.id));
 const multiplicity=new Map(),all=new Set(baseline);
 for(const rows of Object.values(sets))for(const id of rows){all.add(id);multiplicity.set(id,(multiplicity.get(id)||0)+1);}
 const by=new Map(),missing=[];
 for(const r of inventory){
  const mic=r.mic||"Unknown",x=by.get(mic)||{mic,total:0,priced:0,baseline:0,missing:0,missingMapped:0,missingUnmapped:0};
  x.total++;if(baseline.has(r.id))x.baseline++;
  if(all.has(r.id))x.priced++;else{
   x.missing++;const identity=!!r.isin||mapped.has(r.id);
   x[identity?"missingMapped":"missingUnmapped"]++;
   missing.push({id:r.id,name:r.name||r.id,mic,identity:identity?"ISIN mapping available":"Exact ISIN mapping needed"});
  }by.set(mic,x)
 }
 const sourceCounts=Object.entries(sets).map(([source,rows])=>{
  let additionalToBaseline=0,exclusive=0;
  for(const id of rows)if(!baseline.has(id)){additionalToBaseline++;if(multiplicity.get(id)===1)exclusive++;}
  return {source,observations:rows.size,additionalToBaseline,exclusive};
 });
 return {universe:ids.size,combined:all.size,baseline:baseline.size,additional:all.size-baseline.size,remaining:ids.size-all.size,checkedAt,
 byVenue:[...by.values()].sort((a,b)=>b.missing-a.missing||a.mic.localeCompare(b.mic)),missing:missing.sort((a,b)=>a.mic.localeCompare(b.mic)||a.name.localeCompare(b.name)),sourceCounts}
}
export function coverageHtml(d){
 return '<!doctype html><html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><meta name="robots" content="noindex"><title>Stockwatch price coverage</title><style>body{background:#101722;color:#e5edf5;font:15px system-ui;margin:16px;max-width:1280px}a{color:#8ed8eb}table{width:100%;border-collapse:collapse;white-space:nowrap}td,th{padding:9px;text-align:left;border-bottom:1px solid #2c4054}p{color:#b4c6d9}section{overflow:auto}nav{display:flex;flex-wrap:wrap;gap:12px}summary{cursor:pointer;padding:12px 0}</style></head><body><nav><a href="https://stocks.nordl.dev/stocks.html">Stocks &amp; sectors</a><a href="/">Nasdaq</a><a href="/euronext">Euronext</a><a href="/aquis">Aquis</a><a href="/cboe">Cboe daily</a><a href="/lseg">London delayed</a><a href="/tradecho">Nordic reported trades</a></nav><h1>Price coverage and recovery queue</h1><p>'+ (d.cohort==="expanded-research"?'Full research universe, including reviewed reference-only additions.':'Original inventory benchmark; <a href="/coverage-expanded">full research universe</a>.') +'</p><p><strong>Combined dated coverage: '+d.combined+' / '+d.universe+'</strong> · '+d.additional+' unique additional listings from current Nasdaq/Euronext/Aquis/Cboe/LSEG/TRADEcho snapshots beyond '+d.baseline+' existing dated listings. Not a completed-session freshness count.</p><p>'+d.remaining+' remaining · checked '+esc(d.checkedAt)+' UTC. Current snapshots may expire. Baseline dated observations are not necessarily from the latest session. No quote values are reproduced here.</p><h2>Coverage by primary listing MIC</h2><section><table><thead><tr><th>Market</th><th>Listings</th><th>Covered</th><th>Remaining</th><th>ISIN mapping available</th><th>Mapping needed</th></tr></thead><tbody>'+d.byVenue.map(x=>'<tr><th>'+esc(x.mic)+'</th><td>'+x.total+'</td><td>'+x.priced+'</td><td>'+x.missing+'</td><td>'+x.missingMapped+'</td><td>'+x.missingUnmapped+'</td></tr>').join("")+'</tbody></table></section><h2>Current source contributions</h2><p>Exclusive contributions exclude overlaps with other sources and the baseline. Additional-to-baseline counts must not be added together.</p><section><table><thead><tr><th>Source</th><th>Eligible listings</th><th>Additional to baseline</th><th>Exclusive</th></tr></thead><tbody>'+d.sourceCounts.map(x=>'<tr><th>'+esc(x.source)+'</th><td>'+x.observations+'</td><td>'+x.additionalToBaseline+'</td><td>'+x.exclusive+'</td></tr>').join("")+'</tbody></table></section><details><summary>Remaining listing research queue ('+d.remaining+')</summary><section><table><thead><tr><th>Listing</th><th>Primary MIC</th><th>Inventory ID</th><th>Next identity step</th></tr></thead><tbody>'+d.missing.map(x=>'<tr><th>'+esc(x.name)+'</th><td>'+esc(x.mic)+'</td><td>'+esc(x.id)+'</td><td>'+esc(x.identity)+'</td></tr>').join("")+'</tbody></table></section></details><p>Aggregate inventory and coverage metadata only. Mapping availability is not proof of tradability or a permitted data source.</p></body></html>';
}

// N57c: first-party aggregate-only summary. No security IDs, prices or source rows.
export function coverageSummary(d){return {schemaVersion:1,cohort:"original-500",universe:d.universe,covered:d.combined,baseline:d.baseline,additional:d.additional,remaining:d.remaining,checkedAt:d.checkedAt,sourceCounts:d.sourceCounts.map(x=>({source:x.source,observations:x.observations,exclusive:x.exclusive}))}}
export function summaryResponse(d,origin){const headers={"content-type":"application/json; charset=utf-8","cache-control":"no-store","x-content-type-options":"nosniff","vary":"Origin","x-robots-tag":"noindex"};if(["https://stocks.nordl.dev","https://nordl.dev","https://www.nordl.dev"].includes(origin))headers["access-control-allow-origin"]=origin;return new Response(JSON.stringify(coverageSummary(d)),{headers})}

// N58e: the original inventory remains the source eligibility boundary.
// The reporting universe adds reviewed reference-only listings, not prices.
export function reportingInventory(base,expansion){
 if(!Array.isArray(base)||expansion?.schemaVersion!==1||expansion.baselineCount!==base.length||!Array.isArray(expansion.records)||expansion.records.length>500)throw Error("coverage expansion schema");
 const ids=new Set(),pairs=new Set();
 for(const r of base){if(typeof r.id!=="string"||ids.has(r.id))throw Error("duplicate baseline ID");ids.add(r.id);if(r.isin&&r.mic)pairs.add(r.isin+"|"+r.mic);}
 const extra=expansion.records.map(r=>{
  if(typeof r.id!=="string"||!r.id.startsWith("grid:")||ids.has(r.id)||!r.name||!r.mic||r.baselineMember!==false||r.priceStatus!=="not_connected"||r.priceDate!==null)throw Error("invalid reference-only expansion");
  const pair=r.isin?r.isin+"|"+r.mic:null;if(pair&&pairs.has(pair))throw Error("duplicate expanded listing identity");
  ids.add(r.id);if(pair)pairs.add(pair);
  return {id:r.id,name:r.name,mic:r.mic,isin:r.isin||null,priceDate:null};
 });
 return [...base,...extra];
}
export function expandedCoverageSummary(full,original){
 if(full.universe<original.universe||full.combined<original.combined||full.baseline<original.baseline||full.remaining<original.remaining)throw Error("coverage cohort reconciliation");
 return {...coverageSummary(full),schemaVersion:2,cohort:"expanded-research",original:{universe:original.universe,covered:original.combined,remaining:original.remaining},expansion:{listings:full.universe-original.universe,covered:full.combined-original.combined,remaining:full.remaining-original.remaining}};
}
export function expandedSummaryResponse(full,original,origin){
 const headers={"content-type":"application/json; charset=utf-8","cache-control":"no-store","x-content-type-options":"nosniff","vary":"Origin","x-robots-tag":"noindex"};
 if(["https://stocks.nordl.dev","https://nordl.dev","https://www.nordl.dev"].includes(origin))headers["access-control-allow-origin"]=origin;
 return new Response(JSON.stringify(expandedCoverageSummary(full,original)),{headers});
}
