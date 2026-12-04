// Read one designated current-only snapshot, never list or read historical R2 objects.
const KEY="euronext-current/v1/latest.json";
const TERMS="https://marketdata.euronext.com/data-reporting-service/trades-file";
const CCY={XOSL:"NOK",MERK:"NOK",XOAS:"NOK",XPAR:"EUR",XAMS:"EUR",XBRU:"EUR",XLIS:"EUR",XDUB:"EUR",XMIL:"EUR"};
const KIND="observed_central_order_book_last_trade_not_official_close";
const esc=s=>String(s).replace(/[&<>"']/g,c=>({"&":"&amp;","<":"&lt;",">":"&gt;",'"':"&quot;","'":"&#39;"}[c]));
const stamp=s=>typeof s==="string"&&/T.*(?:Z|[+-]\d{2}:\d{2})$/.test(s)?Date.parse(s):NaN;
const day=s=>typeof s==="string"&&/^\d{4}-\d{2}-\d{2}$/.test(s)&&Number.isFinite(Date.parse(s))&&new Date(s).toISOString().slice(0,10)===s;
const zones={XOSL:"Europe/Oslo",MERK:"Europe/Oslo",XOAS:"Europe/Oslo",XPAR:"Europe/Paris",XAMS:"Europe/Amsterdam",XBRU:"Europe/Brussels",XLIS:"Europe/Lisbon",XDUB:"Europe/Dublin",XMIL:"Europe/Rome"};
const localDay=(t,mic)=>{const a=new Intl.DateTimeFormat("en-CA",{timeZone:zones[mic],year:"numeric",month:"2-digit",day:"2-digit"}).formatToParts(new Date(t));const v=Object.fromEntries(a.map(x=>[x.type,x.value]));return v.year+"-"+v.month+"-"+v.day};
export function validateEuronext(doc,inventory,now){
 if(!doc||doc.schemaVersion!==1||doc.source!=="Euronext"||doc.sourceTerms!==TERMS||
  doc.scope!=="free_noncommercial_current_display"||doc.maxTradeAgeHours!==48||doc.maxSnapshotAgeHours!==24||
  !Array.isArray(doc.rows)||doc.rows.length>500)return [];
 const checked=stamp(doc.checkedAt);
 if(!Number.isFinite(checked)||checked>now||now-checked>24*3600000)return [];
 const known=new Map(inventory.map(r=>[r.id,r]));
 if(known.size!==inventory.length)return [];
 const seen=new Set(),out=[];
 for(const r of doc.rows){
  if(!r||seen.has(r.listingId))return [];
  seen.add(r.listingId);
  const x=known.get(r.listingId);
  if(!x||!Object.hasOwn(CCY,r.mic)||x.mic!==r.mic||CCY[r.mic]!==r.currency||
   r.kind!==KIND||r.officialClose!==false||!day(r.date)||
   typeof r.price!=="string"||!/^\d{1,12}(?:\.\d{1,12})?$/.test(r.price)||Number(r.price)<=0)continue;
  const trade=stamp(r.tradeTime),pub=stamp(r.publicationTime);
  if(!(trade<=pub&&pub<=checked-900000&&now-trade<=48*3600000))continue;
  if(localDay(trade,r.mic)!==r.date||r.date>=localDay(checked,r.mic))continue;
  out.push({...r,name:x.name||x.id});
 }
 return out;
}
export async function readEuronext(env,inventory,now){
 if(env.EURONEXT_FREE_DISPLAY_DISABLED==="true")return [];
 try{
  const o=await env.REFERENCES.get(KEY);
  if(!o||!Number.isInteger(o.size)||o.size<=0||o.size>512*1024)return [];
  const raw=await o.arrayBuffer();
  if(raw.byteLength!==o.size)return [];
  return validateEuronext(JSON.parse(new TextDecoder("utf-8",{fatal:true}).decode(raw)),inventory,now);
 }catch{return []}
}
export function combinedCoverage(inventory,...groups){
 const known=new Set(inventory.map(r=>r.id));
 const existing=new Set(inventory.filter(r=>day(r.priceDate)).map(r=>r.id));
 const additional=new Set(groups.flat().filter(r=>known.has(r.listingId)&&!existing.has(r.listingId)).map(r=>r.listingId));
 return {universe:known.size,baseline:existing.size,additional:additional.size,combined:existing.size+additional.size};
}
export function euronextHtml(rows,coverage){
 return '<!doctype html><html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><title>Stockwatch European daily prices</title><style>body{background:#101722;color:#e5edf5;font:15px system-ui;margin:16px;max-width:1400px}a{color:#8ed8eb}table{width:100%;border-collapse:collapse;white-space:nowrap}td,th{padding:9px;text-align:left;border-bottom:1px solid #2c4054}p{color:#b4c6d9}section{overflow:auto}aside{border:1px solid #56697c;padding:12px;margin:12px 0;line-height:1.55}</style></head><body><nav><a href="https://stocks.nordl.dev/stocks.html">Stocks &amp; sectors</a> · <a href="/">Nasdaq Nordic</a> · <a href="/aquis">Aquis daily</a> · <a href="/cboe">Cboe daily</a></nav><h1>Euronext daily prices</h1><p><strong>Delayed data — previous trading session</strong> · '+rows.length+' eligible dated observations. Observed last central-order-book trade, not official close. UTC timestamps; no historical series.</p><p><strong>Combined dated coverage: '+coverage.combined+' / '+coverage.universe+'</strong> · '+coverage.additional+' unique additional listings from current Nasdaq/Euronext/Aquis/Cboe/LSEG/TRADEcho snapshots beyond '+coverage.baseline+' existing dated listings. Not a completed-session freshness count.</p><aside aria-label="Euronext data disclaimer"><strong>Source: <a href="'+TERMS+'">Euronext delayed post-trade reports</a></strong><p>© 2026 Euronext N.V. All Rights Reserved. The information, data, analysis and delayed (pre- and post-)trade data contained herein (i) include the proprietary information of Euronext and its content providers, (ii) may not be copied or further disseminated, by any media whatsoever, except as specifically authorized by Euronext, (iii) do not constitute investment advice, (iv) are provided solely for informational purposes and (v) are not warranted to be complete, accurate or timely.</p></aside><section><table><thead><tr><th>Company</th><th>Execution venue</th><th>Price</th><th>Session</th><th>Trade time (UTC)</th></tr></thead><tbody>'+rows.map(r=>'<tr><th>'+esc(r.name)+'</th><td>'+esc(r.mic)+'</td><td>'+esc(r.price)+' '+esc(r.currency)+'</td><td>'+esc(r.date)+'</td><td><time>'+esc(r.tradeTime)+'</time></td></tr>').join("")+'</tbody></table></section>'+(!rows.length?'<p role="status">No eligible unexpired Euronext observations available.</p>':'')+'</body></html>';
}
