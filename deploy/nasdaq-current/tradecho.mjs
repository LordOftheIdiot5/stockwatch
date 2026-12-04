import cohort from "./lseg-nordic-targets.json" with {type:"json"};
const KEY="lseg-nordic-current/v1/latest.json",SOURCE="https://dmd.lseg.com/",AGE=4*86400000;
const CCY={XSTO:"SEK",XCSE:"DKK",XHEL:"EUR"};
const esc=s=>String(s??"").replace(/[&<>"']/g,c=>({"&":"&amp;","<":"&lt;",">":"&gt;",'"':"&quot;","'":"&#39;"}[c]));
const stamp=s=>typeof s==="string"&&/T.*(?:Z|\+00:00)$/.test(s)?Date.parse(s):NaN;
export function validateTradecho(d,inventory,targets,now,ids=cohort.listingIds){
 if(!d||d.schemaVersion!==1||d.source!=="TRADEcho"||d.sourceUrl!==SOURCE||d.scope!=="free_informational_current_display"||!Array.isArray(d.rows)||d.rows.length>ids.length)return [];
 const checked=stamp(d.checkedAt);if(!Number.isFinite(checked)||checked>now||now-checked>AGE)return [];
 const known=new Map(inventory.map(r=>[r.id,r])),mapped=new Map(targets.map(r=>[r.listingId,r])),allowed=new Set(ids),seen=new Set(),out=[];
 for(const r of d.rows){
  if(!r||seen.has(r.listingId))return [];seen.add(r.listingId);
  const x=known.get(r.listingId),t=mapped.get(r.listingId);
  if(!allowed.has(r.listingId)||!x||!t||x.mic!==r.mic||t.mic!==r.mic||t.isin!==r.isin||(x.isin&&x.isin!==r.isin)||CCY[r.mic]!==r.currency||t.currency!==r.currency||r.executionMic!=="SINT"||r.publicationMic!=="ECEU"||r.kind!=="observed_si_reported_trade"||r.officialClose!==false||(typeof r.date!=="string"||!/^\d{4}-\d{2}-\d{2}$/.test(r.date)||r.date>d.date)||typeof r.price!=="string"||!/^\d{1,12}(?:\.\d{1,13})?$/.test(r.price)||Number(r.price)<=0)continue;
  const trade=stamp(r.tradeTime),pub=stamp(r.publicationTime);
  if(!(trade<=pub&&pub<=checked-900000&&now-trade<=AGE)||new Date(trade).toISOString().slice(0,10)!==r.date)continue;
  out.push({...r,name:x.name||x.id});
 }
 return out;
}
export async function readTradecho(env,inventory,targets,now){
 if(env.LSEG_FREE_DISPLAY_DISABLED==="true")return [];
 try{const o=await env.REFERENCES.get(KEY);if(!o||!Number.isInteger(o.size)||o.size<=0||o.size>16384)return [];const raw=await o.arrayBuffer();if(raw.byteLength!==o.size)return [];return validateTradecho(JSON.parse(new TextDecoder("utf-8",{fatal:true}).decode(raw)),inventory,targets,now)}catch{return []}
}
export function tradechoHtml(rows){
 return '<!doctype html><html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><meta name="robots" content="noindex"><title>Stockwatch Nordic reported trades</title><style>body{background:#101722;color:#e5edf5;font:15px system-ui;margin:16px;max-width:1280px}a{color:#8ed8eb}p{color:#b4c6d9}section{overflow:auto}table{width:100%;border-collapse:collapse;white-space:nowrap}td,th{padding:9px;text-align:left;border-bottom:1px solid #2c4054}</style></head><body><nav><a href="https://stocks.nordl.dev/stocks.html">Stocks &amp; sectors</a> · <a href="/coverage-expanded">All-source coverage</a></nav><h1>TRADEcho EU — Nordic reported trades</h1><p><strong>Data delayed at least 15 minutes</strong> · '+rows.length+' eligible dated observations. Last observed eligible systematic-internaliser (SINT) trade reported via ECEU APA; not official close, primary-exchange execution or complete correction ledger. UTC dates and timestamps. Older observations may be retained for up to four days only when the latest file contains no matching trade; the original observation date is preserved.</p><p>Source: <a href="'+SOURCE+'">LSEG public delayed market data and terms</a>. Free informational display only, as-is without warranty; not investment advice. No raw-data redistribution, paid use, public quote API or historical series.</p><section><table><thead><tr><th>Company</th><th>Primary listing</th><th>Execution</th><th>Publication</th><th>Price</th><th>Date</th><th>Trade time (UTC)</th></tr></thead><tbody>'+rows.map(r=>'<tr><th>'+esc(r.name)+'</th><td>'+esc(r.mic)+'</td><td>SINT</td><td>ECEU</td><td>'+esc(r.price)+' '+esc(r.currency)+'</td><td>'+esc(r.date)+'</td><td><time>'+esc(r.tradeTime)+'</time></td></tr>').join("")+'</tbody></table></section>'+(!rows.length?'<p role="status">No eligible unexpired Nordic observations available.</p>':'')+'</body></html>';
}
