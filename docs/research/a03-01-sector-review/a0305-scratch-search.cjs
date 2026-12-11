// Run with node from repo root; no persistence or network.
const assert=require('node:assert/strict');
const api=require('../../../brand/global-search.js');
const records=[['medicine','Pharma & medtech','ZZMED'],['road','Construction','ZZROAD'],['aviation','Aviation','ZZAIR']].map(([name,sector,symbol])=>({id:'scratch:a03:'+name,name:'A03 Scratch '+name,sector,symbol,mic:'XOSL',market:'Oslo',priceStatus:'not_connected'}));
const rows=api.build({gridListings:{records}});
assert(records.every(r=>api.search(rows,r.id,'Company').length===1));
assert(records.every(r=>api.search(rows,r.name,'Company')[0]?.id===r.id));
assert.equal(api.search(rows,'Pharma & medtech','Company')[0]?.id,records[0].id);
assert.equal(api.build({gridListings:{records:[records[0],records[0]]}}).length,1);
assert.equal(api.build({gridListings:{records:[{...records[0],priceStatus:'missing'}]}}).length,0);
assert.equal(api.build({unlisted:{records:[{id:'scratch:unlisted',name:'A03 Scratch Unlisted'}]}}).length,0);
assert.equal(api.search(rows,'A03 Scratch','Instrument').length,0);
console.log('A03 scratch search contract: 7 checks; universal onboarding NOT verified');
