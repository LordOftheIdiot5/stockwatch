import test from 'node:test';
import {spawnSync} from 'node:child_process';
import {webcrypto} from 'node:crypto';
import assert from 'node:assert/strict';
import {readSecCandidatePage as read} from '../worker/investors/sec-archive.js';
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
