// Stockwatch read-only historical news endpoint and authenticated ingestion for Cloudflare D1.
// Bind D1 database as DB and an independent random NEWS_INGEST_TOKEN secret.
const cors={'Access-Control-Allow-Origin':'https://stocks.nordl.dev','Vary':'Origin','Access-Control-Allow-Methods':'GET,OPTIONS','Access-Control-Allow-Headers':'Content-Type,Authorization'};
const json=(data,status=200)=>new Response(JSON.stringify(data),{status,headers:{...cors,'content-type':'application/json; charset=utf-8','cache-control':'no-store'}});
const isHttps=u=>{try{return new URL(u).protocol==='https:'}catch{return false}};
const validItem=x=>x&&typeof x.id==='string'&&x.id.length>0&&x.id.length<=512&&typeof x.ticker==='string'&&x.ticker.length>0&&x.ticker.length<=40&&typeof x.headline==='string'&&x.headline.length>0&&x.headline.length<=1200&&['news','disclosure'].includes(x.type)&&typeof x.url==='string'&&x.url.length<=2048&&isHttps(x.url)&&Number.isFinite(Date.parse(x.published))&&(!x.match||['unverified','name_mentioned','issuer_code'].includes(x.match))&&(!x.name||(typeof x.name==='string'&&x.name.length<=200))&&(!x.sector||(typeof x.sector==='string'&&x.sector.length<=100))&&(!x.publisher||(typeof x.publisher==='string'&&x.publisher.length<=200))&&(!x.english||(typeof x.english==='string'&&x.english.length<=1200))&&(!x.lang||(typeof x.lang==='string'&&x.lang.length<=16));
import {handles as onboardingRoute,handle as onboarding} from './onboarding/routes.js';
export default {async fetch(request,env){const url=new URL(request.url);const path=url.pathname;
 // Company onboarding (admin behind Cloudflare Access, collectors, signed registry). Off unless ONBOARDING_ENABLED=1.
 if(onboardingRoute(path))return onboarding(request,env,url);
 if(request.method==='OPTIONS')return new Response(null,{status:204,headers:cors});
 if(path==='/api/health'&&request.method==='GET'){
  if(!env.DB)return json({status:'unconfigured',storage:'d1'},503);
  try {const row=await env.DB.prepare('SELECT articles FROM news_archive_count WHERE singleton=1').first();if(!Number.isSafeInteger(row?.articles)||row.articles<0)throw Error('News count unavailable');return json({status:'ok',storage:'d1',articles:row.articles});}
  catch{return json({status:'database_error',storage:'d1'},503)}
 }
 if(path==='/api/catalog'&&request.method==='GET')return json({"schemaVersion":1,"version":"45-preview","notice":"Public descriptive metadata only. No licence to redistribute underlying records is granted. Product availability and rights require separate agreements.","datasets":[{"id":"instrument-reference","title":"European listing and FIGI discovery","category":"Equity identity","status":"reference metadata","sourceUrl":"https://www.openfigi.com/api/documentation","accessPolicy":"Metadata discovery; review source rights before resale","description":"Venue-level instrument identification and research candidates, not verified active listings or quotes."},{"id":"energy-spot","title":"Brent and WTI daily spot observations","category":"Energy oil","status":"connected official observations","sourceUrl":"https://www.eia.gov/opendata/","accessPolicy":"Source attribution and applicable series rights","description":"Dated EIA energy market observations, not executable securities."},{"id":"fx","title":"ECB reference FX rates","category":"Currency FX","status":"connected reference observations","sourceUrl":"https://data.ecb.europa.eu/","accessPolicy":"Review ECB reuse terms; reference rates only","description":"Reference exchange-rate observations, no trade execution or guaranteed conversion rates."},{"id":"rates","title":"US government yield and policy rates","category":"Macroeconomics","status":"connected official series","sourceUrl":"https://fred.stlouisfed.org/","accessPolicy":"Per-series source and reuse rights apply","description":"Treasury yield and monetary context from official statistical series."},{"id":"trade","title":"GDP and trade statistics","category":"Macroeconomics trade","status":"connected official series","sourceUrl":"https://data.worldbank.org/","accessPolicy":"Indicator-level third-party exceptions apply","description":"Country-level economic statistics from the World Bank."},{"id":"shipping","title":"Shipping and freight indicators","category":"Maritime shipping","status":"selected series connected; broader rights pending","sourceUrl":"https://www.ams.usda.gov/services/transportation-analysis","accessPolicy":"Source-specific terms; Baltic indices not included","description":"Selected transportation and port context; no claim of comprehensive spot-rate coverage."},{"id":"euronext-history","title":"Private Euronext archive infrastructure","category":"Equity price history","status":"storage connection verified; collection disabled","sourceUrl":"https://marketdata.euronext.com/data-reporting-service/trades-file","accessPolicy":"No archive access or public redistribution; retention review pending","description":"Private exchange report archive infrastructure, not a historical market data product."},{"id":"company-financials","title":"Source-reviewed company financial statements","category":"Fundamentals","status":"initial issuer announcements linked; broader collection pending","sourceUrl":"https://www.esma.europa.eu/issuer-disclosure/electronic-reporting","accessPolicy":"Source-specific filing review before publication or resale","description":"Reported figures with source evidence, time period and currency; no fabricated values."}]});
 if(!env.DB)return json({error:'database_not_bound'},503);
 if(path==='/api/news'&&request.method==='GET'){
  const limit=Math.min(100,Math.max(1,+url.searchParams.get('limit')||50));
  const ticker=(url.searchParams.get('ticker')||'').trim().slice(0,40),kind=url.searchParams.get('type')||'',before=url.searchParams.get('before')||'',sector=(url.searchParams.get('sector')||'').trim().slice(0,100);
  if(kind&&!['news','disclosure'].includes(kind))return json({error:'invalid_type'},400);
  if(before&&!/^20\d\d-\d\d-\d\d(?:T[0-9:]+Z)?$/.test(before))return json({error:'invalid_before'},400);
  let sql='SELECT id,ticker,company_name AS name,sector,kind AS type,headline,original_language AS lang,translated_headline AS english,publisher,original_url AS url,published_at AS published,source_match AS match,regulatory FROM news_items WHERE 1=1';const args=[];
  if(ticker){sql+=' AND ticker=?';args.push(ticker)}if(sector){sql+=' AND sector=?';args.push(sector)}if(kind){sql+=' AND kind=?';args.push(kind)}if(before){sql+=' AND published_at<?';args.push(before)}sql+=' ORDER BY published_at DESC,id DESC LIMIT ?';args.push(limit);
  const out=await env.DB.prepare(sql).bind(...args).all();return json({items:out.results||[],count:out.results?.length||0,limit});
 }
 if(path==='/api/news/ingest'&&request.method==='POST'){
  // Token configured only as a Worker secret, never in client-facing HTML or logs.
  const secret=String(env.NEWS_INGEST_TOKEN||'').replace(/^\uFEFF+/, '').trim();if(!secret)return json({error:'not_configured'},503);
  const authorization=request.headers.get('authorization')||'';if(authorization!==`Bearer ${secret}`)return json({error:'forbidden'},403);
  if(+(request.headers.get('content-length')||0)>450000)return json({error:'too_large'},413);
  let payload;try{const raw=await request.text();if(new TextEncoder().encode(raw).length>450000)return json({error:'too_large'},413);payload=JSON.parse(raw)}catch{return json({error:'invalid_json'},400)}
  if(!payload||!Array.isArray(payload.items)||payload.items.length>150||payload.items.some(x=>!validItem(x)))return json({error:'invalid_items'},400);
  const recorded=new Date().toISOString();
  // Preserve the original first-insert payload and first evidence upgrade, including on replay.
  const unique=new Map();
  for(const x of payload.items){
   const match=x.match||'unverified',old=unique.get(x.id);
   if(old){if(old[12]==='unverified'&&match!=='unverified')old[12]=match;continue;}
   unique.set(x.id,[x.id,x.ticker,x.name||x.ticker,x.sector||'',x.type,x.headline,x.lang||'',x.english||'',x.publisher||'',x.url,new Date(x.published).toISOString(),recorded,match,x.regulatory?1:0]);
  }
  const q=`INSERT INTO news_items (id,ticker,company_name,sector,kind,headline,original_language,translated_headline,publisher,original_url,published_at,recorded_at,source_match,regulatory)
SELECT ${Array.from({length:14},(_,i)=>"json_extract(value,'$["+i+"]')").join(",")} FROM json_each(?) WHERE 1
ON CONFLICT(id) DO UPDATE SET source_match=excluded.source_match WHERE source_match='unverified' AND excluded.source_match!='unverified'`;
  const encoder=new TextEncoder(),stmts=[];let parts=[],bytes=2;
  const flush=()=>{if(parts.length)stmts.push(env.DB.prepare(q).bind('['+parts.join(',')+']'));parts=[];bytes=2;};
  for(const row of unique.values()){
   const value=JSON.stringify(row),size=encoder.encode(value).length;
   if(size+2>64000)return json({error:'row_too_large'},413);
   if(parts.length>=50||bytes+size+(parts.length?1:0)>64000)flush();
   bytes+=size+(parts.length?1:0);parts.push(value);
  }
  flush();
  if(stmts.length){const results=await env.DB.batch(stmts);if(!Array.isArray(results)||results.length!==stmts.length||results.some(x=>x.success!==true))return json({error:'database_error'},503);}
  // Acknowledged input count is the existing contract, not number of newly inserted rows.
  return json({accepted:payload.items.length});
 }
 return json({error:'not_found'},404)
}};
