import test from 'node:test';
import assert from 'node:assert/strict';
import {readFileSync} from 'node:fs';
import {createRequire} from 'node:module';
import {arrivals} from '../sw2/company-arrivals.js';
import {connections} from '../sw2/company-intelligence.js';
import {universe,companyIndex} from '../sw2/common-v2.js';
const read=path=>JSON.parse(readFileSync(new URL('../data/'+path+'.json',import.meta.url)));
const issuersV1=read('company-directory-v1'),onboard=read('onboarding-registry');
const companies=issuersV1.companies;
const {graph}=createRequire(import.meta.url)('../company-network-v84.js');
const links=read('company-relationships'),owners=read('issuer-investments');

test('only active companies with real dates in this release are new for 30 days',()=>{
  const [a,b,c]=companies;
  const now=Date.parse('2026-12-16T00:00:00Z');
  const history={schema:1,generation:onboard.generation,payloadHash:onboard.payloadHash,
    addedAt:{[a.id]:'2026-11-16T00:00:01Z',[b.id]:'2026-11-16T00:00:00Z',[c.id]:'2027-01-01T00:00:00Z',
      GHOST:'2026-12-01T00:00:00Z'}};
  const data={issuersV1,onboard,history};
  assert.deepEqual([...arrivals(data,now).keys()],[a.id]);
  assert.equal(arrivals(data,now+1000).size,0);
  assert.equal(arrivals({...data,history:{...history,generation:0}},now),null);
  assert.equal(arrivals({...data,history:{...history,payloadHash:'wrong'}},now),null);
});
test('directional map requires a reviewed disclosure and an exact identifier',()=>{
  const nv=companies.find(c=>c.id==='NVDA');
  const list=connections(nv,companies,{owners},graph(links));
  assert.ok(list.some(x=>x.id==='CRWV'));
  assert.ok(list.some(x=>!x.outgoing&&x.type==='supplies'));
  assert.ok(list.every(x=>x.url.startsWith('https://')));
  const other={...nv,id:'DIFFERENT',members:[],listingIds:['DIFFERENT']};
  assert.deepEqual(connections(other,[other],{owners},graph(links)),[]);
  for(const patch of [{evidenceStatus:'review_candidate'},{sourceUrl:'javascript:void(0)'},{actualCashFlow:true}]){
    const altered={...links,relationships:links.relationships.map(x=>({...x,...patch}))};
    assert.deepEqual(connections(nv,companies,{owners},graph(altered)),[]);
  }
  const investment=connections(companies.find(c=>c.id==='WAWI.OL'),companies,{owners},graph(links));
  assert.ok(investment.some(r=>r.type==='reported ownership'&&!r.outgoing));
});
test('a later generation projects once to Stocks, New companies and main directory without a price',()=>{
  const generation=onboard.generation+1, coverage={...onboard.companyCoverage,generation};
  coverage.listed++;coverage.total++;
  const addition={id:'FIXTURE',kind:'listed',listingIds:['FIXTURE'],members:['listing:XNAS:FIXTURE'],
    name:'Local fixture',sector:'Example',mic:'XNAS',aliases:[]};
  const now='2026-12-16T11:00:00Z';
  const d={issuersV1:{...issuersV1,generation,coverage,companies:[...companies,addition]},
    onboard:{...onboard,generation,companyCoverage:coverage},
    history:{schema:1,generation,payloadHash:onboard.payloadHash,addedAt:{FIXTURE:now}}};
  assert.equal(companyIndex(d).length,companies.length+1);
  const rows=universe(d,true);
  const matches=rows.filter(x=>x.id==='FIXTURE');
  assert.equal(matches.length,1);assert.equal(matches[0].sector,'Example');assert.equal(matches[0].c,null);
  assert.ok(arrivals(d,Date.parse(now)).has('FIXTURE'));
  assert.equal(new Set(rows.map(r=>r.issuer.id)).size,companies.length+1);
  assert.ok(rows.filter(r=>r.kind==='unlisted').every(u=>!u.c&&!u.ms));
});
