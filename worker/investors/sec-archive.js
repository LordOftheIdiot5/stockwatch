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

// Isolated offline rehearsal. No migration, binding or registration. Only the
// test harness installs these tables. The shared archive is never referenced.
export const investorEvidenceSchema = Object.freeze([
  `CREATE TABLE private_investor_revocations (
    sourceId TEXT NOT NULL, rightsId TEXT NOT NULL, PRIMARY KEY(sourceId,rightsId)
  )`,
  `CREATE TABLE private_investor_evidence (
    evidenceId TEXT NOT NULL, revision INTEGER NOT NULL CHECK(revision>0),
    previousDocument TEXT, documentId TEXT NOT NULL, rowNumber INTEGER NOT NULL,
    holderId TEXT NOT NULL, issuerId TEXT NOT NULL, securityId TEXT NOT NULL,
    role TEXT NOT NULL, kind TEXT NOT NULL CHECK(kind IN ('holding','buy','sale')),
    transactionId TEXT, shares TEXT NOT NULL, eventDate TEXT NOT NULL,
    publishedAt TEXT NOT NULL, review TEXT NOT NULL, sourceId TEXT NOT NULL,
    rightsId TEXT NOT NULL, validFrom TEXT NOT NULL, validUntil TEXT NOT NULL,
    recordedAt TEXT NOT NULL,
    PRIMARY KEY(evidenceId,revision), UNIQUE(sourceId,documentId,rowNumber),
    UNIQUE(evidenceId,documentId),
    CHECK((kind='holding')=(transactionId IS NULL))
  )`
]);

const evidenceKeys = ['evidenceId','revision','previousDocument','documentId','rowNumber',
  'holderId','issuerId','securityId','role','kind','transactionId','shares',
  'eventDate','publishedAt','review','sourceId','rightsId'];
const storedKeys = [...evidenceKeys,'validFrom','validUntil','recordedAt'];
const grantKeys = ['sourceId','rightsId','validFrom','validUntil','privateReview','retention'];
const instant = s => typeof s==='string' && s.length===20
  && s.slice(0,4)!=='0000' && validDate(s.slice(0,10))
  && /^T(?:[01]\d|2[0-3]):[0-5]\d:[0-5]\dZ$/.test(s.slice(10));
const handle = (id,prefix) => typeof id==='string' && id.startsWith(prefix+'-')
  && /^[1-9][0-9]{0,18}$/.test(id.slice(prefix.length+1));
const documentKey = id => typeof id==='string' && /^[a-f0-9]{64}$/.test(id);
const positive = n => Number.isSafeInteger(n) && n>0;

function activeGrant(g,at) {
  return exact(g,grantKeys) && handle(g.sourceId,'source') && handle(g.rightsId,'grant')
    && g.privateReview===true && g.retention===true && instant(at)
    && instant(g.validFrom) && instant(g.validUntil) && g.validFrom<=at && at<g.validUntil;
}

// A citation is the original document digest and a one-based source row.
// All other identifiers are opaque typed keys. No URL, raw text or name field.
function validEvidence(e,g,at) {
  if (!exact(e,evidenceKeys) || !handle(e.evidenceId,'event') || !positive(e.revision)
      || !documentKey(e.documentId) || !positive(e.rowNumber)
      || !(e.revision===1 ? e.previousDocument===null :
        documentKey(e.previousDocument) && e.previousDocument!==e.documentId)
      || !handle(e.holderId,'holder') || !handle(e.issuerId,'issuer')
      || !handle(e.securityId,'security') || g.sourceId!==e.sourceId || g.rightsId!==e.rightsId
      || !['direct_registered','nominee_custodian','manager'].includes(e.role)
      || !['pending','reviewed','withdrawn'].includes(e.review)
      || !validDate(e.eventDate) || e.eventDate.startsWith('0000')
      || !instant(e.publishedAt) || e.eventDate>e.publishedAt.slice(0,10)
      || e.publishedAt>at || typeof e.shares!=='string'
      || !/^(?:0|[1-9]\d{0,24})(?:\.\d{1,12})?$/.test(e.shares)) return false;
  return e.kind==='holding' ? e.transactionId===null :
    ['buy','sale'].includes(e.kind) && handle(e.transactionId,'trade')
    && e.role==='direct_registered' && /[1-9]/.test(e.shares);
}

const notRevoked = `NOT EXISTS (SELECT 1 FROM private_investor_revocations
  WHERE sourceId=? AND rightsId=?)`;
// Insertion, predecessor check, deduplication and revocation share one SQL
// statement. An old correction cannot silently attach to a different branch.
const appendEvidence = `INSERT INTO private_investor_evidence (${storedKeys.join(',')})
  SELECT ${storedKeys.map(()=>'?').join(',')}
  WHERE ${notRevoked}
    AND NOT EXISTS (SELECT 1 FROM private_investor_evidence
      WHERE evidenceId<>? AND transactionId=?)
    AND NOT EXISTS (SELECT 1 FROM private_investor_evidence
      WHERE sourceId=? AND rightsId=? AND (validFrom<>? OR validUntil<>?))
    AND (?=1 OR EXISTS (SELECT 1 FROM private_investor_evidence
      WHERE evidenceId=? AND revision=? AND documentId=? AND review<>'withdrawn'
        AND holderId=? AND issuerId=? AND securityId=? AND role=? AND kind=?
        AND transactionId IS ? AND publishedAt<=? AND recordedAt<=?
        AND sourceId=? AND rightsId=? AND validFrom=? AND validUntil=?))
  ON CONFLICT DO NOTHING`;

/** Caller supplies a trusted private grant and clock for each operation.
 * A grant ID is immutable. Revoke it permanently when its terms change.
 * Reads are for private recovery only, including pending and withdrawn states.
 */
export function investorEvidenceJournal(db) {
  return {
    async record(entry, grant, at) {
      if (!activeGrant(grant,at)) throw Error('private rights unavailable');
      if (!validEvidence(entry,grant,at)) throw Error('invalid private evidence');
      const e={...entry,validFrom:grant.validFrom,validUntil:grant.validUntil,recordedAt:at};
      const result=await db.prepare(appendEvidence).bind(...storedKeys.map(k=>e[k]),
        e.sourceId,e.rightsId,e.evidenceId,e.transactionId,
        e.sourceId,e.rightsId,e.validFrom,e.validUntil,e.revision,
        e.evidenceId,e.revision-1,e.previousDocument,e.holderId,e.issuerId,
        e.securityId,e.role,e.kind,e.transactionId,e.publishedAt,at,
        e.sourceId,e.rightsId,e.validFrom,e.validUntil).run();
      if (result.meta.changes===1) return 'recorded';
      const old=await db.prepare(`SELECT * FROM private_investor_evidence
        WHERE evidenceId=? AND revision=? AND recordedAt<=? AND ${notRevoked}`)
        .bind(e.evidenceId,e.revision,at,e.sourceId,e.rightsId).first();
      if (old && storedKeys.every(k=>k==='recordedAt' || old[k]===e[k])) return 'duplicate';
      throw Error('conflicting, unlinked or revoked evidence');
    },
    async latest(id,grant,at) {
      if (!handle(id,'event') || !activeGrant(grant,at)) return null;
      const row=await db.prepare(`SELECT * FROM private_investor_evidence
        WHERE evidenceId=? AND sourceId=? AND rightsId=? AND validFrom=? AND validUntil=?
          AND ${notRevoked} ORDER BY revision DESC LIMIT 1`)
        .bind(id,grant.sourceId,grant.rightsId,grant.validFrom,grant.validUntil,
          grant.sourceId,grant.rightsId).first();
      if (!row) return null;
      const {validFrom,validUntil,recordedAt,...entry}=row;
      if (!instant(recordedAt) || recordedAt<validFrom || recordedAt>at || recordedAt>=validUntil
          || !validEvidence(entry,grant,recordedAt)) throw Error('invalid recovery record');
      return row;
    },
    async revoke(sourceId,rightsId) {
      if (!handle(sourceId,'source') || !handle(rightsId,'grant')) throw Error('invalid grant');
      await db.prepare('INSERT INTO private_investor_revocations VALUES (?,?) ON CONFLICT DO NOTHING')
        .bind(sourceId,rightsId).run();
    }
  };
}
