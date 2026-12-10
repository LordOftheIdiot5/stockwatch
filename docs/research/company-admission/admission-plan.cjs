'use strict';
// Offline planning adapter. No filesystem writes, provider calls, runtime activation, or permission grants.
const {build}=require('../../../scripts/listing_enrichment_queue.cjs');
const VENUES=Object.freeze({XBRU:'Brussels',XPAR:'Paris',XAMS:'Amsterdam',XOSL:'Oslo',XDUB:'Dublin',XLIS:'Lisbon',XMIL:'Milan',XSTO:'Stockholm',XCSE:'Copenhagen',XHEL:'Helsinki'});
function validISIN(s){
 if(typeof s!=='string'||!/^[A-Z]{2}[A-Z0-9]{9}[0-9]$/.test(s))return false;
 return [...s.replace(/[A-Z]/g,c=>String(c.charCodeAt(0)-55))].reverse().reduce((sum,c,i)=>{const n=Number(c)*(i%2?2:1);return sum+(n>9?n-9:n)},0)%10===0;
}
function plan(inventory,grid){
 if(inventory?.records?.length!==500||inventory.summary?.listings!==500||grid?.schemaVersion!==1||grid.records?.length!==21||!Array.isArray(grid.postBenchmarkRecords)||grid.postBenchmarkRecords.length>100)throw Error('invalid frozen cohort or admission batch');
 const frozen=[...inventory.records,...grid.records],ids=new Set(frozen.map(r=>r.id)),isins=new Set(frozen.map(r=>r.isin).filter(Boolean));
 if(ids.size!==521||frozen.some(r=>typeof r.id!=='string'||!r.id))throw Error('invalid frozen listing identities');
 const records=[],rejected=[],seen=new Set(),seenISIN=new Set();
 for(const r of grid.postBenchmarkRecords){
  const reject=reason=>rejected.push({id:typeof r?.id==='string'?r.id:null,reason});
  if(!r||r.baselineMember!==false||r.benchmarkMember!==false||r.admissionStatus!=='owner_requested_research_listing'||r.identityStatus!=='exchange_reference_isin_confirmed'||!validISIN(r.isin)||typeof r.name!=='string'||!r.name.trim()||!/^[A-Z0-9]{4}$/.test(r.mic)||!/^[A-Za-z0-9.]+$/.test(r.symbol)||r.id!=='grid:'+r.mic+':'+r.symbol||r.priceStatus!=='not_connected'||r.priceDate!==null||r.financialEvidence!==null||!Array.isArray(r.secondaryListings)){reject('invalid_admission');continue;}
  const aliases=r.secondaryListings;
  if(aliases.some(x=>!x||x.isin!==r.isin||x.mic===r.mic||!/^[A-Z0-9]{4}$/.test(x.mic)||!/^[A-Za-z0-9.]+$/.test(x.symbol))||new Set(aliases.map(x=>x.mic+':'+x.symbol)).size!==aliases.length){reject('invalid_alias');continue;}
  if(ids.has(r.id)||isins.has(r.isin)||seen.has(r.id)||seenISIN.has(r.isin)){reject('duplicate_security_or_listing');continue;}
  seen.add(r.id);seenISIN.add(r.isin);
  const venue=VENUES[r.mic]||r.market;
  const row={id:r.id,name:r.name,venue,group:'post_benchmark_research',mic:r.mic,isin:r.isin,identityStatus:'isin_and_mic',priceStatus:'missing',priceDate:null,licensedHistory:false,newsRecords:0,fundamentalsAvailable:false,sector:r.sector||null,descriptionAvailable:false,operatingMetricsAvailable:false};
  const routed=build({summary:{listings:1},generated:inventory.generated,records:[row]}).records[0];
  const routes={identity:'scripts/gleif_isin_lei.py',price:routed.priceRoute==='euronext'?'scripts/euronext_free_display.py':null,historical_prices:routed.priceRoute==='euronext'?'scripts/euronext_archive_preflight.py':null,news:'scripts/news_universe.py',financials:'scripts/esef_filing_index.py',sector:null,description:null,operating:null};
  const tasks=Object.entries(routed.tasks).map(([kind,reviewStep])=>({id:r.id+'|'+kind,kind,reviewStep,existingAdapter:routes[kind],state:'review_only',executionAuthorized:false,collectionAuthorized:false,retentionAuthorized:false,publicationAuthorized:false}));
  for(const [kind,reviewStep] of Object.entries({issuer_identity:'verify_lei_and_issuer_scope',corporate_actions:'verify_effective_dates_and_share_basis',earnings_dividends:'verify_issuer_disclosure_and_ex_dates',contracts_capacity:'verify_orders_backlog_and_facility_events',briefing:'verify_financial_inputs_rights_and_edition_gate'}))tasks.push({id:r.id+'|'+kind,kind,reviewStep,existingAdapter:kind==='briefing'?'scripts/nordl_briefing_n48.py':null,state:'review_only',executionAuthorized:false,collectionAuthorized:false,retentionAuthorized:false,publicationAuthorized:false});
  records.push({id:r.id,isin:r.isin,mic:r.mic,name:r.name,issuerId:null,secondaryListings:aliases.map(x=>({mic:x.mic,symbol:x.symbol,isin:x.isin})),priceRoute:routed.priceRoute,benchmarkMember:false,tasks});
 }
 records.sort((a,b)=>a.id.localeCompare(b.id));rejected.sort((a,b)=>String(a.id).localeCompare(String(b.id))||a.reason.localeCompare(b.reason));
 return {schemaVersion:1,kind:'post_benchmark_enrichment_review_plan',frozenBenchmark:521,plannedListings:records.length,researchUniverse:521+records.length,records,rejected,executionAuthorized:false,notice:'Review proposals only. No collector activation, verified issuer ID, price observation, financial publication or rights grant.'};
}
module.exports={plan};
