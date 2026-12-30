import {test} from 'node:test';
import assert from 'node:assert/strict';
import {readFileSync as file} from 'node:fs';
import {createRequire} from 'node:module';
import {universe,companyIndex} from '../sw2/common-v2.js';
import {coverageRows,evidence,annualReports,reportedFigures} from '../sw2/issuer-v1.js';
const engine=createRequire(import.meta.url)('../brand/global-search.js');
const read=f=>JSON.parse(file(new URL('../data/'+f+'.json',import.meta.url)));
const d={issuersV1:read('company-directory-v1'),onboard:read('onboarding-registry'),listing:read('listing-coverage-v1'),grid:read('grid-listing-expansion-v1'),signals:read('signals'),fund:read('fundamentals-esef-v1'),sec:read('fundamentals-sec-v1')};

test('ESEF calculates only same-scope ratios and keeps missing values distinct from zero',()=>{
 const row=d.fund.companies[0], id=row.listingIds[0];
 const metrics={assets:"100",equity:"-30",cash:"0",operatingIncome:"-5",revenue:"40",netIncome:"1"};
 function ratios(fields={},patch={},extra={}){
   const fund={...d.fund,...extra,companies:[{...row,metrics:{...metrics,...fields},...patch}]};
   return annualReports({...d,fund}).get(id)?.ratios?.map(x=>x.percent);
 }
 assert.deepEqual(ratios(),[-30,0,-12.5]);
 assert.deepEqual(ratios({assets:"0"}),[-12.5]);
 assert.deepEqual(ratios({assets:"-1",revenue:"0"}),[]);
 for(const change of [{revenue:"-1"},{insuranceRevenue:"20"},{revenueFromContracts:"50"}])
   assert.deepEqual(ratios(change),[-30,0]);
 assert.deepEqual(ratios({},{metrics:{assets:"20",equity:"5",parentEquity:"3",netIncome:"1"}}),[25]);
 assert.deepEqual(ratios({},{metrics:{assets:"20",equity:"5",netIncome:"1",revenueFromContracts:"5",operatingIncome:"2"}}),[25]);
 for(const extra of [{currency:"ZZZ"},{units:{cash:"USD"}},{conflictingFacts:["cash"]},{review:"pending"},{scope:"segment"}])
   assert.deepEqual(ratios({},extra),[]);
 assert.deepEqual(ratios({},{},{conflict:true}),[]);
 assert.deepEqual(ratios({},{filings:[{...row.filings[0],currency:"CAD"}]}),[]);
 assert.equal(ratios({},{consolidationVerified:true}),undefined);
 assert.equal(ratios({cash:"NaN"}),undefined);
 assert.deepEqual(annualReports(d).get("NVDA").ratios,[]);
});
const feeds={gridResults:read('grid-financial-evidence-n55c'),extraResults:read('grid-company-updates-n57d'),quarterResults:read('fundamentals')};
const figures=(id,override={})=>reportedFigures({...d,...feeds,...override},id);
test('reported releases stay on their exact listing, separate from annual statements',()=>{
 const ids=[...feeds.gridResults.rows,...feeds.extraResults.additionalFinancials].map(x=>x.listingId)
   .concat(Object.keys(feeds.quarterResults.companies));
 assert.equal(new Set(ids).size,12);
 const annual=annualReports(d);
 for(const id of ids){
   assert.ok(figures(id)?.metrics.length,id);
   assert.equal(annual.has(id),id==='grid:XNYS:CLF',id);
 }
 for(const id of ['registry:XSTO:BBG000BCH127','VOLV','NVDA','unlisted:1x','grid:XZAG:KODT'])assert.equal(figures(id),null);
 for(const id of ['ref:XOSL:EQNR','grid:XKRX:298040'])assert.equal(figures(id).published,null);
 assert.equal(figures('VOLV-B.ST').metrics.at(-1).unit,'SEK/share');
 assert.equal(figures('grid:XKRX:267260').source,'Yonhap · secondary source');
 assert.equal(figures('grid:XETR:ENR').scope,'Grid Technologies segment');
 assert.equal(figures('NKT.CO').metrics.at(-1).value,-468);
});
test('reject conflicting releases, identity drift and unreviewed sources or units',()=>{
 const doc=feeds.gridResults,row=doc.rows[0],id=row.listingId;
 const change=(patch,other={})=>figures(id,{gridResults:{...doc,rows:[{...row,...patch}]},...other});
 for(const patch of [{source:row.source+'?next=bad'},{source:doc.rows[1].source},{source:'javascript:alert(1)'},
    {end:'2026-09-31'},{published:'2025-10-29'},{scope:'Segment'},{period:'Q3 2026'},{private:true},
    {metrics:[['Revenue',true,'EURm']]},{metrics:[['Revenue',1,'USDm']]},{metrics:[...row.metrics,row.metrics[0]]}])
   assert.equal(change(patch),null);
 assert.equal(change({},{extraResults:{...feeds.extraResults,additionalFinancials:[row]}}),null);
 assert.equal(change({},{gridResults:{...doc,rows:[row,row]}}),null);
 assert.equal(change({},{gridResults:{...doc,restricted:true}}),null);
 assert.equal(change({},{onboard:{...d.onboard,signed:false}}),null);
 for(const patch of [{mic:'XABC'},{isin:null},{name:'Other issuer'},{listingIds:[id,id]}]){
   const companies=d.issuersV1.companies.map(c=>c.id===id?{...c,...patch}:c);
   assert.equal(change({},{issuersV1:{...d.issuersV1,companies}}),null);
 }
 const metrics=change({metrics:[['Revenue',0,'EURm'],['New orders',null,'EURm']]}).metrics;
 assert.deepEqual(metrics.map(m=>m.value),[0,null]);
 const q=feeds.quarterResults,key='VOLV-B.ST',r=q.companies[key];
 for(const patch of [{sourceUrl:q.companies['NOVO-B.CO'].sourceUrl},{currency:'USD'},{metrics:{eps:'1'}},{metrics:{eps:Infinity}}])
   assert.equal(figures(key,{quarterResults:{...q,companies:{[key]:{...r,...patch}}}}),null);
});

test('every retained annual report joins only to its reporting listings',()=>{
 const reports=annualReports(d);
 for(const [kind,doc] of [['esef',d.fund],['sec',d.sec]])for(const row of doc.companies){
  for(const id of row.listingIds){
   assert.equal(reports.get(id)?.kind,kind,id);
   assert.deepEqual(reports.get(id)?.filings,row.filings);
  }
 }
 assert.equal(reports.has('ref:XHEL:STE A'),false);
 assert.ok(reports.has('ref:XHEL:STERV'));
 assert.equal(reports.get('registry:XCSE:BBG000BP3TK2').filings[0].published,null);
});
test('invalid provenance, duplicate and competing annual reports fail closed',()=>{
 const row=d.fund.companies[0], id=row.listingIds[0], source=row.filings[0];
 const rejected=(change,more={})=>{
   const fund={...d.fund,companies:[{...row,...change}]};
   assert.equal(annualReports({...d,fund,...more}).has(id),false);
 };
 for(const change of [{listingIds:[id,id]},{listingIds:[id,'NVDA']},{issuerLei:'00000000000000000000'},
     {periodStart:row.periodEnd},{currency:'usd'},{metrics:{...row.metrics,assets:null}},
     {filings:[]},{filings:[source,source]},{private:true},{consolidationVerified:true}])rejected(change);
 for(const change of [{available:'2999-02-01'},{published:'2025-02-31'},{published:'2020-01-01'},
     {url:source.url.replace(row.issuerLei,'529900329VS14ZIML164')},{url:source.url.replace('org/','org.invalid/')}])
   rejected({filings:[{...source,...change}]});
 rejected({},{onboard:{...d.onboard,signed:false}});
 rejected({},{issuersV1:{...d.issuersV1,payloadHash:'bad'}});
 for(const other of [row,{...row,listingIds:['ref:XHEL:STERV']},{...d.fund.companies[1],listingIds:[id]}])
   rejected({},{fund:{...d.fund,companies:[row,other]}});
 rejected({},{sec:{...d.sec,companies:[{...d.sec.companies[0],listingIds:[id]}]}});
});
test('price history requires one comparable audited series for the selected listing',()=>{
 const u={id:"A",issuer:{id:"A",kind:"listed",members:[],listingIds:["A","A.B"]},mic:"XNAS",isin:"US67066G1040",
   c:{spark:[1,2],currency:"USD",date:"2025-11-05"},ms:{previous:{date:"2025-11-03",close:1}}};
 const row={ticker:"A",mic:u.mic,isin:u.isin,currency:"USD",source:"Example",adjusted:false,adjustmentBasis:"raw",
   sourceUrl:"https://example.org",licenseReference:"https://example.org/terms",
   observations:2,first:"2025-11-03",last:"2025-11-04"};
 const audit={generated:"2025-11-05T12:00:00Z",licensedEquityHistory:{series:1,status:"available",details:[row]}};
 const has=(priceCoverage,listing=u)=>coverageRows(listing,[],evidence(listing,{priceCoverage})).find(([k])=>k==="Price history")[1];
 assert.equal(has(),false);
 assert.equal(has(audit),true);
 for(const generated of ["2025-11-04T12:00:00Z","2025-02-31T12:00:00Z","2999-01-01T00:00:00Z",null])assert.equal(has({...audit,generated}),false);
 assert.equal(has(audit,{...u,id:"A.B"}),false);
 for(const change of [{observations:1},{observations:3},{ticker:"B"},{isin:"US0000000001"},{mic:"XNYS"},{currency:"EUR"},
    {first:row.last},{last:"2025-02-30"},{last:"2025-11-06"},{adjustmentBasis:"unknown"},{adjusted:true},{private:true},{status:"display_only"},{stale:true},{publicRawRedistribution:false},{revoked:true},{displayOnly:true},{redistributionPermitted:false},{licenseReference:null},{sourceUrl:"javascript:alert(1)"}]){
   assert.equal(has({...audit,licensedEquityHistory:{...audit.licensedEquityHistory,details:[{...row,...change}]}}),false,JSON.stringify(change));
 }
 for(const change of [{status:"withheld"},{status:"display_only"},{series:2,details:[row,row]}]){
   assert.equal(has({...audit,licensedEquityHistory:{...audit.licensedEquityHistory,...change}}),false);
 }
 const {ticker,...ref}=row;
 const references={status:"available",series:1,details:[{...ref,listingId:"A",adjusted:true,adjustmentBasis:"split_only"}]};
 assert.equal(has({generated:audit.generated,licensedReferenceHistory:references}),true);
 assert.equal(has({...audit,licensedReferenceHistory:references}),false);
 assert.equal(has(audit,{...u,kind:"unlisted"}),null);
});
test('all companies have exact search, profile, comparison and research identities',()=>{
 const companies=companyIndex(d),listings=universe(d),all=universe(d,true);
 const results=engine.build(d).filter(x=>x.kind==='Company');
 assert.equal(results.length,d.onboard.companyCoverage.total);
 assert.equal(components(results),companies.length);
 function components(rows){return new Set(rows.map(r=>r.id)).size;}
 assert.equal(listings.length,companies.flatMap(c=>c.listingIds).length);
 assert.equal(components(all),listings.length+d.onboard.companyCoverage.unlisted);
 for(const r of companies){
  const u=all.find(x=>x.id===r.id);
  assert.ok(u,r.id);
  const hits=engine.search(results,r.id,'Company');
  assert.equal(hits[0].href,r.profile,r.name);
  assert.equal(hits[0].id,r.id);
  assert.equal(coverageRows(u,[],{}).length,13);
  if(r.kind==='unlisted'){
   assert.equal(coverageRows(u,[],{}).filter(x=>x[1]===null).length,4);
   assert.ok(!u.c&&!u.ms&&!listings.some(x=>x.id===r.id));
  }
  for(const id of r.listingIds){
   const l=listings.find(x=>x.id===id);
   assert.equal(l.issuer.id,r.id);
   if(l.c)assert.equal(l.c.ticker,id);
  }
 }
});
test('mixed generations, duplicates and extra signal-only companies cannot enter the directory',()=>{
 for(const patch of [x=>x.generation++,x=>x.payloadHash='x',x=>x.companies.pop(),x=>x.companies[0]=x.companies[1]]){
  const issuersV1=structuredClone(d.issuersV1);patch(issuersV1);
  assert.equal(companyIndex({...d,issuersV1}),null);
 }
 const rows=universe({...d,signals:{companies:[{ticker:'GHOST'}]}});
 assert.ok(!rows.some(x=>x.id==='GHOST'));
 for(const c of d.issuersV1.companies.filter(c=>c.kind==='listed'))assert.ok(rows.some(x=>x.id===c.id));
});
