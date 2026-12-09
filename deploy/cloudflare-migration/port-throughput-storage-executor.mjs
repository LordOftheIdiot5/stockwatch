// Internal-only execution core; no fetch route, Worker config, scheduler or credentials.
// Requires trusted bindings with independently verified target IDs and explicit write approval.
// node:crypto compatibility is needed by the existing archive receipt parser.
import {archiveIndexPlan} from "../../scripts/nordl-archive-index-cf01.mjs";
import {preparePortCanary,validateCanaryApproval,TARGET} from "./port-throughput-canary-preflight.mjs";
import {retrievePortVersion} from "./port-throughput-current.mjs";
import {EXPECTED_SCHEMA} from "./port-throughput-storage-schema.mjs";
const RUN="receipt_sha,run_id,attempt,revision,checked_at,object_key,verified_objects,verified_bytes,created_objects,reused_objects";
const DATA="receipt_sha,dataset,partition_day,status,verified_bytes,records,observations,series,source_date,object_sha";
const COLS="content_sha,object_key,dataset,byte_count,observations,series,through_date,first_indexed_check,response_sha,source_url,license";
const TABLE="nordl_port_archive_versions_v2";
const TOKEN=/'(?:''|[^'])*'|"(?:""|[^"])*"|[A-Za-z_][A-Za-z_0-9]*|\d+|\s+|[^\s]/g;
function tokens(s){if(typeof s!=="string"||s.length>32768)throw Error("schema-sql");const t=s.match(TOKEN).filter(x=>!/^\s+$/.test(x)).map(x=>/^[\x27"]/.test(x)?x:x.toLowerCase());if(t.slice(2,5).join(" ")==="if not exists")t.splice(2,3);return JSON.stringify(t);}
async function all(db,sql,args=[]){const r=await db.prepare(sql).bind(...args).all();if(r?.success!==true||!Array.isArray(r.results))throw Error("d1-query");return r.results;}
async function schema(db){
 const actual=await all(db,"SELECT type,name,tbl_name,sql FROM sqlite_master WHERE substr(name,1,7)!='sqlite_' AND substr(name,1,4)!='_cf_' ORDER BY name");
 const want=EXPECTED_SCHEMA.map(sql=>{const m=/^CREATE (TABLE|INDEX) (\w+)(?: ON (\w+))?/.exec(sql);return [m[1].toLowerCase(),m[2],m[3]||m[2],tokens(sql)];}).sort((a,b)=>a[1].localeCompare(b[1]));
 const got=actual.map(r=>[r.type,r.name,r.tbl_name,tokens(r.sql)]).sort((a,b)=>a[1].localeCompare(b[1]));
 if(JSON.stringify(got)!==JSON.stringify(want))throw Error("expanded-schema-required");
}
async function bounded(bucket,key,max){
 const obj=await bucket.get(key);
 if(obj===null)return null;
 if(!obj||obj.key!==key||!Number.isInteger(obj.size)||obj.size<1||obj.size>max||!obj.body)throw Error("r2-metadata");
 const out=new Uint8Array(obj.size),reader=obj.body.getReader();let n=0;
 try{for(;;){const {done,value}=await reader.read();if(done)break;if(!(value instanceof Uint8Array)||n+value.byteLength>out.length)throw Error("r2-bound");out.set(value,n);n+=value.byteLength;}}
 finally{try{await reader.cancel();}finally{reader.releaseLock();}}
 if(n!==out.length)throw Error("r2-bound");
 return out;
}
function tuples(rows,cols){return rows.map(r=>cols.split(",").map(k=>r[k]));}
async function verifyReceipt(bucket,db,approval){
 const digest=approval.archiveReceiptSha;
 const day=approval.archiveReceiptCheckedAt.slice(0,10);
 const key="archive-verification/v1/"+day+"/"+digest+".json";
 const raw=await bounded(bucket,key,65536);
 const plan=archiveIndexPlan(key,raw);
 if(plan.sha!==digest||new Date(plan.run[4]).toISOString()!==approval.archiveReceiptCheckedAt)throw Error("archive-receipt-time");
 const run=await all(db,"SELECT "+RUN+" FROM nordl_archive_verification_runs WHERE receipt_sha=? LIMIT 2",[digest]);
 const rows=await all(db,"SELECT "+DATA+" FROM nordl_archive_verification_datasets WHERE receipt_sha=? ORDER BY dataset,partition_day LIMIT 65",[digest]);
 const order=a=>[...a].sort((x,y)=>x[1].localeCompare(y[1])||x[2].localeCompare(y[2]));
 if(JSON.stringify(tuples(run,RUN))!==JSON.stringify([plan.run])||JSON.stringify(order(tuples(rows,DATA)))!==JSON.stringify(order(plan.rows)))throw Error("archive-receipt-index-mismatch");
 return plan.rows.length;
}
export function writeGate(approval,write,at){
 validateCanaryApproval(approval,at);
 if(!write||write.scope!=="single-port-version-storage-write"||write.contentSha256!==approval.contentSha256||write.archiveReceiptSha!==approval.archiveReceiptSha||write.expiresAt!==approval.expiresAt||write.bucket!==TARGET.bucket||write.databaseId!==TARGET.databaseId||write.bindingInventoryVerified!==true)throw Error("storage-write-not-approved");
}
function verifyBytes(actual,want){if(!actual||actual.length!==want.length||actual.some((v,i)=>v!==want[i]))throw Error("archive-readback-mismatch");}
async function persist(bucket,db,c,checkedAt,gate){
 const i=c.plan.index;
 const expected={content_sha:c.contentSha256,object_key:c.objectKey,dataset:i.dataset,byte_count:c.bytes.length,observations:i.observations,series:i.series,through_date:i.throughDate,first_indexed_check:checkedAt,response_sha:c.responseSha256,source_url:i.sourceUrl,license:i.license};
 const row=await all(db,"SELECT "+COLS+" FROM "+TABLE+" WHERE content_sha=? LIMIT 2",[c.contentSha256]);
 if(row.length>1)throw Error("duplicate-index");
 const prior=await bounded(bucket,c.objectKey,1500000);
 let putAttempts=0,created=0,insertAttempts=0,indexed=0;
 if(row.length&&!prior)throw Error("index-without-object");
 if(prior)verifyBytes(prior,c.bytes);
 else{
  gate();putAttempts=1;
  const result=await bucket.put(c.objectKey,c.bytes,{onlyIf:new Headers({"If-None-Match":"*"}),httpMetadata:{contentType:"application/json"},customMetadata:{dataset:i.dataset,publicpublication:"false",sha256:c.contentSha256}});
  created=result===null?0:1;
  verifyBytes(await bounded(bucket,c.objectKey,1500000),c.bytes);
 }
 if(!row.length){
  gate();insertAttempts=1;
  const r=await db.prepare("INSERT INTO "+TABLE+" ("+COLS+") VALUES (?,?,?,?,?,?,?,?,?,?,?) ON CONFLICT(content_sha) DO NOTHING").bind(...COLS.split(",").map(k=>expected[k])).run();
  if(r?.success!==true||![0,1].includes(r.meta?.changes))throw Error("version-insert");
  indexed=r.meta.changes;
 }
 const v=await retrievePortVersion(bucket,db,c.contentSha256);
 if(Object.keys(expected).filter(k=>k!=="first_indexed_check"&&k!=="response_sha").some(k=>v.index[k]!==expected[k]))throw Error("version-index-mismatch");
 if(indexed&&(v.index.first_indexed_check!==checkedAt||v.index.response_sha!==c.responseSha256))throw Error("version-provenance-mismatch");
 return {putAttempts,objectsCreated:created,insertAttempts,versionsCreated:indexed,readbackVerified:true};
}
// No public endpoint may call this function. A trusted operator controls write approval,
// budget evidence and binding inventory. Receipt content and index are verified independently.
export async function executePortStorageCanary({bucket,db,snapshot,fetcher,approval,writeApproval,clock=()=>new Date().toISOString()}){
 const gate=()=>writeGate(approval,writeApproval,clock());
 gate();
 if(!bucket||typeof bucket.get!=="function"||typeof bucket.put!=="function"||!db||typeof db.prepare!=="function")throw Error("private-bindings-required");
 await schema(db);
 const receiptRows=await verifyReceipt(bucket,db,approval);
 gate();
 const checkedAt=clock();
 const {candidate,receipt}=await preparePortCanary(snapshot,fetcher,approval,{checkedAt,clock});
 gate();
 const first=await persist(bucket,db,candidate,checkedAt,gate);
 gate();
 const repeat=await persist(bucket,db,candidate,checkedAt,gate);
 if(repeat.putAttempts||repeat.insertAttempts)throw Error("duplicate-write-attempt");
 await schema(db);
 return {scope:"single-port-version-storage-canary",contentSha256:receipt.contentSha256,responseSha256:receipt.responseSha256,observations:receipt.observations,series:receipt.series,bytes:receipt.bytes,expandedSchemaVerified:true,ordinaryArchiveReceiptVerified:true,ordinaryArchiveReceiptRows:receiptRows,first,repeat,productionWrites: first.objectsCreated+first.versionsCreated,publicPublication:false,pointerWrites:0};
}

// Read-only readiness RPC helper. Binding identity is still verified by deployed configuration.
// No provider acquisition, writes, pointer mutation or receipt payload returned.
export async function inspectPortStorageReadiness(bucket,db,at=new Date().toISOString()){
 await schema(db);
 const rows=await all(db,"SELECT receipt_sha,checked_at FROM nordl_archive_verification_runs ORDER BY checked_at DESC LIMIT 1");
 if(rows.length===0)return {status:"ordinary-receipt-missing",expandedSchemaVerified:true,storageWrites:0};
 const row=rows[0], t=Date.parse(row.checked_at), now=Date.parse(at);
 if(!Number.isFinite(t)||!Number.isFinite(now)||!/^[a-f0-9]{64}$/.test(row.receipt_sha))throw Error("invalid-latest-receipt");
 const receiptCheckedAt=new Date(t).toISOString();
 const base={expandedSchemaVerified:true,receiptSha:row.receipt_sha,receiptCheckedAt,storageWrites:0};
 if(t<=Date.parse("2026-12-08T19:42:00.000Z"))return {...base,status:"pre-expansion-receipt"};
 if(t>now||now-t>86400000)return {...base,status:"receipt-outside-window"};
 const receiptRows=await verifyReceipt(bucket,db,{archiveReceiptSha:row.receipt_sha,archiveReceiptCheckedAt:receiptCheckedAt});
 return {...base,status:"readiness-verified",ordinaryArchiveReceiptRows:receiptRows};
}
