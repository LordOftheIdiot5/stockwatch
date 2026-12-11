'use strict';
const fs=require('node:fs'),crypto=require('node:crypto'),zlib=require('node:zlib'),assert=require('node:assert/strict');
const KEY='MCowBQYDK2VwAyEAku009K4taK+8+mXpa1yp4NpSowmCPVDvNGy8v+Wwtz4=';
const canon=x=>x===null||typeof x==='string'||typeof x==='boolean'||Number.isFinite(x)?x:Array.isArray(x)?x.map(canon):x&&typeof x==='object'?Object.fromEntries(Object.keys(x).sort().map(k=>[k,canon(x[k])])):(()=>{throw Error('canonical')})();
const bytes=x=>Buffer.from(JSON.stringify(canon(x)));
const caps=['identity','price','historical_prices','news','financials','sector','description','operating','issuer_identity','corporate_actions','earnings_dividends','contracts_capacity','briefing'];
const digest=x=>crypto.createHash('sha256').update(bytes(x)).digest('hex');
function read(file){
 const raw=fs.readFileSync(file);assert(raw.length<20000);assert.equal(crypto.createHash('sha1').update('blob '+raw.length+'\0').update(raw).digest('hex'),'3c05fc00bf729e9031491038273cb96f9075e461');assert.equal(crypto.createHash('sha256').update(raw).digest('hex'),'506a68666226a55f16a0da1f937940abc041ed2dc3d52e6ee1d052be2cd2116b');
 const f=JSON.parse(raw);assert.equal(f.encoding,'gzip+base64');assert.equal(f.publicKey,KEY);
 const e=JSON.parse(zlib.gunzipSync(Buffer.from(f.payload,'base64'),{maxOutputLength:1000000})),b=e.body;
 assert(crypto.verify(null,bytes(b),crypto.createPublicKey({key:Buffer.from(KEY,'base64'),type:'spki',format:'der'}),Buffer.from(e.signature,'base64')));
 assert.equal(b.scope,'scratch_a03_lifecycle_snapshots');assert.equal(b.benchmarkCount,521);assert.equal(b.executionAuthorized,false);assert.equal(b.publicationAuthorized,false);
 assert.deepEqual(b.snapshots.map(s=>s.label),['admitted_before_updates','first_cycle','second_cycle']);assert.deepEqual(b.snapshots.map(s=>s.generation),[3,4,5]);
 const ids=b.snapshots[0].subjects.map(r=>r.id);assert.equal(new Set(ids).size,3);
 for(const [i,s] of b.snapshots.entries()){
  assert.deepEqual(s.counts,{listed:523,unlisted:1,tasks:39,cycles:i});
  assert.deepEqual(s.subjects.map(r=>r.id),ids);assert.equal(s.registryGeneration,3);assert.equal(s.revisionCount,i===2?184:0);assert.match(s.revisionDigest,/^[a-f0-9]{64}$/);
  for(const k of ['journalDigest','registryDigest','projectionDigest'])assert.match(s[k],/^[a-f0-9]{64}$/);
  assert.equal(Object.keys(s.states).length,3);for(const id of ids)assert.deepEqual(Object.keys(s.states[id]).sort(),caps.slice().sort());
  assert(s.subjects.filter(r=>r.kind==='listed').every(r=>r.priceStatus==='missing'));
  assert.equal(s.work.executionAuthorized,false);assert.equal(s.work.groups.length,26);assert.equal(new Set(s.work.groups.map(g=>g.id)).size,26);assert.equal(s.work.held.length,0);
  const members=s.work.groups.flatMap(g=>g.memberTaskIds);assert.equal(members.length,35);assert.equal(new Set(members).size,35);
  const applicable=ids.flatMap(id=>caps.filter(c=>s.states[id][c]!=='not_applicable').map(c=>digest([id,c])));assert.deepEqual(members.slice().sort(),applicable.slice().sort());
  assert(s.work.groups.every(g=>g.executionAuthorized===false&&g.id===digest([g.scope,g.subject,g.capability])));
 }
 assert.equal(b.snapshots[2].retained.routeCount,6773);assert.equal(b.snapshots[2].retained.changedRows,151);
 const news=b.snapshots[2].work.groups.find(g=>g.capability==='news'&&g.status==='rights_revoked');assert(news&&news.memberTaskIds.length===2);
 return b;
}
if(require.main===module)console.log(JSON.stringify(read(process.argv[2])));
module.exports={read};
