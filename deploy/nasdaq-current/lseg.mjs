// Latest-only free informational regulatory display. No price API or history.
const KEY="lseg-current/v1/latest.json", SOURCE="https://dmd.lseg.com/", KIND="observed_xlon_sampled_last_trade";
const AGE=4*86400000;
const esc=s=>String(s??"").replace(/[&<>"']/g,c=>({"&":"&amp;","<":"&lt;",">":"&gt;",'"':"&quot;","'":"&#39;"}[c]));
const stamp=s=>typeof s==="string"&&/T.*(?:Z|\+00:00)$/.test(s)?Date.parse(s):NaN;
const localDay=t=>{const parts=new Intl.DateTimeFormat("en-CA",{timeZone:"Europe/London",year:"numeric",month:"2-digit",day:"2-digit"}).formatToParts(new Date(t));const x=Object.fromEntries(parts.map(p=>[p.type,p.value]));return x.year+"-"+x.month+"-"+x.day;};
export function validateLseg(doc,inventory,now){
 if(!doc||doc.schemaVersion!==1||doc.source!=="LSEG"||doc.sourceUrl!==SOURCE||doc.scope!=="free_informational_current_display"||!Array.isArray(doc.rows)||doc.rows.length>6||!Number.isInteger(doc.fileCount)||doc.fileCount<1||doc.fileCount>21)return [];
 const checked=stamp(doc.checkedAt);if(!Number.isFinite(checked)||checked>now||now-checked>AGE)return [];
 const known=new Map(inventory.filter(x=>x.mic==="XLON"&&x.isin).map(x=>[x.id,x])),seen=new Set(),rows=[];
 for(const r of doc.rows){
  if(!r||seen.has(r.listingId))return [];seen.add(r.listingId);
  const x=known.get(r.listingId);
  if(!x||x.isin!==r.isin||r.mic!=="XLON"||r.currency!=="GBP"||r.kind!==KIND||r.officialClose!==false||r.date!==doc.date||typeof r.price!=="string"||!/^\d{1,12}(?:\.\d{1,13})?$/.test(r.price)||Number(r.price)<=0)continue;
  const trade=stamp(r.tradeTime),pub=stamp(r.publicationTime);
  if(!(trade<=pub&&pub<=checked-900000&&now-trade<=AGE)||localDay(trade)!==r.date)continue;
  rows.push({...r,name:x.name||x.id});
 }
 return rows;
}
export async function readLseg(env,inventory,now){
 if(env.LSEG_FREE_DISPLAY_DISABLED==="true")return [];
 try{const o=await env.REFERENCES.get(KEY);if(!o||!Number.isInteger(o.size)||o.size<=0||o.size>16384)return [];const raw=await o.arrayBuffer();if(raw.byteLength!==o.size)return [];return validateLseg(JSON.parse(new TextDecoder("utf-8",{fatal:true}).decode(raw)),inventory,now)}catch{return []}
}
export function lsegHtml(rows){
 return '<!doctype html><html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><meta name="robots" content="noindex"><title>Stockwatch London delayed prices</title><style>body{background:#101722;color:#e5edf5;font:15px system-ui;margin:16px;max-width:1280px}a{color:#8ed8eb}p{color:#b4c6d9}section{overflow:auto}table{width:100%;border-collapse:collapse;white-space:nowrap}td,th{padding:9px;text-align:left;border-bottom:1px solid #2c4054}</style></head><body><nav><a href="https://stocks.nordl.dev/stocks.html">Stocks &amp; sectors</a> · <a href="/coverage-expanded">All-source coverage</a></nav><h1>London Stock Exchange — delayed prices</h1><p><strong>Data delayed at least 15 minutes</strong> · '+rows.length+' eligible dated observations. Last observed eligible trade in sampled closing-period minute files, not official close or complete correction ledger. GBP major currency units; timestamps UTC. May be from an earlier trading session.</p><p>Source: <a href="'+SOURCE+'">LSEG public delayed market data and terms</a>. Provided as-is for free information only, without warranty of accuracy, availability or timeliness. Not investment advice. No raw-data redistribution, paid use, public API or historical series.</p><section><table><thead><tr><th>Company</th><th>Venue</th><th>Price</th><th>Session</th><th>Trade time (UTC)</th></tr></thead><tbody>'+rows.map(r=>'<tr><th>'+esc(r.name)+'</th><td>XLON</td><td>'+esc(r.price)+' GBP</td><td>'+esc(r.date)+'</td><td><time>'+esc(r.tradeTime)+'</time></td></tr>').join("")+'</tbody></table></section>'+(!rows.length?'<p role="status">No eligible unexpired London observations available.</p>':'')+'</body></html>';
}
