'use strict';
// Read-only compatibility check of exact existing routes, not admission or provider execution.
const fs=require('node:fs'),path=require('node:path'),crypto=require('node:crypto'),assert=require('node:assert/strict');
const blob=b=>crypto.createHash('sha1').update('blob '+b.length+'\0').update(b).digest('hex');
const root=path.resolve(__dirname,'../../..');
function read(p,h){const b=fs.readFileSync(p);assert.equal(blob(b),h,p);return b;}
read(path.join(root,'scripts/listing_enrichment_queue.cjs'),'d8c995d237655ff126291306b180d697c5702977');
read(path.join(root,'docs/research/a02-22-real-economy/canonical-routes.cjs'),'9422c5be6d3fb5c77b275caef7f914d584643470');
const {build}=require('../../../scripts/listing_enrichment_queue.cjs'),{EXTRA,route,extend,FLAGS}=require('../a02-22-real-economy/canonical-routes.cjs');
const a=JSON.parse(read(process.argv[2],'a5da83c0865c087ce484bcf92798161a1422b106')),b=JSON.parse(read(process.argv[3],'09079f37136c6933f711eea3ac809480fff0dc8b')),g=JSON.parse(read(process.argv[4],'ac6eb3431c4f3bdd53e288329204232ee34bb6ad'));
const caps=['identity','price','historical_prices','news','financials','sector','description','operating',...Object.keys(EXTRA)];
let n=0;function test(name,f){f();n++;console.log('PASS '+name);}
const rows=x=>[...x.records,...g.records],inv=x=>({generated:x.generated,summary:{listings:521},records:rows(x)}),q1=build(inv(a)),q2=build(inv(b));
test('exact retained input blobs and 521 stable unique listing IDs',()=>{assert.equal(a.records.length,500);assert.equal(g.records.length,21);assert.equal(new Set(rows(a).map(r=>r.id)).size,521);assert.deepEqual(rows(a).map(r=>r.id),rows(b).map(r=>r.id));});
test('existing eight queue routes on both retained vintages preserve identities',()=>{for(const q of [q1,q2]){assert.equal(q.listings,521);assert.deepEqual(q.records.map(r=>r.id),rows(a).map(r=>r.id));for(const r of q.records)assert.deepEqual(Object.keys(r.tasks),caps.slice(0,8));}});
function extra(q){return extend({originalCount:500,gridCount:21,rows:q.records.map((r,i)=>({id:r.id,cohort:i<500?'original500':'grid21',benchmarkMember:true,executionAuthorized:false,publicationAuthorized:false,slots:Object.fromEntries(caps.map(k=>[k,null]))}))});}
test('existing five supplemental routes produce 6773 applicable slots per retained vintage',()=>{for(const q of [q1,q2]){const e=extra(q);assert.equal(e.rows.length,521);for(const r of e.rows){assert.equal(r.routes.length,5);assert.ok(r.routes.every(v=>v.applicable===true&&Object.keys(FLAGS).every(k=>v[k]===false)));}assert.equal(q.records.length*8+e.rows.reduce((n,r)=>n+r.routes.length,0),6773);}});
test('no retained licensed history is promoted or fabricated',()=>{for(const [x,q] of [[a,q1],[b,q2]]){assert.equal(rows(x).filter(r=>r.licensedHistory===true).length,0);assert.ok(q.records.every(r=>r.tasks.historical_prices!=='licensed_history_present'));}});
test('duplicate identity and wrong benchmark shape rejected by existing contracts',()=>{const i=inv(a);assert.throws(()=>build({...i,records:[...i.records.slice(0,-1),i.records[0]]}),/Duplicate/);assert.throws(()=>extend({originalCount:500,gridCount:21,rows:[]}),/cohort count/);assert.throws(()=>route({id:'test',kind:'listed'},'unsupported'),/subject\/capability/);});
test('supplemental routes reject unbound or publication-authorized evidence',()=>{const subject={id:q1.records[0].id,kind:'listed'},e={subjectId:subject.id,capability:'issuer_identity',commit:'a'.repeat(40),blob:'b'.repeat(40),path:'test-only',recordId:'test-only',executionAuthorized:false,publicationAuthorized:true};assert.throws(()=>route(subject,'issuer_identity',[e]),/unbound evidence/);assert.throws(()=>route(subject,'issuer_identity',[{...e,publicationAuthorized:false,subjectId:'another'}]),/unbound evidence/);});
console.log(JSON.stringify({node:process.version,checks:n,benchmark:521,retainedVintages:2,applicableSlotsPerVintage:6773,licensedHistoryListings:0,providerCalls:0,admissionExecuted:false,scope:'native existing queue and supplemental route read-only compatibility; not lifecycle/runtime/provider acceptance'}));
