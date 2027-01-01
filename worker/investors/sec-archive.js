// Private reader only. Caller supplies a trusted source and pinned receipt key.
// Deliberately unregistered. No routes, schedules, writes or holding projections.
const ADAPTER='stockwatch-sec13f-candidates-v1';
const SOURCE='https://www.sec.gov/data-research/sec-markets-data/form-13f-data-sets';
const RECEIPT=/^sec13f-candidates\/v1\/receipts\/([a-f0-9]{64})\.json$/;
const LISTING=/^X(?:NAS|NYS|ASE):[A-Z0-9.-]{1,24}$/;
const OBJECT=/^sec13f-candidates\/v1\/listings\/(X(?:NAS|NYS|ASE):[A-Z0-9.-]{1,24})\/([a-f0-9]{64})\.json$/;
const ARCHIVE='https://www.sec.gov/files/datastandardsinnovation/data/form-13f-data-sets/01jun2026-31aug2026_form13f.zip';
const NOTICE='As-filed candidates using a contemporary FIGI mapping; historical identity, amendments and manager overlap unresolved. No holdings totals or public redistribution.';
const FIELDS=new Set('listingId accession sourceRowKey managerCIK filingDate reportPeriod form amendmentType sourceFIGI matchLevels reportedValue valueUnit reportedQuantity quantityType putCall otherManagerReferencePresent classification historicalIdentityVerified'.split(' '));
const MAX_RECEIPT_BYTES=65536,MAX_LISTING_BYTES=4*1024*1024,MAX_ROWS=100000;
const digest=async bytes=>Array.from(new Uint8Array(await crypto.subtle.digest('SHA-256',bytes)),x=>x.toString(16).padStart(2,'0')).join('');
const nonempty=(s,max=240)=>typeof s==='string'&&s.length>0&&s.length<=max&&!/[\u0000-\u001f\u007f]/.test(s);
function validDate(s){
 if(typeof s!=='string'||!/^\d{4}-\d{2}-\d{2}$/.test(s))return false;
 const t=Date.parse(s+'T00:00:00Z');
 return Number.isFinite(t)&&new Date(t).toISOString().slice(0,10)===s;
}

function exact(record, keys) {
  return !!record && typeof record==='object' && !Array.isArray(record)
    && Object.keys(record).length===keys.length && keys.every(key=>Object.hasOwn(record,key));
}

function validMappingTime(s) {
  return typeof s==='string' && validDate(s.slice(0,10))
    && /^\d{4}-\d\d-\d\dT(?:[01]\d|2[0-3]):[0-5]\d:[0-5]\d(?:\.\d{1,6})?(Z|[+-]\d\d:\d\d)$/.test(s)
    && Number.isFinite(Date.parse(s));
}

function archiveValid(a) {
  return exact(a,['url','sha256','bytes']) && a.url===ARCHIVE
    && typeof a.sha256==='string' && /^[a-f0-9]{64}$/.test(a.sha256)
    && Number.isSafeInteger(a.bytes) && a.bytes>0 && a.bytes<=200*1024*1024;
}

async function verifiedJson(bucket,key,sha,max,expected) {
  const object=await bucket.get(key);
  if (!object || (object.key!==undefined && object.key!==key)
      || !Number.isSafeInteger(object.size) || object.size<1 || object.size>max
      || (expected!==undefined && object.size!==expected)) throw Error('SEC object size or availability');
  const bytes=await object.arrayBuffer();
  if (bytes.byteLength!==object.size || await digest(bytes)!==sha) throw Error('SEC object integrity failure');
  // prepare() emits compact UTF-8. Reject duplicate keys, never echo parse fragments.
  try {
    const text=new TextDecoder('utf-8',{fatal:true,ignoreBOM:true}).decode(bytes);
    const record=JSON.parse(text);
    if (JSON.stringify(record)!==text) throw Error();
    return record;
  } catch { throw Error('invalid SEC object encoding'); }
}

const common=['schemaVersion','notice','publicPublication','sourceArchive','mappingObservedAt'];
function validHeader(record,fields) {
  return exact(record,common.concat(fields)) && record.schemaVersion===1
    && record.publicPublication===false && record.notice===NOTICE
    && archiveValid(record.sourceArchive) && validMappingTime(record.mappingObservedAt);
}

function validateReceipt(r) {
  if (!validHeader(r,['status','verifiedHoldings','objects','candidateRows'])
      || r.status!=='readback_verified' || r.verifiedHoldings!==0
      || !Number.isSafeInteger(r.candidateRows) || r.candidateRows>MAX_ROWS
      || !Array.isArray(r.objects) || !r.objects.length || r.objects.length>50
      || r.candidateRows<r.objects.length) throw Error('invalid SEC receipt');
  const listings=new Map();
  for (const item of r.objects) {
    const m=typeof item?.key==='string' && item.key.match(OBJECT);
    if (!m || !exact(item,['key','sha256','bytes']) || item.sha256!==m[2]
        || !Number.isSafeInteger(item.bytes) || item.bytes<1 || item.bytes>32000000
        || listings.has(m[1])) throw Error('invalid SEC receipt object');
    listings.set(m[1],item);
  }
  return listings;
}

const decimal=s=>nonempty(s,64) && /^\d+(?:\.\d+)?(?:E[+-]\d+)?$/.test(s);
function validRow(r,listingId) {
  if (!r || Object.keys(r).length!==FIELDS.size || Object.keys(r).some(k=>!FIELDS.has(k))
      || r.listingId!==listingId || r.historicalIdentityVerified!==false
      || !nonempty(r.accession) || !nonempty(r.sourceRowKey)
      || !nonempty(r.managerCIK,10) || !/^\d+$/.test(r.managerCIK) || Number(r.managerCIK)===0
      || !nonempty(r.sourceFIGI,32) || !validDate(r.filingDate) || !validDate(r.reportPeriod)
      || r.reportPeriod>r.filingDate || !['13F-HR','13F-HR/A'].includes(r.form)
      || typeof r.otherManagerReferencePresent!=='boolean' || !nonempty(r.quantityType,24)
      || typeof r.putCall!=='string' || typeof r.amendmentType!=='string'
      || r.valueUnit!==(r.filingDate>='2023-01-03'?'USD':'thousand USD')
      || !decimal(r.reportedValue) || !decimal(r.reportedQuantity)
      || !Array.isArray(r.matchLevels) || !r.matchLevels.length || r.matchLevels.length>3
      || new Set(r.matchLevels).size!==r.matchLevels.length
      || r.matchLevels.some(x=>!['figi','compositeFIGI','shareClassFIGI'].includes(x))) return false;
  const expected=['PUT','CALL'].includes(r.putCall)?'optionRows':
    !r.putCall && r.quantityType==='SH'?'shareRowsWithoutOption':
    !r.putCall && r.quantityType==='PRN'?'principalRows':'otherRows';
  return r.classification===expected;
}

function validateListing(doc,receipt,listingId) {
  if (!validHeader(doc,['source','listingId','records']) || doc.source!==SOURCE
      || doc.listingId!==listingId || doc.sourceArchive.sha256!==receipt.sourceArchive.sha256
      || doc.sourceArchive.bytes!==receipt.sourceArchive.bytes
      || doc.mappingObservedAt!==receipt.mappingObservedAt
      || !Array.isArray(doc.records) || !doc.records.length
      || doc.records.length>receipt.candidateRows-(receipt.objects.length-1)
      || (receipt.objects.length===1 && doc.records.length!==receipt.candidateRows))
    throw Error('invalid SEC listing');
  const seen=new Set();
  for (const row of doc.records) {
    if (!validRow(row,listingId)) throw Error('invalid SEC candidate row');
    const k=JSON.stringify([row.accession,row.sourceRowKey]);
    if (seen.has(k)) throw Error('duplicate SEC candidate row');
    seen.add(k);
  }
}

// Consistency token, not authorization. Recheck access for every page.
async function cursorFor(binding,offset) {
  return offset+':'+await digest(new TextEncoder().encode(JSON.stringify([...binding,offset])));
}

async function cursorOffset(cursor,binding) {
  if (cursor===null) return 0;
  const match=typeof cursor==='string' && cursor.match(/^([1-9]\d{0,4}):[a-f0-9]{64}$/);
  if (!match || await cursorFor(binding,Number(match[1]))!==cursor) throw Error('invalid SEC cursor');
  return Number(match[1]);
}

function collectionAllowed(flag, entitlement) {
  return flag==='1' && entitlement?.collection_allowed===1 && entitlement?.retention_allowed===1;
}

// Private SEC candidate classification: never promote unresolved historical identity.
function classifySecCandidate(row) {
 if(!row||typeof row.accession!=='string'||!row.accession||typeof row.sourceRowKey!=='string'||!row.sourceRowKey) throw Error('invalid candidate identity');
 const reasons=[];
 if(row.historicalIdentityVerified!==true) reasons.push('historical_identity_unverified');
 if(row.otherManagerReferencePresent!==false) reasons.push('manager_overlap_unresolved');
 if(row.form!=='13F-HR'||row.amendmentType) reasons.push('amendment_or_form_review');
 if(row.putCall||row.quantityType!=='SH') reasons.push('not_plain_shares');
 // Even a structurally eligible row requires a separately reviewed manager mapping.
 reasons.push('manager_mapping_review');
 return {classification:'candidate_only',verifiedHolding:false,reasons};
}

async function permitted(db,flag,sourceId){
 if(flag!=='1')return false;
 if(!db||!nonempty(sourceId))throw Error('missing SEC source configuration');
 const e=await db.prepare('SELECT source_id,adapter_id,collection_allowed,retention_allowed FROM investor_source_entitlements WHERE source_id=?').bind(sourceId).first();
 return collectionAllowed(flag,e)&&e.source_id===sourceId&&e.adapter_id===ADAPTER;
}
// Only trusted server-owned configuration supplies bucket, sourceId and receiptKey.
// No route or scheduling registration. Cursor binds to the immutable receipt/listing.
export async function readSecCandidatePage({db,bucket,flag,sourceId,receiptKey,listingId,cursor=null,limit=40}){
 if(!await permitted(db,flag,sourceId))return {status:'blocked',candidates:[],next:null,verifiedHoldings:0};
 const key=typeof receiptKey==='string'&&receiptKey.match(RECEIPT);
 if(!bucket||!key||typeof listingId!=='string'||!LISTING.test(listingId)||!Number.isSafeInteger(limit)||limit<1||limit>40)throw Error('invalid SEC archive request');
 const binding=[sourceId,receiptKey,listingId];
 const offset=await cursorOffset(cursor,binding);
 const receipt=await verifiedJson(bucket,receiptKey,key[1],MAX_RECEIPT_BYTES);
 const item=validateReceipt(receipt).get(listingId);
 if(!item)throw Error('SEC listing absent from receipt');
 if(item.bytes>MAX_LISTING_BYTES)throw Error('SEC listing exceeds local reader budget');
 const doc=await verifiedJson(bucket,item.key,item.sha256,MAX_LISTING_BYTES,item.bytes);
 validateListing(doc,receipt,listingId);
 if(offset>=doc.records.length)throw Error('SEC cursor out of range');
 const candidates=doc.records.slice(offset,offset+limit)
   .map((row,index)=>({ordinal:offset+index+1,...classifySecCandidate(row)}));
 const end=offset+candidates.length;
 const next=end<doc.records.length?await cursorFor(binding,end):null;
 if(!await permitted(db,flag,sourceId))return {status:'blocked',candidates:[],next:null,verifiedHoldings:0};
 return {status:'candidate_page',candidates,next,verifiedHoldings:0};
}
