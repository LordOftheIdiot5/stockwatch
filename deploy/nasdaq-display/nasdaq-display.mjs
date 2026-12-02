// Official Nasdaq delayed trades; human-readable current display only.
const TARGETS=[
  {
    "symbol": "ABB",
    "orderbook": "TX291",
    "isin": "CH0012221716",
    "mic": "XSTO",
    "currency": "SEK"
  },
  {
    "symbol": "ALFA",
    "orderbook": "TX364",
    "isin": "SE0000695876",
    "mic": "XSTO",
    "currency": "SEK"
  },
  {
    "symbol": "EPI A",
    "orderbook": "TX2734144",
    "isin": "SE0015658109",
    "mic": "XSTO",
    "currency": "SEK"
  },
  {
    "symbol": "EPI B",
    "orderbook": "TX2734146",
    "isin": "SE0015658117",
    "mic": "XSTO",
    "currency": "SEK"
  },
  {
    "symbol": "HEXA B",
    "orderbook": "TX119",
    "isin": "SE0015961909",
    "mic": "XSTO",
    "currency": "SEK"
  },
  {
    "symbol": "HM B",
    "orderbook": "TX202",
    "isin": "SE0000106270",
    "mic": "XSTO",
    "currency": "SEK"
  },
  {
    "symbol": "SWED A",
    "orderbook": "TX70",
    "isin": "SE0000242455",
    "mic": "XSTO",
    "currency": "SEK"
  },
  {
    "symbol": "SEB A",
    "orderbook": "TX86",
    "isin": "SE0000148884",
    "mic": "XSTO",
    "currency": "SEK"
  },
  {
    "symbol": "SEB C",
    "orderbook": "TX87",
    "isin": "SE0000120784",
    "mic": "XSTO",
    "currency": "SEK"
  },
  {
    "symbol": "SHB A",
    "orderbook": "TX95",
    "isin": "SE0007100599",
    "mic": "XSTO",
    "currency": "SEK"
  },
  {
    "symbol": "SHB B",
    "orderbook": "TX96",
    "isin": "SE0007100607",
    "mic": "XSTO",
    "currency": "SEK"
  },
  {
    "symbol": "EQT",
    "orderbook": "TX3166736",
    "isin": "SE0012853455",
    "mic": "XSTO",
    "currency": "SEK"
  },
  {
    "symbol": "DANSKE",
    "orderbook": "TX2179",
    "isin": "DK0010274414",
    "mic": "XCSE",
    "currency": "DKK"
  },
  {
    "symbol": "CARL B",
    "orderbook": "TX2184",
    "isin": "DK0010181759",
    "mic": "XCSE",
    "currency": "DKK"
  },
  {
    "symbol": "COLO B",
    "orderbook": "TX2198",
    "isin": "DK0060448595",
    "mic": "XCSE",
    "currency": "DKK"
  },
  {
    "symbol": "NSIS B",
    "orderbook": "TX2376",
    "isin": "DK0060336014",
    "mic": "XCSE",
    "currency": "DKK"
  },
  {
    "symbol": "NOKIA",
    "orderbook": "TX50063",
    "isin": "FI0009000681",
    "mic": "XHEL",
    "currency": "EUR"
  },
  {
    "symbol": "NESTE",
    "orderbook": "TX82046",
    "isin": "FI0009013296",
    "mic": "XHEL",
    "currency": "EUR"
  },
  {
    "symbol": "FORTUM",
    "orderbook": "TX50028",
    "isin": "FI0009007132",
    "mic": "XHEL",
    "currency": "EUR"
  },
  {
    "symbol": "WRT1V",
    "orderbook": "TX50138",
    "isin": "FI0009003727",
    "mic": "XHEL",
    "currency": "EUR"
  },
  {
    "symbol": "UPM",
    "orderbook": "TX50131",
    "isin": "FI4000603337",
    "mic": "XHEL",
    "currency": "EUR"
  },
  {
    "symbol": "STERV",
    "orderbook": "TX50107",
    "isin": "FI0009005961",
    "mic": "XHEL",
    "currency": "EUR"
  },
  {
    "symbol": "SAMPO",
    "orderbook": "TX50094",
    "isin": "FI4000552500",
    "mic": "XHEL",
    "currency": "EUR"
  },
  {
    "symbol": "NDA FI",
    "orderbook": "TX50060",
    "isin": "FI4000297767",
    "mic": "XHEL",
    "currency": "EUR"
  }
];
const BASE="https://api.nasdaq.com/api/nordic/instruments/";
const MAX_BYTES=24*1024*1024,AGE=48*3600000,DELAY=900000;
export const tradeURL=t=>BASE+t.orderbook+"/trades?type=INTRADAY&assetClass=SHARES&lang=en";
const stamp=s=>typeof s==="string"&&/T.*(?:Z|[+-]\d{2}:?\d{2})$/.test(s)?Date.parse(s):NaN;
const amount=s=>typeof s==="string"&&s.length<=32&&/^(?:\d+|\d{1,3}(?:,\d{3})+)(?:\.\d+)?$/.test(s)&&Number(s.replaceAll(",",""))>0&&Number(s.replaceAll(",",""))<=1e12?s.replaceAll(",",""):null;
const escape=s=>String(s).replace(/[&<>"']/g,c=>({"&":"&amp;","<":"&lt;",">":"&gt;",'"':"&quot;","'":"&#39;"}[c]));
export function select(d,t,now=Date.now()){
 const at=stamp(d.status?.timestamp);
 if(d.status?.rCode!==200||!Number.isFinite(at)||at>now+120000||now-at>AGE)return null;
 const clock=Math.min(now,at),rows=d.data?.trades?.rows;
 if(!Array.isArray(rows)||rows.length>75000)return null;
 const valid=new Map(),bad=new Set();
 for(const r of rows){
  if(r.isin!==t.isin||r.name!==t.symbol||r.publicationVenue!==t.mic||r.ccy!==t.currency||typeof r.txnIdCode!=="string"||! /^[A-Za-z0-9_.:-]{1,120}$/.test(r.txnIdCode))continue;
  const k=r.txnIdCode;
  if(!["",false,"false","False"].includes(r.cancelled)){bad.add(k);continue}
  if(r.executionVenue!==t.mic||r.orderbook!=="On"||r.priceNotation!=="MONE"||r.mmtFlag!=="12-------PH---")continue;
  const trade=stamp(r.executionTime),pub=stamp(r.publicationTime),price=amount(r.price),volume=amount(r.volume);
  if(!(trade<=pub&&pub<=clock-DELAY&&clock-trade<=AGE&&price&&volume))continue;
  const v={trade,pub,price,volume};const old=valid.get(k);
  if(old&&(old.trade!==trade||old.pub!==pub||Number(old.price)!==Number(price)||Number(old.volume)!==Number(volume)))bad.add(k);
  valid.set(k,v);
 }
 const groups=new Map();
 for(const [k,v] of valid){if(bad.has(k))continue;const g=groups.get(v.trade);if(!g)groups.set(v.trade,{...v,conflict:false});else if(Number(g.price)!==Number(v.price))g.conflict=true;}
 let best=null;for(const g of groups.values())if(!g.conflict&&(!best||g.trade>best.trade))best=g;
 return best?{...t,price:best.price,trade:new Date(best.trade).toISOString(),publication:new Date(best.pub).toISOString(),observedAt:new Date(at).toISOString()}:null;
}
async function boundedJSON(res){
 const reader=res.body?.getReader();if(!reader)throw Error("missing body");
 const parts=[];let total=0;try{for(;;){const {done,value}=await reader.read();if(done)break;total+=value.byteLength;if(total>MAX_BYTES)throw Error("response limit");parts.push(value)}}finally{await reader.cancel().catch(()=>{})}
 const all=new Uint8Array(total);let off=0;for(const p of parts){all.set(p,off);off+=p.byteLength}
 return JSON.parse(new TextDecoder("utf-8",{fatal:true}).decode(all));
}
export async function collect(targets,fetcher=(url,options)=>fetch(url,options),now=()=>Date.now()){
 const result=[];let stopped=false;
 // Sequential requests stop immediately on explicit access denial or throttling.
 for(const t of targets){
  if(stopped){result.push({...t,status:"source requests stopped"});continue}
  try{
   const res=await fetcher(tradeURL(t),{headers:{"Accept":"application/json","User-Agent":"StockwatchResearch/1.0 (+https://stocks.nordl.dev/)"},redirect:"manual",signal:AbortSignal.timeout(12000)});
   if(res.status>=300&&res.status<400){result.push({...t,status:"unexpected redirect (HTTP "+res.status+")"});stopped=true;continue}
   if(!res.ok){stopped=[401,403,429].includes(res.status);result.push({...t,status:"HTTP "+res.status});continue}
   const r=select(await boundedJSON(res),t,now());result.push(r?{...r,status:"ok"}:{...t,status:"no eligible trade"});
  }catch(e){const name=e?.name;const status=name==="TimeoutError"||name==="AbortError"?"source timeout":name==="SyntaxError"?"invalid source JSON":name==="TypeError"?"source request or response type error":e?.message==="response limit"?"source response too large":"source unavailable";result.push({...t,status});stopped=true}
 }
 return result;
}
const names={XSTO:"Stockholm",XHEL:"Helsinki",XCSE:"Copenhagen"};
export function render(rows,mic,now=Date.now()){
 const count=rows.filter(r=>r.status==="ok").length;
 return '<!doctype html><html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><title>Stockwatch Nasdaq delayed prices</title><style>body{background:#101722;color:#e5edf5;font:15px system-ui;margin:16px}a{color:#8ed8eb}table{width:100%;border-collapse:collapse;white-space:nowrap}td,th{padding:9px;text-align:left;border-bottom:1px solid #2c4054}p{color:#b4c6d9}section{overflow:auto}nav{display:flex;gap:12px;flex-wrap:wrap}</style></head><body><nav><a href="https://stocks.nordl.dev/">Stockwatch</a><a href="/XSTO">Stockholm</a><a href="/XCSE">Copenhagen</a><a href="/XHEL">Helsinki</a></nav><h1>Nasdaq Nordic delayed prices — '+escape(names[mic])+'</h1><p><strong>Data Delayed 15 minutes</strong> · '+count+' eligible current observations. Checked '+escape(new Date(now).toISOString())+'</p><p>Latest eligible regular on-book trade observed, not official close. UTC.</p><section><table><thead><tr><th>Symbol</th><th>Market</th><th>Price</th><th>Trade time</th><th>Source</th></tr></thead><tbody>'+rows.map(r=>r.status==="ok"?'<tr><th>'+escape(r.symbol)+'</th><td>'+escape(r.mic)+'</td><td>'+escape(r.price)+' '+escape(r.currency)+'</td><td><time>'+escape(r.trade)+'</time></td><td><a href="'+escape(tradeURL(r))+'">Nasdaq</a></td></tr>':'<tr><th>'+escape(r.symbol)+'</th><td colspan="4">'+escape(r.status)+'</td></tr>').join("")+'</tbody></table></section><p>Source: <a href="https://www.nasdaq.com/market-regulation/nordic/mifid-ii">Nasdaq Nordic delayed trade data</a>. Individual observations may be older than 15 minutes. No history or raw data distribution.</p></body></html>';
}
export default {async fetch(request,env,ctx){
 const u=new URL(request.url),mic=u.pathname.slice(1);
 if(request.method!=="GET"||u.search)return new Response("Not found",{status:404});
 if(u.pathname==="/")return Response.redirect(u.origin+"/XHEL",302);
 if(!Object.hasOwn(names,mic))return new Response("Not found",{status:404});
 const key=new Request(u.origin+"/"+mic),cache=caches.default;
 const cached=await cache.match(key);if(cached)return cached;
 const rows=await collect(TARGETS.filter(t=>t.mic===mic));const ok=rows.some(r=>r.status==="ok");
 const res=new Response(render(rows,mic),{status:ok?200:503,headers:{"content-type":"text/html; charset=utf-8","cache-control":ok?"public, max-age=300":"no-store","x-content-type-options":"nosniff","content-security-policy":"default-src 'none'; style-src 'unsafe-inline'; frame-ancestors https://stocks.nordl.dev 'self'"}});
 if(ok)ctx.waitUntil(cache.put(key,res.clone()).catch(()=>{}));return res;
}};
