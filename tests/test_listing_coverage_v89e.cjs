const {test}=require('node:test'),assert=require('node:assert/strict'),{build}=require('../scripts/audit_listing_coverage.cjs');
const data=()=>({watchlist:{tickers:[{ticker:'A.OL',sector:'Energy'}]},signals:{generated:'2026-11-19T20:00:00Z',companies:[]},targets:{targets:[{id:'XOSL:B',mic:'XOSL',isin:'NO0000000001'}]},expansion:{records:[]},issuer:{entities:[]},coverage:{records:[]},fundamentals:{companies:{}},operating:{companies:[]},news:[{id:'1',ticker:'A.OL',url:'https://example.com/a',published:'2026-11-18T00:00:00Z',relevance:'mentioned'},{id:'1',ticker:'A.OL',url:'https://example.com/a',published:'2026-11-18T00:00:00Z',relevance:'mentioned'},{id:'2',ticker:'B',url:'https://example.com/b',published:'2026-11-18T00:00:00Z',relevance:'strong'}]});
const inv=()=>({total:2,records:[{id:'A.OL',name:'Alpha',venue:'Oslo',status:'scanner',date:'2026-11-19'},{id:'ref:XOSL:B',name:'Beta',venue:'Oslo',status:'missing'}]});
test('coverage preserves listing IDs and deduplicates exact archive IDs without fuzzy joins',()=>{const v=build(inv(),data());assert.equal(v.summary.listings,2);assert.equal(v.summary.priced,1);assert.equal(v.summary.missingPrice,1);assert.equal(v.summary.isinAndMic,1);assert.equal(v.records[0].newsRecords,1);assert.equal(v.records[1].newsRecords,0);assert.equal(v.summary.fundamentals,0)});
test('invalid or future price dates cannot count as available',()=>{const i=inv();i.records[0].date='2026-11-20';assert.equal(build(i,data()).summary.priced,0)});
test('duplicated IDs fail closed',()=>{const i=inv();i.records[1]=i.records[0];assert.throws(()=>build(i,data()),/Duplicate/)});

test('registry editorial sector candidates are distinguished from existing categories',()=>{const d=data(),i=inv();d.expansion.records.push({mic:'XSTO',figi:'BBG000000001',sector:'Materials',sectorStatus:'editorial_candidate'});i.records.push({id:'registry:XSTO:BBG000000001',name:'Gamma',venue:'Stockholm',status:'missing'});i.total++;const v=build(i,d);assert.equal(v.summary.sector,2);assert.equal(v.summary.sectorEditorialCandidates,1);assert.equal(v.records[2].sectorStatus,'editorial_candidate');assert.equal(v.summary.priced,1);});

test('reviewed listings exclude legacy news and reject stale identity files',()=>{
 const d=data(),i=inv(),w=d.watchlist.tickers[0];
 Object.assign(w,{name:'Alpha Holding AB',isin:'NO0000000001',mic:'XOSL',securityEvidence:'https://example.invalid/security'});
 d.issuer.entities.push({...w,evidence:w.securityEvidence});
 Object.assign(i.records[0],{name:w.name,isin:w.isin,mic:w.mic});
 assert.equal(build(i,d).records[0].newsRecords,0);
 d.news[0].name=w.name;
 assert.equal(build(i,d).records[0].newsRecords,1);
 d.scanIdentity={matched:[{listingId:w.ticker,directoryName:'ALPHA 3 AB',figi:'BBG000000001'}]};
 assert.throws(()=>build(i,d),/Stale issuer/);
 d.scanIdentity.matched=[];
 d.issuer.entities[0].name='Former name';
 assert.throws(()=>build(i,d),/Stale issuer/);
});
