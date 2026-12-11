'use strict';
// Research-only normalization and routing; no provider calls or writes.
const KINDS=Object.freeze(['identity','price','historical_prices','news','financials','sector','description','operating','issuer_identity','corporate_actions','earnings_dividends','contracts_capacity','briefing']);
const PINS=Object.freeze({baseline:'a5da83c0865c087ce484bcf92798161a1422b106',grid:'ac6eb3431c4f3bdd53e288329204232ee34bb6ad',queue:'d8c995d237655ff126291306b180d697c5702977'});
const extra={issuer_identity:'review_legal_issuer',corporate_actions:'review_security_lifecycle',earnings_dividends:'review_calendar',contracts_capacity:'review_primary_contract_evidence',briefing:'review_edition_input'};
const authority=()=>({admissionAuthorized:false,executionAuthorized:false,collectionAuthorized:false,retentionAuthorized:false,derivedResearchAuthorized:false,publicationAuthorized:false,commercialRedistributionAuthorized:false});
function registry(a,b,queue){
 if(a.records.length!==500||b.records.length!==21||a.summary.listings!==500||b.baselineCount!==500||b.records.some(r=>r.baselineMember!==false))throw Error('cohort mismatch');
 const old=a.records.map(r=>({...r,cohort:'original500',sourceBlob:PINS.baseline,benchmarkMember:true,sourceSymbol:r.symbol??null}));
 const venues=new Map();for(const r of old){if(!venues.has(r.mic))venues.set(r.mic,new Set());venues.get(r.mic).add(r.venue);}
 const grid=b.records.map(r=>({...r,cohort:'grid21',sourceBlob:PINS.grid,benchmarkMember:true,sourceSymbol:r.symbol,venue:venues.get(r.mic)?.size===1?[...venues.get(r.mic)][0]:r.market,group:'grid-expansion',figi:null,licensedHistory:false,newsRecords:0,fundamentalsAvailable:false,descriptionAvailable:!!r.description,operatingMetricsAvailable:false}));
 const rows=[...old,...grid];const ids=new Set();for(const r of rows){if(typeof r.id!=='string'||!r.id||ids.has(r.id)||!r.mic||!r.name)throw Error('identity collision/missing');ids.add(r.id);}
 const routed=queue.build({generated:a.generated,summary:{listings:rows.length},records:rows});
 const repeated=new Map();for(const r of rows)if(r.isin){if(!repeated.has(r.isin))repeated.set(r.isin,[]);repeated.get(r.isin).push(r.id);}
 return {schemaVersion:1,sourcePins:PINS,originalCount:old.length,gridCount:grid.length,rows:rows.map((r,i)=>({id:r.id,name:r.name,cohort:r.cohort,benchmarkMember:true,sourceBlob:r.sourceBlob,mic:r.mic,sourceSymbol:r.sourceSymbol,isin:r.isin??null,figi:r.figi??null,identityStatus:r.identityStatus??null,entityId:null,identityAdmission:'unverified_review_reference',sharedIsinClaims:r.isin?repeated.get(r.isin).length:0,priceRoute:routed.records[i].priceRoute,slots:slots(routed.records[i].tasks,true),...authority()})),productionAuthorized:false};
}
function slots(existing,listed){
 if(listed&&(!existing||KINDS.slice(0,8).some(k=>typeof existing[k]!=='string')))throw Error('queue shape');
 return Object.fromEntries(KINDS.map(k=>{const notApplicable=!listed&&['price','historical_prices','corporate_actions','earnings_dividends'].includes(k);return [k,{state:notApplicable?'not_applicable':'requires_review',adapter: notApplicable?null:listed&&KINDS.slice(0,8).includes(k)?'listing_enrichment_queue.cjs':null,route: notApplicable?null:listed&&KINDS.slice(0,8).includes(k)?existing[k]:extra[k]??'requires_unlisted_adapter',executionAuthorized:false}]}));
}
module.exports={KINDS,PINS,registry,slots};
