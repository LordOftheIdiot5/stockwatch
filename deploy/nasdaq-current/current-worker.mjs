// Read-only human-readable current display; no upstream requests or raw/API export.
import mapping from "../../scripts/nasdaq_official_csv_targets.json";
import inventory from "../../data/listing-coverage-v1.json";
import references from "../../data/research-targets.json";
import expansion from "../../data/research-expansion.json";
import gridExpansion from "../../data/grid-listing-expansion-v1.json";
import osloIdentities from "../../data/oslo-source-identities-n59c.json";
import {reviewedOslo} from "./oslo-identities.mjs";
import {expandedTargets,coverageCounts} from "../nasdaq-common/reference.mjs";
import {displayHealth} from "./health.mjs";
import {readEuronext,combinedCoverage,euronextHtml} from "./euronext.mjs";
import {readAquis,aquisHtml} from "./aquis.mjs";
import {coverageReport,coverageHtml,summaryResponse,reportingInventory,expandedSummaryResponse} from "./coverage.mjs";
import {readCboe,readCboeResult,cboeHtml} from "./cboe.mjs";
import {readLseg,lsegHtml} from "./lseg.mjs";
import {readMarketstack,marketstackHtml} from "./marketstack.mjs";
import {readTradecho,tradechoHtml} from "./tradecho.mjs";
import {listingScope,scopeRows} from "./listing-scope.mjs";
const PORTAL="https://tradereports.nasdaq.com/shares/trade-reports/post-trade";
const markets={XHEL:"Helsinki",XCSE:"Copenhagen",XSTO:"Stockholm"};
const esc=s=>String(s).replace(/[&<>"']/g,c=>({"&":"&amp;","<":"&lt;",">":"&gt;",'"':"&quot;","'":"&#39;"}[c]));
const stamp=s=>typeof s==="string"&&/T.*(?:Z|[+-]\d{2}:\d{2})$/.test(s)?Date.parse(s):NaN;
const validPrice=s=>typeof s==="string"&&s.length<=32&&/^\d+(?:\.\d+)?$/.test(s)&&Number(s)>0&&Number(s)<=1e12;
export function validate(snapshot,now,records=mapping.records){
 const targets=new Map(records.map(r=>[r.listingId,r]));
 if(!snapshot||snapshot.schemaVersion!==1||!Array.isArray(snapshot.rows)||snapshot.rows.length>335||!Number.isInteger(snapshot.fileCount)||snapshot.fileCount<1||snapshot.fileCount>10)return [];
 const checked=stamp(snapshot.checkedAt);
 if(!Number.isFinite(checked)||checked>now+120000||now-checked>48*3600000)return [];
 const seen=new Set(),rows=[];
 for(const r of snapshot.rows){
  if(!r||seen.has(r.listingId))return [];
  seen.add(r.listingId);
  const t=targets.get(r.listingId);
  if(!t)continue;
  if(["symbol","isin","mic","currency"].some(k=>r[k]!==t[k]))return [];
  const trade=stamp(r.tradeTime),pub=stamp(r.publicationTime);
  if(!(trade<=pub&&pub<=Math.min(now,checked)-900000&&now-trade<=48*3600000&&validPrice(r.price)))continue;
  rows.push(r);
 }
 return rows;
}
export function html(rows,market,checked,coverage=null,health=null){
 const displayed=market?rows.filter(r=>r.mic===market):rows;
 const state=health?'<p role="status"><strong>'+esc(health.state)+'</strong> · '+(health.age===null?'No usable snapshot age':esc(health.age)+' min since snapshot check')+' · '+esc(health.targetCount??"Unknown")+' collection targets (not price observations)'+(health.attemptAt?' · last cloud attempt '+esc(health.attemptAt):'')+'</p>':'';
 const summary=coverage?'<p><strong>Combined dated listing coverage: '+esc(coverage.combined)+' / '+esc(coverage.universe)+'</strong> · '+esc(coverage.additional)+' additional listings with eligible Nasdaq observations versus the Stockwatch inventory baseline ('+esc(inventory.generated||"undated")+'). Baseline: '+esc(coverage.baselineDated)+' dated prices; no duplicate listing IDs counted. Not a current-session close count.</p>':'';
 return '<!doctype html><html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><title>Stockwatch Nordic delayed prices</title><style>body{background:#101722;color:#e5edf5;font:15px system-ui;margin:16px}a{color:#8ed8eb}table{width:100%;border-collapse:collapse;white-space:nowrap}td,th{padding:9px;text-align:left;border-bottom:1px solid #2c4054}p{color:#b4c6d9}section{overflow:auto}nav{display:flex;gap:12px;flex-wrap:wrap}</style></head><body><nav><a href="https://stocks.nordl.dev/">Stockwatch</a><a href="/">All Nordic</a><a href="/XSTO">Stockholm</a><a href="/XCSE">Copenhagen</a><a href="/XHEL">Helsinki</a><a href="/euronext">Euronext daily</a><a href="/aquis">Aquis daily</a><a href="/cboe">Cboe daily</a><a href="/lseg">London delayed</a><a href="/tradecho">Nordic reported trades</a><a href="/coverage-expanded">All-source coverage</a></nav><h1>Nasdaq Nordic delayed prices'+(market?" — "+esc(markets[market]):"")+'</h1><p><strong>Data Delayed 15 minutes</strong> · '+displayed.length+' eligible observations · snapshot checked '+esc(checked||"not available")+'</p><p>Latest observed eligible order-book trade per listing from sampled minute batches, not official close, full correction ledger or complete market feed. Timestamps UTC; prices may be older than 15 minutes (maximum 48 hours).</p>'+state+summary+'<section><table><thead><tr><th>Symbol</th><th>Venue</th><th>Price</th><th>Trade time</th></tr></thead><tbody>'+displayed.map(r=>'<tr><th>'+esc(r.symbol)+'</th><td>'+esc(r.mic)+'</td><td>'+esc(r.price)+' '+esc(r.currency)+'</td><td><time>'+esc(r.tradeTime)+'</time></td></tr>').join("")+'</tbody></table></section><p>Source: <a href="'+PORTAL+'">Nasdaq Nordic regulatory CSV reports</a>. Current human-readable display only; no raw data or history.</p></body></html>';
}
export default {async fetch(req,env){
 const u=new URL(req.url),market=u.pathname==="/"?"":u.pathname.slice(1);
 const scope=listingScope(u,market);
 if(req.method!=="GET"||scope===false||(market&&market!=="euronext"&&market!=="aquis"&&market!=="coverage"&&market!=="coverage-summary"&&market!=="coverage-summary-v2"&&market!=="coverage-expanded"&&market!=="cboe"&&market!=="lseg"&&market!=="tradecho"&&market!=="marketstack"&&!Object.hasOwn(markets,market)))return new Response("Not found",{status:404});
 let s=null,status=null;try{s=await env.NASDAQ_CURRENT.get("current",{type:"json",cacheTtl:30})}catch{}
 try{status=await env.NASDAQ_CURRENT.get("cloud-collector-status",{type:"json",cacheTtl:30})}catch{}
 const now=Date.now();
 const target=await expandedTargets(env.REFERENCES,mapping.records,inventory.records,references.targets,expansion.records,now);
 const rows=validate(s,now,target.records);
 const originalInventory=reviewedOslo(inventory.records,osloIdentities);
 const fullInventory=reportingInventory(originalInventory,gridExpansion);
 if(scope&&!fullInventory.some(r=>r.id===scope))return new Response("Unknown listing",{status:404});
 const scoped=r=>scopeRows(r,scope);
 const london=["lseg","cboe","aquis","euronext","coverage","coverage-summary","coverage-expanded","coverage-summary-v2"].includes(market)?await readLseg(env,originalInventory,now):[];
 const nordic=["tradecho","cboe","aquis","euronext","coverage","coverage-summary","coverage-expanded","coverage-summary-v2"].includes(market)?await readTradecho(env,originalInventory,target.records,now):[];
 if(market==="tradecho")return new Response(tradechoHtml(scoped(nordic)),{status:scoped(nordic).length?200:503,headers:{"content-type":"text/html; charset=utf-8","cache-control":"no-store","x-content-type-options":"nosniff","x-robots-tag":"noindex","content-security-policy":"default-src 'none'; style-src 'unsafe-inline'; frame-ancestors https://stocks.nordl.dev 'self'"}});
 if(market==="lseg")return new Response(lsegHtml(scoped(london)),{status:scoped(london).length?200:503,headers:{"content-type":"text/html; charset=utf-8","cache-control":"no-store","x-content-type-options":"nosniff","x-robots-tag":"noindex","content-security-policy":"default-src 'none'; style-src 'unsafe-inline'; frame-ancestors https://stocks.nordl.dev 'self'"}});
 if(market==="marketstack"){
  const ms=await readMarketstack(env,fullInventory,now);
  return new Response(marketstackHtml(scoped(ms)),{status:scoped(ms).length?200:503,headers:{"content-type":"text/html; charset=utf-8","cache-control":"no-store","x-content-type-options":"nosniff","x-robots-tag":"noindex","content-security-policy":"default-src 'none'; style-src 'unsafe-inline'; frame-ancestors https://stocks.nordl.dev 'self'"}});
 }
 if(market==="cboe"){
  const [aq,eur,result]=await Promise.all([readAquis(env,originalInventory,target.records,now),readEuronext(env,originalInventory,now),readCboeResult(env,fullInventory,target.records,now,scope)]);
  const cb=result.rows, displayed=scoped(cb);
  return new Response(cboeHtml(displayed,combinedCoverage(fullInventory,rows,eur,aq,cb,london,nordic),result.reason),{status:displayed.length?200:503,headers:{"content-type":"text/html; charset=utf-8","cache-control":"no-store","x-content-type-options":"nosniff","content-security-policy":"default-src 'none'; style-src 'unsafe-inline'; frame-ancestors https://stocks.nordl.dev 'self'"}});
 }
 if(["coverage","coverage-summary","coverage-expanded","coverage-summary-v2"].includes(market)){
  const [aq,eur,cb,ms]=await Promise.all([readAquis(env,originalInventory,target.records,now),readEuronext(env,originalInventory,now),readCboe(env,fullInventory,target.records,now),readMarketstack(env,fullInventory,now)]);
  const groups={Nasdaq:rows,Euronext:eur,Aquis:aq,Cboe:cb,LSEG:london,TRADEcho:nordic,Marketstack:ms};
  const isExpanded=market==="coverage-expanded"||market==="coverage-summary-v2";
  const report=isExpanded?{...coverageReport(fullInventory,groups,target.records,now),cohort:"expanded-research"}:coverageReport(originalInventory,groups,target.records,now);
  if(market==="coverage-summary-v2")return expandedSummaryResponse(report,coverageReport(originalInventory,groups,target.records,now),req.headers.get("Origin"));
  if(market==="coverage-summary")return summaryResponse(report,req.headers.get("Origin"));
  return new Response(coverageHtml(report),{headers:{"content-type":"text/html; charset=utf-8","cache-control":"no-store","x-content-type-options":"nosniff","content-security-policy":"default-src 'none'; style-src 'unsafe-inline'; frame-ancestors https://stocks.nordl.dev 'self'"}});
 }
 if(market==="aquis"){
  const [aq,eur,cb]=await Promise.all([readAquis(env,originalInventory,target.records,now),readEuronext(env,originalInventory,now),readCboe(env,fullInventory,target.records,now)]);
  return new Response(aquisHtml(scoped(aq),combinedCoverage(fullInventory,rows,eur,aq,cb,london,nordic)),{status:scoped(aq).length?200:503,headers:{"content-type":"text/html; charset=utf-8","cache-control":"no-store","x-content-type-options":"nosniff","content-security-policy":"default-src 'none'; style-src 'unsafe-inline'; frame-ancestors https://stocks.nordl.dev 'self'"}});
 }
 if(market==="euronext"){
  const [aq,eur,cb]=await Promise.all([readAquis(env,originalInventory,target.records,now),readEuronext(env,originalInventory,now),readCboe(env,fullInventory,target.records,now)]);
  return new Response(euronextHtml(scoped(eur),combinedCoverage(fullInventory,rows,eur,aq,cb,london,nordic)),{status:(scope?scoped(eur).length:eur.length||aq.length||rows.length||cb.length)?200:503,headers:{"content-type":"text/html; charset=utf-8","cache-control":"no-store","x-content-type-options":"nosniff","content-security-policy":"default-src 'none'; style-src 'unsafe-inline'; frame-ancestors https://stocks.nordl.dev 'self'"}});
 }
 const n=market?scoped(rows).filter(r=>r.mic===market).length:scoped(rows).length;
 return new Response(html(scoped(rows),market,s?.checkedAt,coverageCounts(fullInventory,rows),displayHealth(s,status,now,target.records.length,rows.length)),{status:n?200:503,headers:{"content-type":"text/html; charset=utf-8","cache-control":"no-store","x-content-type-options":"nosniff","content-security-policy":"default-src 'none'; style-src 'unsafe-inline'; frame-ancestors https://stocks.nordl.dev 'self'"}});
}};
