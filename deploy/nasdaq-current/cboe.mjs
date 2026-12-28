// Completed-session aggregates only. No raw trade rows or public history.
const KEY="cboe-eod/v1/latest.json";
const SOURCE="https://www.cboe.com/markets/eu/equities/transparency-data/";
const POLICY="https://cdn.cboe.com/resources/participant_resources/Cboe_Europe_Data_Policy_August_2026.pdf";
const CCY={XSTO:"SEK",XCSE:"DKK",XHEL:"EUR",XOSL:"NOK",XETR:"EUR",XPAR:"EUR",XAMS:"EUR",XSWX:"CHF"};
const esc=s=>String(s??"").replace(/[&<>"']/g,c=>({"&":"&amp;","<":"&lt;",">":"&gt;",'"':"&quot;","'":"&#39;"}[c]));
const day=s=>typeof s==="string"&&/^\d{4}-\d{2}-\d{2}$/.test(s)&&Number.isFinite(Date.parse(s))&&new Date(s).toISOString().slice(0,10)===s;
const price=s=>typeof s==="string"&&/^\d{1,12}\.\d{4}$/.test(s)&&Number(s)>0;
const messages=new Map([
 ["absent","No eligible observation for this exact listing in the available daily aggregate."],
 ["ineligible","The requested listing did not pass daily observation checks."],
 ["empty","No observations passed daily eligibility checks."],
 ["expired","The aggregate is outside the permitted age window."],
 ["invalid","The daily aggregate failed validation."],
 ["unavailable","The daily aggregate could not be read."],
 ["disabled","Daily display is disabled."]
]);
const failure=reason=>({rows:[],reason});
function inspect(d,inventory,targets,now,scope){
 if(!d||d.schemaVersion!==1||d.source!=="Cboe Europe CEUX public post-trade daily file"||d.sourceUrl!==SOURCE||d.policy!==POLICY||d.scope!=="completed_session_eod_aggregate"||!day(d.date)||!Array.isArray(d.rows)||!d.rows.length||d.rows.length>500)return failure('invalid');
 const checked=Date.parse(d.checkedAt),session=Date.parse(d.date),today=Date.parse(new Date(now).toISOString().slice(0,10));
 if(!Number.isFinite(checked)||checked>now||today-session<86400000||checked<session+86400000)return failure("invalid");
 // The approved collector runs Monday-Friday. A Friday-verified snapshot
 // can bridge the two non-collection days, but never the existing 4-day
 // observation limit. It remains dated CEUX EOD, not a fresh quote.
 const maxVerificationAge=(new Date(checked).getUTCDay()===5?78:30)*3600000;
 if(today-session>4*86400000||now-checked>maxVerificationAge)return failure("expired");
 const known=new Map(inventory.map(r=>[r.id,r])),mapped=new Map(targets.map(r=>[r.listingId,r])),seen=new Set(),out=[];
 for(const r of d.rows){
  if(!r||seen.has(r.listingId))return failure('invalid');seen.add(r.listingId);
  if((Object.hasOwn(r,"retained")&&r.retained!==false)||
     [r.priceStatus,r.observationStatus].some(status=>status!==undefined&&status!=="reported"))continue;
  const x=known.get(r.listingId),t=mapped.get(r.listingId);
  if(!x||!Object.hasOwn(CCY,r.mic)||x.mic!==r.mic||CCY[r.mic]!==r.currency||!/^[A-Z]{2}[A-Z0-9]{9}[0-9]$/.test(r.isin||"")||(x.isin?x.isin!==r.isin:(!t||t.isin!==r.isin||t.mic!==r.mic||t.currency!==r.currency)))continue;
  if(r.date!==d.date||r.executionMic!=="CEUX"||r.officialClose!==false||r.kind!=="observed_ceux_clob_daily_ohlc"||!Number.isInteger(r.eligibleTradeCount)||r.eligibleTradeCount<=0||!["open","high","low","close"].every(k=>price(r[k]))||Number(r.low)>Math.min(Number(r.open),Number(r.close))||Number(r.high)<Math.max(Number(r.open),Number(r.close)))continue;
  out.push({...r,name:x.name||x.id});
 }
 if(scope&&!out.some(r=>r.listingId===scope)){
  if(seen.has(scope))return {rows:out,reason:"ineligible"};
  if(out.length)return {rows:out,reason:"absent"};
 }
 return {rows:out,reason:out.length?null:"empty"};
}
export function validateCboe(d,inventory,targets,now){
 return inspect(d,inventory,targets,now,null).rows;
}
export async function readCboeResult(env,inventory,targets,now,scope=null){
 if(env.CBOE_EOD_DISABLED==="true")return failure("disabled");
 let raw;
 try{
  const o=await env.REFERENCES.get(KEY);
  if(!o)return failure("unavailable");
  if(!Number.isInteger(o.size)||o.size<=0||o.size>512*1024)return failure("invalid");
  raw=await o.arrayBuffer();
  if(raw.byteLength!==o.size)return failure("invalid");
 }catch{return failure("unavailable")}
 try{
  const doc=JSON.parse(new TextDecoder("utf-8",{fatal:true}).decode(raw));
  return inspect(doc,inventory,targets,now,scope);
 }catch{return failure("invalid")}
}
export async function readCboe(env,inventory,targets,now){
 return (await readCboeResult(env,inventory,targets,now)).rows;
}
export function cboeHtml(rows,c,reason=null){
 const detail=messages.get(reason)||"";
 return '<!doctype html><html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><meta name="robots" content="noindex"><title>Stockwatch Cboe daily prices</title><style>body{background:#101722;color:#e5edf5;font:15px system-ui;margin:16px;max-width:1400px}a{color:#8ed8eb}table{width:100%;border-collapse:collapse;white-space:nowrap}td,th{padding:9px;text-align:left;border-bottom:1px solid #2c4054}p{color:#b4c6d9}section{overflow:auto}</style></head><body><nav><a href="https://stocks.nordl.dev/stocks.html">Stocks &amp; sectors</a> · <a href="/coverage">All-source coverage</a></nav><h1>Cboe Europe — daily aggregates</h1><p><strong>Data delayed at least 15 minutes · completed prior trading session</strong> · '+rows.length+' eligible daily observations. Open, high, low and last eligible continuous-order-book trade on CEUX, not the primary exchange official closing price. Excludes non-price-forming trades and withholds ambiguous or amended listings.</p><p><strong>Combined dated coverage: '+c.combined+' / '+c.universe+'</strong> · '+c.additional+' unique additional listings from current Nasdaq/Euronext/Aquis/Cboe/LSEG/TRADEcho snapshots beyond '+c.baseline+' existing dated listings. Not a completed-session freshness count.</p><p>Source: <a href="'+SOURCE+'">Cboe Europe public daily transparency file</a> · <a href="'+POLICY+'">End-of-day data policy</a>. Data may be incomplete or revised; free informational display only. A Friday-verified last-known aggregate may remain visible across the weekend within the four-day session limit; its actual session is shown, not refreshed. No raw transactions, history or API export.</p><section><table><thead><tr><th>Company</th><th>Primary listing</th><th>Execution venue</th><th>Open</th><th>High</th><th>Low</th><th>Last eligible</th><th>Currency</th><th>Session</th></tr></thead><tbody>'+rows.map(r=>'<tr><th>'+esc(r.name)+'</th><td>'+esc(r.mic)+'</td><td>CEUX</td><td>'+esc(r.open)+'</td><td>'+esc(r.high)+'</td><td>'+esc(r.low)+'</td><td>'+esc(r.close)+'</td><td>'+esc(r.currency)+'</td><td>'+esc(r.date)+'</td></tr>').join("")+'</tbody></table></section>'+(!rows.length?'<p role="status">No eligible unexpired daily aggregates available. '+detail+'</p>':'')+'</body></html>';
}
