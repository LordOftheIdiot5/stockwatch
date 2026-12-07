// CF01l dependency-injected R2/D1 metadata index; no production bindings.
import {createHash} from 'node:crypto';
const OBS=new Set(['eurostat-roro','usda-grain-indices','worldbank-port-traffic','unctad-connectivity','official-energy-macro','official-fx-macro','entsoe-open','twse-taiex','tpex-tpex','twse-formosa','esma-identity']);
const STAT=new Set(['housing-n77','housing-norway-n77','housing-uk-h93-compact','housing-sweden-n79','housing-denmark-n80','housing-netherlands-n85','housing-history-h109','housing-finland-h110','housing-mortgage-h113','housing-mortgage-h114','housing-geography-n77','materials-n77','mineral-facility-summary-n78','mineral-geography-n82']);
const ALL=new Set([...OBS,...STAT,'scanner-observations']);
const HEX=/^[a-f0-9]{64}$/;
const int=(x,max)=>Number.isSafeInteger(x)&&x>=0&&x<=max;
const day=x=>typeof x==='string'&&/^\d{4}-\d{2}-\d{2}$/.test(x)&&Number.isFinite(Date.parse(x))&&new Date(x).toISOString().slice(0,10)===x;
function fail(){throw Error('invalid_archive_receipt');}
export function archiveIndexPlan(key,bytes){
 const match=/^archive-verification\/v1\/(\d{4}-\d{2}-\d{2})\/([a-f0-9]{64})\.json$/.exec(key);
 if(!match||!day(match[1])||!bytes||!ArrayBuffer.isView(bytes)||bytes.byteLength<1||bytes.byteLength>65536)fail();
 const sha=createHash('sha256').update(bytes).digest('hex');
 if(sha!==match[2])throw Error('archive_receipt_hash_mismatch');
 const doc=JSON.parse(new TextDecoder('utf-8',{fatal:true}).decode(bytes));
 if(!doc||doc.schemaVersion!==1||doc.scope!=='private_archive_verification_metadata'||doc.publicPublication!==false||
 !/^[1-9][0-9]{0,20}$/.test(doc.runId)||typeof doc.runId!=='string'||!/^[1-9][0-9]{0,5}$/.test(doc.attempt)||typeof doc.attempt!=='string'||
 typeof doc.revision!=='string'||!/^[a-f0-9]{40}$/.test(doc.revision)||typeof doc.checkedAt!=='string'||!Number.isFinite(Date.parse(doc.checkedAt))||
 !/(?:Z|\+00:00)$/.test(doc.checkedAt)||doc.checkedAt.slice(0,10)!==match[1]||!Array.isArray(doc.datasets)||doc.datasets.length>64)fail();
 const rows=[],seen=new Set(),names=new Set(),scanner=new Set();
 let created=0,reused=0,totalBytes=0;
 for(const x of doc.datasets){
  if(!x||!ALL.has(x.dataset))fail();
  const partition=x.day??'';
  if(partition!==''&&(!day(partition)||partition>match[1]))fail();
  const unique=x.dataset+'|'+(x.dataset==='scanner-observations'?partition:'');
  if(seen.has(unique))fail();seen.add(unique);names.add(x.dataset);
  const stored=x.status==='created'||x.status==='already_present';
  if(stored){
   if(x.readbackVerified!==true||!int(x.bytes,64*1024*1024)||!x.bytes)fail();
   if(x.status==='created')created++;else reused++;
   totalBytes+=x.bytes;
  }else if(x.dataset!=='scanner-observations'||!['permission_pending','no_valid_observations'].includes(x.status)||x.readbackVerified!==false||x.bytes!==undefined)fail();
  if(x.dataset==='scanner-observations')scanner.add(x.status);
  for(const field of ['records','observations','series'])if(x[field]!==undefined&&!int(x[field],1000000))fail();
  for(const field of ['sourceDate','throughDate'])if(x[field]!==undefined&&(!day(x[field])||x[field]>match[1]))fail();
  if(STAT.has(x.dataset)&&(typeof x.sha256!=='string'||!HEX.test(x.sha256)))fail();
  rows.push([sha,x.dataset,partition,x.status,stored?x.bytes:null,x.records??null,x.observations??null,x.series??null,x.sourceDate??x.throughDate??null,STAT.has(x.dataset)?x.sha256:null]);
 }
 if(names.size!==ALL.size||doc.verifiedObjects!==created+reused||doc.verifiedBytes!==totalBytes||doc.createdObjects!==created||doc.reusedObjects!==reused||!Array.isArray(doc.scannerRetentionStatuses)||JSON.stringify([...scanner].sort())!==JSON.stringify(doc.scannerRetentionStatuses))fail();
 return {sha,run:[sha,doc.runId,doc.attempt,doc.revision,doc.checkedAt,key,created+reused,totalBytes,created,reused],rows};
}
// Read-only bounded adapter for receipts written by the existing Python producer.
// Do not widen the observation-store writer's key allowlist.
export function privateArchiveReceiptReader(bucket){
 if(!bucket||typeof bucket.get!=='function')throw Error('missing_private_bucket');
 return Object.freeze({async get(key){
  if(typeof key!=='string'||!/^archive-verification\/v1\/\d{4}-\d{2}-\d{2}\/[a-f0-9]{64}\.json$/.test(key))fail();
  const object=await bucket.get(key);
  if(!object)return null;
  if(!int(object.size,65536)||object.size<1)fail();
  const bytes=new Uint8Array(await object.arrayBuffer());
  if(bytes.byteLength!==object.size)fail();
  return bytes;
 }});
}
export async function indexArchiveReceipt(key,{store,db}){
 if(!store||typeof store.get!=='function'||!db||typeof db.batch!=='function'||typeof db.prepare!=='function')throw Error('private_bindings_required');
 if(typeof key!=='string'||!/^archive-verification\/v1\/\d{4}-\d{2}-\d{2}\/[a-f0-9]{64}\.json$/.test(key))fail();
 const p=archiveIndexPlan(key,await store.get(key));
 const runSql='INSERT INTO nordl_archive_verification_runs VALUES (?,?,?,?,?,?,?,?,?,?) ON CONFLICT(receipt_sha) DO NOTHING';
 const datasetSql='INSERT INTO nordl_archive_verification_datasets VALUES (?,?,?,?,?,?,?,?,?,?) ON CONFLICT(receipt_sha,dataset,partition_day) DO NOTHING';
 const batch=[db.prepare(runSql).bind(...p.run),...p.rows.map(r=>db.prepare(datasetSql).bind(...r))];
 const result=await db.batch(batch);
 if(!Array.isArray(result)||result.length!==batch.length||result.some(r=>r.success!==true))throw Error('archive_index_batch_failed');
 return {status:'indexed',verifiedObjects:p.run[6],verifiedBytes:p.run[7],datasetRows:p.rows.length,publicPublication:false};
}
