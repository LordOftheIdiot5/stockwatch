// Read only the replace-only Aquis current snapshot. Never expose raw or historic data.
const KEY="aquis-current/v1/latest.json", SOURCE="https://www.aquis.eu/markets/statistics", CCY={XSTO:"SEK",XCSE:"DKK",XHEL:"EUR",XOSL:"NOK",XETR:"EUR",XWBO:"EUR",XPAR:"EUR",XAMS:"EUR",XBRU:"EUR",XLIS:"EUR",XDUB:"EUR"};
const esc=s=>String(s).replace(/[&<>"']/g,c=>({"&":"&amp;","<":"&lt;",">":"&gt;",'"':"&quot;","'":"&#39;"}[c]));
const stamp=s=>typeof s==="string"&&/T.*(?:Z|[+-]\d{2}:\d{2})$/.test(s)?Date.parse(s):NaN;
export function validateAquis(d,inventory,targets,now){
 if(!d||d.schemaVersion!==1||d.source!=="Aquis EU public post-trade transparency"||d.sourceTerms!==SOURCE||d.scope!=="free_public_delayed_current_only"||!Array.isArray(d.rows)||d.rows.length>500)return [];
 const checked=stamp(d.checkedAt);if(!Number.isFinite(checked)||checked>now||now-checked>24*3600000)return [];
 const known=new Map(inventory.map(r=>[r.id,r])), mapped=new Map(targets.map(r=>[r.listingId,r])),seen=new Set(),out=[];
 for(const r of d.rows){
  if(!r||seen.has(r.listingId))return [];seen.add(r.listingId);
  const x=known.get(r.listingId),t=mapped.get(r.listingId),trade=stamp(r.tradeTime),pub=stamp(r.publicationTime);
  // Inventory or current reviewed Nasdaq target must corroborate listing venue and currency.
  if(!x||!Object.hasOwn(CCY,r.mic)||x.mic!==r.mic||CCY[r.mic]!==r.currency||(x.isin?x.isin!==r.isin:(!t||t.isin!==r.isin||t.mic!==r.mic||t.currency!==r.currency))||!/^[A-Z]{2}[A-Z0-9]{9}[0-9]$/.test(r.isin||"")||r.executionMic!=="AQEU"||r.officialClose!==false||r.kind!=="observed_last_continuous_trade"||typeof r.price!=="string"||!/^\d{1,12}(?:\.\d{1,5})?$/.test(r.price)||Number(r.price)<=0)continue;
  if(!(trade<=pub&&pub<=checked-900000&&now-trade<=48*3600000)||new Date(trade).toISOString().slice(0,10)!==r.date||r.date>=new Date(checked).toISOString().slice(0,10))continue;
  out.push({...r,name:x.name||x.id});
 }
 return out;
}
export async function readAquis(env,inventory,targets,now){
 if(env.AQUIS_FREE_DISPLAY_DISABLED==="true")return [];
 try{const o=await env.REFERENCES.get(KEY);if(!o||!Number.isInteger(o.size)||o.size<=0||o.size>512*1024)return [];const raw=await o.arrayBuffer();if(raw.byteLength!==o.size)return [];return validateAquis(JSON.parse(new TextDecoder("utf-8",{fatal:true}).decode(raw)),inventory,targets,now)}catch{return []}
}
export function aquisHtml(rows,c){
 return '<!doctype html><html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><title>Stockwatch Aquis delayed prices</title><style>body{background:#101722;color:#e5edf5;font:15px system-ui;margin:16px;max-width:1400px}a{color:#8ed8eb}table{width:100%;border-collapse:collapse;white-space:nowrap}td,th{padding:9px;text-align:left;border-bottom:1px solid #2c4054}p{color:#b4c6d9}section{overflow:auto}</style></head><body><nav><a href="https://stocks.nordl.dev/stocks.html">Stocks &amp; sectors</a> · <a href="/">Nasdaq</a> · <a href="/euronext">Euronext</a> · <a href="/cboe">Cboe daily</a></nav><h1>Aquis EU daily prices</h1><p><strong>Data delayed at least 15 minutes — previous trading session</strong> · '+rows.length+' eligible observations. Last observed continuous trade on AQEU, not primary-exchange close. Full correction ledger and regulatory flags not independently verified. Not historical data.</p><p><strong>Combined dated coverage: '+c.combined+' / '+c.universe+'</strong> · '+c.additional+' unique additional listings from current Nasdaq/Euronext/Aquis/Cboe/LSEG/TRADEcho snapshots beyond '+c.baseline+' existing dated listings. Not a completed-session freshness count.</p><p>Source: <a href="'+SOURCE+'">Aquis EU public post-trade transparency</a>. Free informational display only; no raw files, history or API export. Data may be incomplete or revised.</p><section><table><thead><tr><th>Company</th><th>Primary listing</th><th>Execution venue</th><th>Price</th><th>Session</th><th>Trade time (UTC)</th></tr></thead><tbody>'+rows.map(r=>'<tr><th>'+esc(r.name)+'</th><td>'+esc(r.mic)+'</td><td>AQEU</td><td>'+esc(r.price)+' '+esc(r.currency)+'</td><td>'+esc(r.date)+'</td><td><time>'+esc(r.tradeTime)+'</time></td></tr>').join("")+'</tbody></table></section>'+(!rows.length?'<p role="status">No eligible unexpired Aquis observations available.</p>':'')+'</body></html>'
}
