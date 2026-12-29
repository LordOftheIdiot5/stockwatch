import {test} from 'node:test';
import assert from 'node:assert/strict';
import {readFileSync as file} from 'node:fs';
import {createRequire} from 'node:module';
import {universe,companyIndex} from '../sw2/common-v2.js';
import {coverageRows,evidence} from '../sw2/issuer-v1.js';
const engine=createRequire(import.meta.url)('../brand/global-search.js');
const read=f=>JSON.parse(file(new URL('../data/'+f+'.json',import.meta.url)));
const d={issuersV1:read('company-directory-v1'),onboard:read('onboarding-registry'),listing:read('listing-coverage-v1'),grid:read('grid-listing-expansion-v1'),signals:read('signals'),fund:read('fundamentals-esef-v1'),sec:read('fundamentals-sec-v1')};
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
