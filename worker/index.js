// Stockwatch read-only historical news endpoint and authenticated ingestion for Cloudflare D1.
// Bind D1 database as DB and an independent random NEWS_INGEST_TOKEN secret.
const cors={'Access-Control-Allow-Origin':'https://stocks.nordl.dev','Vary':'Origin','Access-Control-Allow-Methods':'GET,OPTIONS','Access-Control-Allow-Headers':'Content-Type,Authorization'};
const json=(data,status=200)=>new Response(JSON.stringify(data),{status,headers:{...cors,'content-type':'application/json; charset=utf-8','cache-control':'no-store'}});
// An observation date is a civil day. A collection instant needs an explicit zone.
function validDay(value){
 if(typeof value!=='string'||!/^20\d\d-\d\d-\d\d$/.test(value))return false;
 const d=new Date(value+'T00:00:00Z');
 return Number.isFinite(d.getTime())&&d.toISOString().slice(0,10)===value;
}
function instant(value){
 return typeof value==='string'&&validDay(value.slice(0,10))&&
  /^.{10}T(?:[01]\d|2[0-3]):[0-5]\d:[0-5]\d(?:\.\d{1,6})?(?:Z|[+-](?:[01]\d|2[0-3]):[0-5]\d)$/.test(value)&&
  Number.isFinite(Date.parse(value));
}
function preparedRows(db,sql,rows){
  const encoder=new TextEncoder(),stmts=[];let parts=[],bytes=2;
  const flush=()=>{if(parts.length)stmts.push(db.prepare(sql).bind('['+parts.join(',')+']'));parts=[];bytes=2;};
  for(const row of rows){
   const value=JSON.stringify(row),size=encoder.encode(value).length;
   if(size+2>64000)return null;
   if(parts.length>=50||bytes+size+(parts.length?1:0)>64000)flush();
   bytes+=size+(parts.length?1:0);parts.push(value);
  }
  flush();
  return stmts;
}
async function ingestIntelligence(db,sql,rows){
 const unique=new Map();
 for(const row of rows){
  const prior=unique.get(row[0]);
  if(prior&&JSON.stringify(prior)!==JSON.stringify(row))return json({error:'conflicting_duplicate'},400);
  unique.set(row[0],row);
 }
 try{
  const statements=preparedRows(db,sql,unique.values());
  if(!statements)return json({error:'row_too_large'},413);
  if(statements.length){
   const results=await db.batch(statements);
   if(!Array.isArray(results)||results.length!==statements.length||results.some(x=>x?.success!==true))
    return json({error:'database_error'},503);
  }
  // Existing uploader counts acknowledged inputs, including idempotent repeats.
  return json({accepted:rows.length});
 }catch{return json({error:'database_error'},503)}
}
const EVENT_TYPES=new Set(['accelerated_bookbuild','major_holding_notification','major_holder_exit','block_sale','placement','pdmr_trade','pdmr_associated_entity_trade','bond_at1','bond_t2','disclosure_correction','analyst_rating_revision','analyst_target_revision']);
const validEvent=x=>x&&typeof x.eventId==='string'&&x.eventId.length>0&&x.eventId.length<=600&&typeof x.newsItemId==='string'&&x.newsItemId.length>0&&x.newsItemId.length<=512&&typeof x.ticker==='string'&&x.ticker.trim().length>0&&x.ticker.length<=40&&EVENT_TYPES.has(x.eventType)&&Number.isSafeInteger(x.classifierVersion)&&x.classifierVersion>0&&typeof x.evidenceBasis==='string'&&x.evidenceBasis.trim().length>0&&x.evidenceBasis.length<=500&&instant(x.classifiedAt)&&(!x.correctsNewsItemId||(typeof x.correctsNewsItemId==='string'&&x.correctsNewsItemId.length<=512));
const HOLDER_ROLES=new Set(['direct_registered','indirect','nominee_custodian','beneficial_owner','associated_entity','unknown']);
const validOwnership=x=>x&&typeof x.observationId==='string'&&x.observationId.length>0&&x.observationId.length<=600&&typeof x.issuerId==='string'&&x.issuerId.length>0&&x.issuerId.length<=180&&typeof x.holderName==='string'&&x.holderName.trim().length>0&&x.holderName.length<=240&&HOLDER_ROLES.has(x.holderRole)&&(x.shares==null||Number.isFinite(x.shares)&&x.shares>=0)&&(x.ownershipPercent==null||Number.isFinite(x.ownershipPercent)&&x.ownershipPercent>=0&&x.ownershipPercent<=100)&&(x.shares!=null||x.ownershipPercent!=null)&&(x.denominatorShares===null||x.denominatorShares===undefined||Number.isFinite(x.denominatorShares)&&x.denominatorShares>0)&&validDay(x.asOfDate)&&typeof x.sourceId==='string'&&x.sourceId.trim().length>0&&x.sourceId.length<=100&&typeof x.sourceUrl==='string'&&x.sourceUrl.length<=2048&&isHttps(x.sourceUrl)&&typeof x.rightsPolicyId==='string'&&x.rightsPolicyId.trim().length>0&&x.rightsPolicyId.length<=120&&['verified_primary','corroborated','provisional','unverified'].includes(x.confidence)&&typeof x.collectedAt==='string'&&instant(x.collectedAt)&&(x.publishedAt==null||instant(x.publishedAt))&&(x.holderLei==null||/^[A-Z0-9]{20}$/.test(x.holderLei))&&(x.holderRegistrationCountry==null||/^[A-Z]{2}$/.test(x.holderRegistrationCountry))&&(x.supersedesObservationId==null||typeof x.supersedesObservationId==='string'&&x.supersedesObservationId.length<=600);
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
 // Neither storage nor public distribution is activated by deploying this code.
 if(['/api/events','/api/events/ingest','/api/ownership','/api/ownership/ingest'].includes(path)){
  if(env.MARKET_INTELLIGENCE_ENABLED!=='1')return json({error:'not_found'},404);
  if(request.method==='GET'){
   // An upload credential never grants access to the private review feed.
   const reviewer=String(env.MARKET_REVIEW_TOKEN||'').trim();
   if(!reviewer||reviewer===String(env.NEWS_INGEST_TOKEN||'').trim()||
      request.headers.get('authorization')!==`Bearer ${reviewer}`)return json({error:'forbidden'},403);
  }
 }
 if(path==='/api/ownership'&&request.method==='GET'){
  const limit=Math.min(100,Math.max(1,+url.searchParams.get('limit')||50));const issuer=(url.searchParams.get('issuer')||'').trim().slice(0,180);const holder=(url.searchParams.get('holder')||'').trim().slice(0,180);const before=url.searchParams.get('before')||'';
  if(!issuer&&!holder)return json({error:'issuer_or_holder_required'},400);if(before&&!validDay(before))return json({error:'invalid_before'},400);
  let sql='SELECT observation_id AS observationId,issuer_id AS issuerId,issuer_listing_id AS issuerListingId,share_class_id AS shareClassId,holder_entity_id AS holderEntityId,holder_lei AS holderLei,holder_name AS holderName,holder_role AS holderRole,shares,ownership_percent AS ownershipPercent,denominator_shares AS denominatorShares,as_of_date AS asOfDate,published_at AS publishedAt,source_id AS sourceId,source_url AS sourceUrl,source_record_id AS sourceRecordId,confidence,rights_policy_id AS rightsPolicyId,collected_at AS collectedAt,supersedes_observation_id AS supersedesObservationId FROM ownership_observations WHERE 1=1';const args=[];
  if(issuer){sql+=' AND issuer_id=?';args.push(issuer)}if(holder){sql+=' AND (holder_entity_id=? OR holder_lei=? OR holder_name=?)';args.push(holder,holder,holder)}if(before){sql+=' AND as_of_date<=?';args.push(before)}sql+=' ORDER BY as_of_date DESC,observation_id DESC LIMIT ?';args.push(limit);
  try{const out=await env.DB.prepare(sql).bind(...args).all();return json({items:out.results||[],count:out.results?.length||0,limit})}catch{return json({error:'ownership_store_unavailable'},503)}
 }
 if(path==='/api/ownership/ingest'&&request.method==='POST'){
  const secret=String(env.NEWS_INGEST_TOKEN||'').replace(/^\\uFEFF+/, '').trim();if(!secret)return json({error:'not_configured'},503);if((request.headers.get('authorization')||'')!==`Bearer ${secret}`)return json({error:'forbidden'},403);
  if(+(request.headers.get('content-length')||0)>450000)return json({error:'too_large'},413);let payload;try{const raw=await request.text();if(new TextEncoder().encode(raw).length>450000)return json({error:'too_large'},413);payload=JSON.parse(raw)}catch{return json({error:'invalid_json'},400)}
  if(!payload||!Array.isArray(payload.observations)||payload.observations.length>200||payload.observations.some(x=>!validOwnership(x)))return json({error:'invalid_observations'},400);
  const rows=payload.observations.map(x=>[x.observationId,x.issuerId,x.issuerListingId||null,x.shareClassId||null,x.holderEntityId||null,x.holderLei||null,x.holderRegistrationCountry||null,x.holderRegistrationNumber||null,x.holderName,x.holderRole,x.shares??null,x.ownershipPercent??null,x.denominatorShares??null,x.currency||null,x.asOfDate,x.publishedAt||null,x.sourceId,x.sourceUrl,x.sourceRecordId||null,x.confidence,x.rightsPolicyId,x.collectedAt,x.supersedesObservationId||null]);
  const q=`INSERT INTO ownership_observations(observation_id,issuer_id,issuer_listing_id,share_class_id,holder_entity_id,holder_lei,holder_registration_country,holder_registration_number,holder_name,holder_role,shares,ownership_percent,denominator_shares,currency,as_of_date,published_at,source_id,source_url,source_record_id,confidence,rights_policy_id,collected_at,supersedes_observation_id)
SELECT ${Array.from({length:23},(_,i)=>"json_extract(value,'$["+i+"]')").join(",")} FROM json_each(?) WHERE 1 ON CONFLICT(observation_id) DO NOTHING`;
  return ingestIntelligence(env.DB,q,rows);
 }
 if(path==='/api/events'&&request.method==='GET'){
  const limit=Math.min(100,Math.max(1,+url.searchParams.get('limit')||50));
  const ticker=(url.searchParams.get('ticker')||'').trim().slice(0,40),kind=url.searchParams.get('type')||'',before=url.searchParams.get('before')||'';
  if(kind&&!EVENT_TYPES.has(kind))return json({error:'invalid_type'},400);
  if(before&&!validDay(before)&&!instant(before))return json({error:'invalid_before'},400);
  let sql='SELECT e.event_id AS eventId,e.news_item_id AS newsItemId,e.ticker,e.event_type AS eventType,e.classifier_version AS classifierVersion,e.evidence_basis AS evidenceBasis,e.lifecycle_status AS lifecycleStatus,e.corrects_news_item_id AS correctsNewsItemId,e.classified_at AS classifiedAt,n.headline,n.original_url AS url,n.published_at AS published FROM classified_events e JOIN news_items n ON n.id=e.news_item_id WHERE 1=1';const args=[];
  if(ticker){sql+=' AND e.ticker=?';args.push(ticker)}if(kind){sql+=' AND e.event_type=?';args.push(kind)}if(before){sql+=' AND e.classified_at<?';args.push(instant(before)?new Date(before).toISOString():before)}sql+=' ORDER BY e.classified_at DESC,e.event_id DESC LIMIT ?';args.push(limit);
  try{const out=await env.DB.prepare(sql).bind(...args).all();return json({items:out.results||[],count:out.results?.length||0,limit})}catch{return json({error:'event_store_unavailable'},503)}
 }
 if(path==='/api/events/ingest'&&request.method==='POST'){
  const secret=String(env.NEWS_INGEST_TOKEN||'').replace(/^\uFEFF+/, '').trim();if(!secret)return json({error:'not_configured'},503);
  if((request.headers.get('authorization')||'')!==`Bearer ${secret}`)return json({error:'forbidden'},403);

  if(+(request.headers.get('content-length')||0)>450000)return json({error:'too_large'},413);
  let payload;try{const raw=await request.text();if(new TextEncoder().encode(raw).length>450000)return json({error:'too_large'},413);payload=JSON.parse(raw)}catch{return json({error:'invalid_json'},400)}
  if(!payload||!Array.isArray(payload.events)||payload.events.length>300||payload.events.some(x=>!validEvent(x)))return json({error:'invalid_events'},400);
  const rows=payload.events.map(e=>[e.eventId,e.newsItemId,e.ticker,e.eventType,e.classifierVersion,e.evidenceBasis,'observed',e.correctsNewsItemId||null,new Date(e.classifiedAt).toISOString()]);
  const q=`INSERT INTO classified_events(event_id,news_item_id,ticker,event_type,classifier_version,evidence_basis,lifecycle_status,corrects_news_item_id,classified_at)
SELECT ${Array.from({length:9},(_,i)=>"json_extract(value,'$["+i+"]')").join(",")} FROM json_each(?) WHERE 1
ON CONFLICT(event_id) DO NOTHING`;
  return ingestIntelligence(env.DB,q,rows);
 }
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
  const stmts=preparedRows(env.DB,q,unique.values());
  if(!stmts)return json({error:'row_too_large'},413);
  if(stmts.length){const results=await env.DB.batch(stmts);if(!Array.isArray(results)||results.length!==stmts.length||results.some(x=>x.success!==true))return json({error:'database_error'},503);}
  // Acknowledged input count is the existing contract, not number of newly inserted rows.
  return json({accepted:payload.items.length});
 }
 return json({error:'not_found'},404)
}};
