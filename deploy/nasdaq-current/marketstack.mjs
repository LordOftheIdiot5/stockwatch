// Marketstack end-of-day closes for listings no other connected source covers.
// One private R2 object, merged by scripts/marketstack_current.py on weekdays in a free-plan
// rotation (a few listings per day), so each close is shown with its own session date.
const KEY="marketstack-current/v1/latest.json", SOURCE="https://marketstack.com/";
const CHECK_AGE=10*86400000, BAR_AGE=40*86400000;
const esc=s=>String(s??"").replace(/[&<>"']/g,c=>({"&":"&amp;","<":"&lt;",">":"&gt;",'"':"&quot;","'":"&#39;"}[c]));
const stamp=s=>typeof s==="string"&&/T.*(?:Z|[+-]\d{2}:\d{2})$/.test(s)?Date.parse(s):NaN;
export function validateMarketstack(doc,inventory,now){
 if(!doc||doc.schemaVersion!==1||doc.source!=="Marketstack"||doc.sourceUrl!==SOURCE||doc.scope!=="eod_latest"||!Array.isArray(doc.rows)||doc.rows.length>100)return [];
 const checked=stamp(doc.checkedAt);if(!Number.isFinite(checked)||checked>now+120000||now-checked>CHECK_AGE)return [];
 const known=new Map(inventory.map(x=>[x.id,x])),seen=new Set(),rows=[];
 for(const r of doc.rows){
  if(!r||seen.has(r.listingId))return [];seen.add(r.listingId);
  const x=known.get(r.listingId);
  if(!x||x.mic!==r.mic||typeof r.symbol!=="string"||!/^[A-Z0-9][A-Z0-9.\-]{0,24}$/.test(r.symbol))continue;
  if(typeof r.close!=="string"||!/^\d{1,12}(?:\.\d{1,10})?(?:e[+-]?\d+)?$/i.test(r.close)||!(Number(r.close)>0))continue;
  if(!(r.currency===null||/^[A-Z]{3}$/.test(r.currency)))continue;
  if(typeof r.date!=="string"||!/^\d{4}-\d{2}-\d{2}$/.test(r.date))continue;
  const day=Date.parse(r.date+"T00:00:00Z");if(!(day<=now&&now-day<=BAR_AGE))continue;
  rows.push({...r,name:x.name||x.id});
 }
 return rows;
}
export async function readMarketstack(env,inventory,now){
 if(env.MARKETSTACK_DISPLAY_DISABLED==="true")return [];
 try{const o=await env.REFERENCES.get(KEY);if(!o||!Number.isInteger(o.size)||o.size<=0||o.size>16384)return [];const raw=await o.arrayBuffer();if(raw.byteLength!==o.size)return [];return validateMarketstack(JSON.parse(new TextDecoder().decode(raw)),inventory,now)}catch{return []}
}
export function marketstackHtml(rows){
 const body=rows.map(r=>'<tr><td>'+esc(r.name)+'</td><td>'+esc(r.mic)+'</td><td>'+esc(r.symbol)+'</td><td>'+esc(r.date)+'</td><td>'+esc(r.close)+(r.currency?' '+esc(r.currency):'')+'</td></tr>').join("");
 return '<!doctype html><html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><meta name="robots" content="noindex"><title>Stockwatch end-of-day closes (Marketstack)</title><style>body{background:#101722;color:#e5edf5;font:15px system-ui;margin:16px}a{color:#8ed8eb}table{width:100%;border-collapse:collapse;white-space:nowrap}td,th{padding:9px;text-align:left;border-bottom:1px solid #2c4054}p{color:#b4c6d9}section{overflow:auto}</style></head><body><nav><a href="https://stocks.nordl.dev/">Stockwatch</a> · <a href="/coverage-expanded">Price coverage</a></nav><h1>End-of-day closes</h1><p>'+esc(rows.length)+' listings not covered by other connected sources. Latest end-of-day bar per listing from <a href="'+SOURCE+'">Marketstack</a>, dated by its session. Refreshed in rotation (a few listings each weekday, each listing about every 3–4 weeks). Not a live quote.</p><section><table><thead><tr><th>Listing</th><th>MIC</th><th>Symbol</th><th>Session</th><th>Close</th></tr></thead><tbody>'+body+'</tbody></table></section></body></html>';
}
