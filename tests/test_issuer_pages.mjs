import {test} from 'node:test';
import assert from 'node:assert/strict';
import {readFileSync as file} from 'node:fs';
import {createRequire} from 'node:module';
import {universe,companyIndex} from '../sw2/common-v2.js';
import {coverageRows} from '../sw2/issuer-v1.js';
const engine=createRequire(import.meta.url)('../brand/global-search.js');
const read=f=>JSON.parse(file(new URL('../data/'+f+'.json',import.meta.url)));
const d={issuersV1:read('company-directory-v1'),onboard:read('onboarding-registry'),listing:read('listing-coverage-v1'),grid:read('grid-listing-expansion-v1'),signals:read('signals'),fund:read('fundamentals-esef-v1'),sec:read('fundamentals-sec-v1')};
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
