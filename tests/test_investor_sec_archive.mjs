import test from 'node:test';
import {spawnSync} from 'node:child_process';
import {webcrypto} from 'node:crypto';
import assert from 'node:assert/strict';
import {DatabaseSync} from 'node:sqlite';
import {readSecCandidatePage as read,investorEvidenceSchema,investorEvidenceJournal} from '../worker/investors/sec-archive.js';
globalThis.crypto ??= webcrypto;
const notice='As-filed candidates using a contemporary FIGI mapping; historical identity, amendments and manager overlap unresolved. No holdings totals or public redistribution.';
const source='https://www.sec.gov/data-research/sec-markets-data/form-13f-data-sets';
const meta={url:'https://www.sec.gov/files/datastandardsinnovation/data/form-13f-data-sets/01jun2026-31aug2026_form13f.zip',sha256:'a'.repeat(64),bytes:123};
const mappingObservedAt='2026-11-20T01:00:00+00:00',listingId='XNAS:TEST';
const row={listingId,accession:'a',sourceRowKey:'row1',managerCIK:'0000000001',filingDate:'2026-08-01',reportPeriod:'2026-06-30',form:'13F-HR',amendmentType:'',sourceFIGI:'TESTFIGI',matchLevels:['figi'],reportedValue:'100',valueUnit:'USD',reportedQuantity:'10',quantityType:'SH',putCall:'',otherManagerReferencePresent:false,classification:'shareRowsWithoutOption',historicalIdentityVerified:false};
const sha=async b=>Array.from(new Uint8Array(await crypto.subtle.digest('SHA-256',b)),n=>n.toString(16).padStart(2,'0')).join('');
async function fixture({rows=[row,{...row,sourceRowKey:'row2',classification:'optionRows',putCall:'PUT',otherManagerReferencePresent:true}],changeDoc={},changeReceipt={},changeItem={},duplicate=false}={}){
 const objects=new Map(),gets=[];
 const doc={schemaVersion:1,source,sourceArchive:meta,mappingObservedAt,listingId,records:rows,notice,publicPublication:false,...changeDoc};
 const bytes=new TextEncoder().encode(JSON.stringify(doc)),digest=await sha(bytes);
 const objectKey='sec13f-candidates/v1/listings/'+listingId+'/'+digest+'.json';
 objects.set(objectKey,bytes);
 const receipt={schemaVersion:1,sourceArchive:meta,mappingObservedAt,candidateRows:rows.length,verifiedHoldings:0,objects:[{key:objectKey,sha256:digest,bytes:bytes.length,...changeItem}],notice,publicPublication:false,status:'readback_verified',...changeReceipt};
 if (duplicate) receipt.objects.push(receipt.objects[0]);
 const encoded=new TextEncoder().encode(JSON.stringify(receipt)),receiptKey='sec13f-candidates/v1/receipts/'+await sha(encoded)+'.json';
 objects.set(receiptKey,encoded);
 let entitlement={source_id:'sec',adapter_id:'stockwatch-sec13f-candidates-v1',collection_allowed:1,retention_allowed:1},reads=0;
 const db={prepare(sql){assert.match(sql,/^SELECT /);return {bind(id){assert.equal(id,entitlement?.source_id==='second'?'second':'sec');return {first:async()=>{reads++;return entitlement}}}}}};
 const bucket={async get(k){gets.push(k);const b=objects.get(k);return b?{key:k,size:b.length,arrayBuffer:async()=>b.buffer}:null}};
 return {args:{db,bucket,flag:'1',sourceId:'sec',receiptKey,listingId,limit:1},objectKey,objects,gets,reads:()=>reads,revoke(){entitlement=null},patchGrant(p){entitlement={...entitlement,...p}}};
}
test('disabled and wrong entitlement never read R2',async()=>{
 assert.deepEqual(await read({flag:'0'}),{status:'blocked',candidates:[],next:null,verifiedHoldings:0});
 for (const change of [{source_id:'other'},{adapter_id:'wrong'},{retention_allowed:0},{collection_allowed:0},{collection_allowed:true}]) {
   const f=await fixture();
   f.patchGrant(change);
   assert.equal((await read(f.args)).status,'blocked');
   assert.equal(f.gets.length,0);
 }
});
test('private receipt and listing validated, cursor bound, options never promoted',async()=>{
 const f=await fixture();const a=await read(f.args);assert.equal(a.status,'candidate_page');assert.equal(a.verifiedHoldings,0);assert.equal(a.candidates[0].verifiedHolding,false);assert.ok(a.candidates[0].reasons.includes('historical_identity_unverified'));assert.deepEqual(a.candidates,[{ordinal:1,classification:'candidate_only',verifiedHolding:false,reasons:['historical_identity_unverified','manager_mapping_review']}]);assert.ok(a.next);assert.equal(f.gets.length,2);assert.equal(f.reads(),2);
 assert.match(a.next,/^1:[a-f0-9]{64}$/);
 assert.deepEqual(Object.keys(a).sort(),['candidates','next','status','verifiedHoldings']);
 const b=await read({...f.args,cursor:a.next});assert.equal(b.next,null);assert.equal(b.candidates[0].ordinal,2);assert.ok(b.candidates[0].reasons.includes('not_plain_shares'));assert.ok(b.candidates[0].reasons.includes('manager_overlap_unresolved'));
 await assert.rejects(read({...f.args,cursor:a.next,listingId:'XNAS:OTHER'}),/cursor/);
});
test('checksums fail closed on same-length tampering',async()=>{
 const f=await fixture();const b=f.objects.get(f.objectKey).slice();b[0]^=1;f.objects.set(f.objectKey,b);await assert.rejects(read(f.args),/integrity/);
 const t=await fixture();const r=t.objects.get(t.args.receiptKey).slice();r[0]^=1;t.objects.set(t.args.receiptKey,r);await assert.rejects(read(t.args),/integrity/);
});
test('reject arbitrary path, public archive, mismatched receipt and listing',async()=>{
 const f=await fixture();await assert.rejects(read({...f.args,receiptKey:'unrelated/private.json'}),/request/);assert.equal(f.gets.length,0);
 for(const bad of [{changeReceipt:{publicPublication:true}},{changeReceipt:{verifiedHoldings:1}},{changeDoc:{publicPublication:true}},{changeDoc:{mappingObservedAt:'2027-01-01T00:00:00Z'}},{changeItem:{sha256:'b'.repeat(64)}}]){const t=await fixture(bad);await assert.rejects(read(t.args));}
});
test('reject duplicates, invalid date, historical identity promotion and invalid cursor',async()=>{
 for(const rows of [[row,row],[{...row,filingDate:'2026-99-01'}],[{...row,historicalIdentityVerified:true}]]){const f=await fixture({rows});await assert.rejects(read(f.args));}
 const f=await fixture();await assert.rejects(read({...f.args,cursor:JSON.stringify([f.args.receiptKey,listingId,999])}),/cursor/);
});
test('oversized listing is rejected before reading listing object',async()=>{
 const f=await fixture({changeItem:{bytes:5*1024*1024}});await assert.rejects(read(f.args),/reader budget/);assert.equal(f.gets.length,1);
});
test('revocation during read returns no candidates',async()=>{
 const f=await fixture(),bucket=f.args.bucket;await assert.doesNotReject(async()=>{
 const a=await read({...f.args,bucket:{async get(k){const v=await bucket.get(k);if(k===f.objectKey)f.revoke();return v}}});assert.equal(a.status,'blocked');assert.deepEqual(a.candidates,[]);assert.equal(a.verifiedHoldings,0);
 });
});

test('reject malformed identity fields and non-string listing request',async()=>{
 for(const rows of [[{...row,sourceFIGI:{untrusted:'value'}}],[{...row,sourceFIGI:'x'.repeat(33)}],[{...row,managerCIK:'not-a-cik'}],[{...row,matchLevels:['figi','figi']}]]){const f=await fixture({rows});await assert.rejects(read(f.args),/candidate row/);}
 const f=await fixture();await assert.rejects(read({...f.args,listingId:['XNAS:TEST']}),/request/);assert.equal(f.gets.length,0);
});

test('invalid page or cursor cannot select storage keys',async()=>{
 const f=await fixture();
 const {next}=await read(f.args);
 for (const limit of [0,1.1,41,'1']) await assert.rejects(read({...f.args,limit}),/request/);
 const changed=await fixture({rows:[row]});
 await assert.rejects(read({...changed.args,cursor:next}),/cursor/);
 assert.deepEqual(changed.gets,[]);
 f.patchGrant({source_id:'second'});
 await assert.rejects(read({...f.args,sourceId:'second',cursor:next}),/cursor/);
 assert.deepEqual(f.gets,[f.args.receiptKey,f.objectKey]);
});

test('every page requires current entitlement and validates off-page rows',async()=>{
 const f=await fixture();
 const {next}=await read(f.args);
 f.patchGrant({retention_allowed:0});
 assert.deepEqual(await read({...f.args,cursor:next}),{status:'blocked',next:null,candidates:[],verifiedHoldings:0});
 assert.equal(f.gets.length,2);
 for (const patch of [{managerCIK:'000'},{classification:'verified'},{valueUnit:'NOK'},
   {putCall:'CALL'},{reportedValue:'-2'},{reportedQuantity:'NaN'},{managerName:'test'}]) {
   const bad=await fixture({rows:[row,{...row,sourceRowKey:'r2',...patch}]});
   await assert.rejects(read(bad.args),/candidate row/);
 }
});

test('receipt references, exact source and coverage must agree',async()=>{
 for (const options of [{duplicate:true},{changeReceipt:{candidateRows:3}},
   {changeReceipt:{notice:'verified'}},{changeReceipt:{mappingObservedAt:'2026-02-31T00:00:00Z'}},
   {changeReceipt:{sourceArchive:{...meta,url:meta.url.replace('01jun','02jun')}}},
   {changeDoc:{sourceArchive:{...meta,bytes:125}}},{changeDoc:{source:'wrong'}},
   {changeDoc:{listingId:'XNAS:OTHER'}},{changeItem:{bytes:123}}]) {
   const f=await fixture(options);
   await assert.rejects(read(f.args));
 }
 const f=await fixture();
 await assert.rejects(read({...f.args,listingId:'XNYS:OTHER'}),/absent/);
 assert.deepEqual(f.gets,[f.args.receiptKey]);
});

test('missing object, wrong key, oversized receipt and truncated body fail closed',async()=>{
 const f=await fixture();
 for (const result of [null,{key:'other',size:1},{size:65537},{size:6,arrayBuffer:async()=>new ArrayBuffer(5)}]) {
   await assert.rejects(read({...f.args,bucket:{get:async()=>result}}),/size|integrity/);
 }
 assert.equal(f.reads(),4);
});

// D1 subset backed by real, isolated SQLite. Restart by reloading only table
// rows into a new in-memory connection, never touching a local database file.
function rehearsal(t, previous) {
  const sql=new DatabaseSync(':memory:');
  t.after(()=>sql.close());
  for (const ddl of investorEvidenceSchema) sql.exec(ddl);
  if (previous) {
    for (const table of ['private_investor_evidence','private_investor_revocations']) {
      for (const saved of previous.sql.prepare('SELECT * FROM '+table).all()) {
        const args=Object.values(saved);
        sql.prepare('INSERT INTO '+table+' VALUES ('+args.map(()=>'?').join(',')+')').run(...args);
      }
    }
  }
  const journal=investorEvidenceJournal({
    prepare(query) {
      const stmt=sql.prepare(query);
      return {bind(...params) {
        return {
          async run(){return {meta:{changes:stmt.run(...params).changes}}},
          async first(){return stmt.get(...params)??null}
        };
      }};
    }
  });
  return {sql,journal};
}
const recorded='2026-06-07T01:02:03Z';
const grant={sourceId:'source-1',rightsId:'grant-1',privateReview:true,retention:true,
  validFrom:'2026-06-01T00:00:00Z',validUntil:'2026-07-01T00:00:00Z'};
const position={evidenceId:'event-1',revision:1,previousDocument:null,documentId:'a'.repeat(64),rowNumber:3,
  holderId:'holder-1',issuerId:'issuer-1',securityId:'security-1',role:'nominee_custodian',kind:'holding',
  transactionId:null,shares:'123456789012345678.0001',eventDate:'2026-05-31',publishedAt:'2026-06-06T02:00:00Z',
  review:'pending',sourceId:grant.sourceId,rightsId:grant.rightsId};
const correction={...position,revision:2,documentId:'b'.repeat(64),previousDocument:position.documentId,
  publishedAt:'2026-06-07T00:00:00Z',review:'reviewed',shares:'25'};
const purchase={...position,evidenceId:'event-2',rowNumber:4,role:'direct_registered',kind:'buy',transactionId:'trade-1'};

test('journal restarts preserve exact opaque citation, role, precision and replay keys',async t=>{
  const first=rehearsal(t);
  assert.equal(await first.journal.record(position,grant,recorded),'recorded');
  const {journal,sql}=rehearsal(t,first);
  assert.equal(await journal.record(position,grant,'2026-06-08T00:00:00Z'),'duplicate');
  const restored=await journal.latest(position.evidenceId,grant,recorded);
  assert.deepEqual({...restored},{...position,recordedAt:recorded,
    validFrom:grant.validFrom,validUntil:grant.validUntil});
  assert.equal(sql.prepare('SELECT count(*) n FROM private_investor_evidence').get().n,1);
  assert.equal(await journal.latest('event-5',grant,recorded),null);
});

test('journal rejects conflicting versions and broken lineage and never resurrects withdrawals',async t=>{
  const first=rehearsal(t);
  const {journal}=first;
  const put=e=>journal.record(e,grant,recorded);
  await assert.rejects(put(correction),/conflicting/);
  await put(position);
  await assert.rejects(put({...position,shares:'666'}),/conflicting/);
  await assert.rejects(put({...position,evidenceId:'event-15'}),/conflicting/);
  for(const change of [{previousDocument:'f'.repeat(64)},{revision:3},{holderId:'holder-3'},
    {issuerId:'issuer-2'},{securityId:'security-2'},{role:'manager'},
    {publishedAt:'2026-06-05T02:00:00Z'},{role:'direct_registered',kind:'sale',transactionId:'trade-4'}]){
    await assert.rejects(put({...correction,...change}),/conflicting/);
  }
  assert.equal(await put(correction),'recorded');
  assert.equal((await journal.latest(position.evidenceId,grant,recorded)).shares,'25');
  const withdrawn={...correction,revision:3,previousDocument:correction.documentId,
    documentId:'c'.repeat(64),review:'withdrawn'};
  await put(withdrawn);
  const next=rehearsal(t,first).journal;
  assert.equal(await next.record(position,grant,recorded),'duplicate');
  assert.equal((await next.latest(position.evidenceId,grant,recorded)).review,'withdrawn');
  await assert.rejects(next.record({...correction,revision:4,previousDocument:withdrawn.documentId,
    documentId:'d'.repeat(64)},grant,recorded),/conflicting/);
});

test('journal expiry blocks reads and writes and revocation survives restart',async t=>{
  const first=rehearsal(t);
  const {journal}=first;
  await journal.record(position,grant,recorded);
  for(const g of [{...grant,privateReview:1},{...grant,retention:false},{...grant,rightsId:'grant-2'},
    {...grant,sourceId:'source-9'},{...grant,validUntil:'2099-01-01T00:00:00Z'}]){
    assert.equal(await journal.latest(position.evidenceId,g,recorded),null);
    await assert.rejects(journal.record(purchase,g,recorded));
  }
  for(const at of [grant.validUntil,'2026-05-31T23:59:59Z']){
    assert.equal(await journal.latest(position.evidenceId,grant,at),null);
    await assert.rejects(journal.record(position,grant,at),/rights/);
  }
  await journal.revoke(grant.sourceId,grant.rightsId);
  const next=rehearsal(t,first).journal;
  await next.revoke(grant.sourceId,grant.rightsId);
  assert.equal(await next.latest(position.evidenceId,grant,recorded),null);
  for(const e of [position,correction,purchase]) await assert.rejects(next.record(e,grant,recorded),/revoked/);
});

test('journal keeps position, buy and sale separate, with no second transaction under another key',async t=>{
  const {journal}=rehearsal(t);
  const sale={...purchase,evidenceId:'event-3',transactionId:'trade-2',rowNumber:5,kind:'sale'};
  for(const e of [position,purchase,sale]){
    await journal.record(e,grant,recorded);
    assert.equal((await journal.latest(e.evidenceId,grant,recorded)).kind,e.kind);
  }
  await assert.rejects(journal.record({...purchase,evidenceId:'event-4',rowNumber:6},grant,recorded),/conflicting/);
  for(const change of [{transactionId:null},{role:'manager'},{shares:'0.0'},{kind:'holding'},{kind:'gift'}]){
    await assert.rejects(journal.record({...purchase,...change},grant,recorded),/invalid/);
  }
});

test('journal rejects unbounded, identifying or malformed inputs before persistence',async t=>{
  const {journal,sql}=rehearsal(t);
  for(const change of [{raw:'text'},{name:'placeholder'},{holderId:'INV001'},{securityId:'security-none'},
    {issuerId:'issuer-0'},{shares:1},{shares:'-1'},{rowNumber:0},{review:'public'},
    {eventDate:'2026-02-29'},{eventDate:'2026-06-07'},{publishedAt:'2026-06-08T00:00:00Z'},
    {documentId:'https://example.org'},{previousDocument:position.documentId}]){
    await assert.rejects(journal.record({...position,...change},grant,recorded),/invalid/);
  }
  assert.equal(sql.prepare('SELECT count(*) n FROM private_investor_evidence').get().n,0);
});

test('exact Python prepare() byte stream interoperates on two pages with multiple listings',async()=>{
 // Import the unchanged producer under Python -B. Synthetic rows only, no persistence.
 const producer=`
import base64,json,sys
sys.path.insert(0,'scripts')
from sec13f_candidate_r2 import prepare
row,meta,stamp=json.load(sys.stdin)
a=row['listingId']
b='XNAS:OTHER'
rows=[row,dict(row,sourceRowKey='row2',putCall='PUT',classification='optionRows',
               otherManagerReferencePresent=True,form='13F-HR/A',amendmentType='RESTATEMENT'),
      dict(row,listingId=b,sourceRowKey='row3')]
summary={'counts':{'matchedRows':3},'matchedListings':2,'verifiedHoldings':0,
         'listingCounts':{a:{'matchedRows':2},b:{'matchedRows':1}}}
objects,receipt=prepare(rows,summary,meta,stamp)
print(json.dumps([receipt[0],{k:base64.b64encode(raw).decode() for k,raw in [*objects,receipt]}]))
`;
 const run=spawnSync(process.platform==='win32'?'python':'python3',['-B','-c',producer],{
   encoding:'utf8',cwd:new URL('../',import.meta.url),timeout:15000,input:JSON.stringify([row,meta,mappingObservedAt])
 });
 assert.equal(run.status,0,run.stderr);
 const [receiptKey,data]=JSON.parse(run.stdout);
 const f=await fixture(),calls=[];
 const bucket={get:async key=>{
   calls.push(key);
   const bytes=Uint8Array.from(Buffer.from(data[key],'base64'));
   return {key,size:bytes.length,arrayBuffer:async()=>bytes.buffer};
 }};
 const args={...f.args,bucket,receiptKey};
 const first=await read(args);
 assert.ok(first.next);
 const second=await read({...args,cursor:first.next});
 assert.equal(second.next,null);
 assert.equal(first.candidates[0].ordinal,1);
 assert.deepEqual(second.candidates,[{ordinal:2,classification:'candidate_only',verifiedHolding:false,
   reasons:['historical_identity_unverified','manager_overlap_unresolved','amendment_or_form_review',
            'not_plain_shares','manager_mapping_review']}]);
 assert.deepEqual(calls,[receiptKey,calls[1],receiptKey,calls[1]]);
 assert.ok(calls[1].includes('/'+listingId+'/'));
 assert.equal(f.reads(),4);
});
