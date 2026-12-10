'use strict';
const assert=require('node:assert/strict');
const {plan}=require('./admission-plan.cjs');
function run(base,grid){
 let count=0;
 function check(name,fn){fn();count++;return name;}
 const results=[];
 const c=grid.postBenchmarkRecords[0], runWith=records=>plan(base,{...grid,postBenchmarkRecords:records});
 const p=runWith([c]);
 results.push(check('frozen benchmark',()=>{assert.equal(p.frozenBenchmark,521);assert.equal(p.researchUniverse,522);assert.equal(p.plannedListings,1);}));
 results.push(check('thirteen work categories',()=>{assert.equal(p.records[0].tasks.length,13);assert.equal(new Set(p.records[0].tasks.map(t=>t.id)).size,13);}));
 results.push(check('no authority',()=>{assert.equal(p.executionAuthorized,false);assert.ok(p.records[0].tasks.every(t=>!t.executionAuthorized&&!t.collectionAuthorized&&!t.retentionAuthorized&&!t.publicationAuthorized));}));
 results.push(check('issuer not fabricated',()=>assert.equal(p.records[0].issuerId,null)));
 results.push(check('Brussels route and Athens alias',()=>{assert.equal(p.records[0].priceRoute,'euronext');assert.equal(p.records[0].secondaryListings[0].mic,'XATH');}));
 results.push(check('deterministic replay',()=>assert.deepEqual(runWith([c]),p)));
 results.push(check('duplicate replay',()=>{const q=runWith([c,c]);assert.equal(q.plannedListings,1);assert.equal(q.rejected[0].reason,'duplicate_security_or_listing');}));
 for(const [name,bad] of Object.entries({wrongISIN:{...c,isin:'BE0974303358'},wrongAlias:{...c,secondaryListings:[{...c.secondaryListings[0],isin:'DE000ENER6Y0'}]},duplicateAlias:{...c,secondaryListings:[c.secondaryListings[0],c.secondaryListings[0]]},prematurePrice:{...c,priceDate:'2026-12-10'},prematureFinancials:{...c,financialEvidence:'international'},benchmarkOverride:{...c,benchmarkMember:true},identityOverride:{...c,identityStatus:'candidate'},idMismatch:{...c,id:'grid:XATH:CENER'},missingAliasArray:{...c,secondaryListings:null},frozenSecurity:{...c,isin:grid.records[0].isin,secondaryListings:[]}}))results.push(check(name,()=>{const q=runWith([bad]);assert.equal(q.plannedListings,0);assert.equal(q.rejected.length,1);}));
 results.push(check('invalid inventory count',()=>assert.throws(()=>plan({...base,summary:{listings:499}},grid))));
 results.push(check('duplicate frozen ID',()=>assert.throws(()=>plan({...base,records:[...base.records.slice(0,499),base.records[0]]},grid))));
 results.push(check('bounded batch',()=>assert.throws(()=>runWith(Array(101).fill(c)))));
 results.push(check('empty admission batch',()=>assert.equal(runWith([]).researchUniverse,521)));
 return {count,results};
}
module.exports={run};
if(require.main===module){
 const fs=require('node:fs'),path=require('node:path'),root=path.resolve(__dirname,'../../..');
 const read=p=>JSON.parse(fs.readFileSync(path.join(root,p),'utf8'));
 console.log(JSON.stringify(run(read('data/listing-coverage-v1.json'),read('data/grid-listing-expansion-v1.json'))));
}
