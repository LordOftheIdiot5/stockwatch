// Offline shared EDGAR observation adapter. No network, filesystem, publication or referral behavior.
function validDay(x) {
  if(typeof x!=="string"||!/^\d{4}-\d{2}-\d{2}$/.test(x))return false;
  const d=new Date(x+"T00:00:00Z");
  return Number.isFinite(d.getTime())&&d.toISOString().slice(0,10)===x;
}

function validTimestamp(x) {
  return typeof x==="string"&&/^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}Z$/.test(x)&&Number.isFinite(Date.parse(x))&&new Date(x).toISOString().replace(".000Z","Z")===x;
}

function plainRecord(x) {
  return x!==null&&typeof x==="object"&&!Array.isArray(x);
}

function compareAscii(a,b){return a<b?-1:a>b?1:0;}

const units={RevenueFromContractWithCustomerExcludingAssessedTax:"USD",Revenues:"USD",SalesRevenueNet:"USD",NetIncomeLoss:"USD",OperatingIncomeLoss:"USD",Assets:"USD",Liabilities:"USD",StockholdersEquity:"USD",CashAndCashEquivalentsAtCarryingValue:"USD",NetCashProvidedByUsedInOperatingActivities:"USD",PaymentsToAcquirePropertyPlantAndEquipment:"USD",EarningsPerShareDiluted:"USD/shares",CommonStockSharesOutstanding:"shares",LongTermDebtCurrent:"USD",LongTermDebtNoncurrent:"USD"};
const forms=new Set(["10-K","10-Q","20-F","40-F","10-K/A","10-Q/A","20-F/A","40-F/A"]);
const sourceUrl="https://www.sec.gov/search-filings/edgar-application-programming-interfaces";
// A02-04: exact supported structural period contract, not a universal taxonomy-vintage mapping.
const reviewedPeriodTypes=Object.freeze({"RevenueFromContractWithCustomerExcludingAssessedTax":"duration","Revenues":"duration","SalesRevenueNet":"duration","NetIncomeLoss":"duration","OperatingIncomeLoss":"duration","Assets":"instant","Liabilities":"instant","StockholdersEquity":"instant","CashAndCashEquivalentsAtCarryingValue":"instant","NetCashProvidedByUsedInOperatingActivities":"duration","PaymentsToAcquirePropertyPlantAndEquipment":"duration","EarningsPerShareDiluted":"duration","CommonStockSharesOutstanding":"instant","LongTermDebtCurrent":"instant","LongTermDebtNoncurrent":"instant"});
function factKey(r,cik,lastSuccess){
  if(!plainRecord(r)||!Object.hasOwn(units,r.tag)||units[r.tag]!==r.unit||!forms.has(r.form)||!validDay(r.end)||!validDay(r.filed)||r.end>r.filed||r.filed>lastSuccess.slice(0,10)||!(r.start===null||validDay(r.start)&&r.start<=r.end)||typeof r.accession!=="string"||!/^\d{10}-\d{2}-\d{6}$/.test(r.accession)||typeof r.value!=="number"||!Number.isFinite(r.value)||Number.isInteger(r.value)&&!Number.isSafeInteger(r.value))throw Error("invalid_observation");
  if(Object.hasOwn(reviewedPeriodTypes,r.tag)&&(r.start===null)!==(reviewedPeriodTypes[r.tag]==="instant"))throw Error("invalid_observation_period_type");
  const key=[r.tag,r.unit,r.start??"",r.end,r.accession].join("|");
  const expectedUrl=`https://www.sec.gov/Archives/edgar/data/${Number(cik)}/${r.accession.replaceAll("-","")}/${r.accession}-index.htm`;
  if(r.sourceUrl!==expectedUrl)throw Error("observation_provenance_mismatch");
  return key;
}
// An accession denotes a single filing for this reporting issuer.
function checkAccession(map,r){
  const metadata=JSON.stringify([r.filed,r.form,r.sourceUrl]);
  if(map.has(r.accession)&&map.get(r.accession)!==metadata)throw Error("invalid_accession_metadata_conflict");
  map.set(r.accession,metadata);
}
function projectFact(r){
  const {id,cik,taxonomy,tag,unit,start,end,filed,accession,form,value,sourceUrl}=r;
  return {id,cik,taxonomy,tag,unit,start,end,filed,accession,form,value,sourceUrl};
}
// Deserialized snapshots are untrusted at every public read boundary.
// This validates structural provenance, not original filing authenticity.
function validateSnapshot(snapshot){
  if(!plainRecord(snapshot)||snapshot.schemaVersion!==1||typeof snapshot.cik!=="string"||!/^\d{10}$/.test(snapshot.cik)||snapshot.cik==="0000000000"||snapshot.taxonomy!=="us-gaap"||!validTimestamp(snapshot.lastSuccess)||!validTimestamp(snapshot.lastAttempt)||snapshot.lastSuccess>snapshot.lastAttempt||typeof snapshot.collectionStatus!=="string"||!snapshot.collectionStatus||snapshot.sourceUrl!==sourceUrl||!Array.isArray(snapshot.observations)||snapshot.observations.length>100000)throw Error("invalid_snapshot");
  const ids=new Set(),accessions=new Map();
  for(const r of snapshot.observations){
    const key=factKey(r,snapshot.cik,snapshot.lastSuccess);
    if(r.cik!==snapshot.cik||r.taxonomy!==snapshot.taxonomy||r.id!==`sec:${snapshot.cik}:us-gaap:${key}`||ids.has(r.id))throw Error("invalid_observation_identity_or_duplicate");
    ids.add(r.id);
    checkAccession(accessions,r);
  }
}
function normalizeIssuer(index,document,cik) {
  if(typeof cik!=="string"||!/^\d{10}$/.test(cik)||cik==="0000000000")throw new Error("invalid_cik");
  if(!plainRecord(index)||index.schemaVersion!==1||!validTimestamp(index.lastAttempt)||!plainRecord(index.issuers))throw new Error("invalid_index");
  const meta=Object.hasOwn(index.issuers,cik)?index.issuers[cik]:null;
  if(!plainRecord(meta))throw new Error("issuer_not_indexed");
  if(meta.path!==`data/sec-companyfacts/${cik}.json`||!Number.isSafeInteger(meta.records)||meta.records<=0)throw new Error("invalid_manifest");
  if(!validTimestamp(meta.lastSuccess)||meta.lastSuccess>index.lastAttempt||typeof meta.status!=="string"||!meta.status)throw new Error("invalid_collection_status");
  if(!plainRecord(document)||document.cik!==cik||document.taxonomy!=="us-gaap"||document.lastSuccess!==meta.lastSuccess||!plainRecord(document.records))throw new Error("document_identity_or_vintage_mismatch");
  if(!Array.isArray(meta.listingIds)||!meta.listingIds.length||meta.listingIds.some(x=>typeof x!=="string"||!x||x.length>150)||new Set(meta.listingIds).size!==meta.listingIds.length)throw new Error("invalid_listing_ids");
  const entries=Object.entries(document.records);
  if(entries.length!==meta.records)throw new Error("record_count_mismatch");
  const observations=[],accessions=new Map();
  for(const [key,r] of entries){
    const expected=factKey(r,cik,meta.lastSuccess);
    if(key!==expected)throw new Error("observation_provenance_mismatch");
    checkAccession(accessions,r);
    observations.push({id:`sec:${cik}:us-gaap:${expected}`,cik,taxonomy:"us-gaap",tag:r.tag,unit:r.unit,start:r.start,end:r.end,filed:r.filed,accession:r.accession,form:r.form,value:r.value,sourceUrl:r.sourceUrl});
  }
  observations.sort((a,b)=>compareAscii(a.id,b.id));
  return {schemaVersion:1,cik,taxonomy:"us-gaap",listingIds:[...meta.listingIds].sort(compareAscii),collectionStatus:meta.status,lastAttempt:index.lastAttempt,lastSuccess:meta.lastSuccess,sourceUrl:"https://www.sec.gov/search-filings/edgar-application-programming-interfaces",observations};
}

function pageObservations(snapshot,{tag=null,unit=null,offset=0,limit=100}={}) {
  validateSnapshot(snapshot);
  if(!Number.isSafeInteger(offset)||offset<0||!Number.isSafeInteger(limit)||limit<1||limit>250||!Number.isSafeInteger(offset+limit))throw new Error("invalid_page");
  for(const filter of [tag,unit])if(filter!==null&&(typeof filter!=="string"||!filter||filter.length>128))throw new Error("invalid_filter");
  const records=snapshot.observations.filter(r=>(tag===null||r.tag===tag)&&(unit===null||r.unit===unit));
  return {schemaVersion:1,cik:snapshot.cik,taxonomy:snapshot.taxonomy,collectionStatus:snapshot.collectionStatus,lastAttempt:snapshot.lastAttempt,lastSuccess:snapshot.lastSuccess,sourceUrl:snapshot.sourceUrl,tag,unit,total:records.length,offset,limit,nextOffset:offset+limit<records.length?offset+limit:null,observations:records.slice(offset,offset+limit).map(projectFact)};
}

function selectFilingVintages(snapshot,{mode="latest",asOf=null,tag=null,unit=null}={}){
  validateSnapshot(snapshot);
  if(!["first","latest","as-of"].includes(mode))throw new Error("invalid_vintage_mode");
  if(mode==="as-of"?(!validDay(asOf)||asOf>snapshot.lastSuccess.slice(0,10)):asOf!==null)throw new Error("invalid_cutoff");
  for(const f of [tag,unit])if(f!==null&&(typeof f!=="string"||!f||f.length>128))throw new Error("invalid_filter");
  const groups=new Map();
  for(const row of snapshot.observations){
    if((tag!==null&&row.tag!==tag)||(unit!==null&&row.unit!==unit))continue;
    const key=JSON.stringify([row.cik,row.taxonomy,row.tag,row.unit,row.start,row.end]);
    if(!groups.has(key))groups.set(key,[]);
    groups.get(key).push(row);
  }
  const periods=[];
  for(const rows of groups.values()){
    const eligible=rows.filter(r=>mode!=="as-of"||r.filed<=asOf);
    // Do not expose future filings or even their existence in historical views.
    if(!eligible.length)continue;
    const sorted=eligible.slice().sort((a,b)=>compareAscii(a.filed,b.filed)||compareAscii(a.id,b.id));
    const date=mode==="first"?sorted[0].filed:sorted[sorted.length-1].filed;
    const sameDay=sorted.filter(r=>r.filed===date);
    const values=new Set(sameDay.map(r=>r.value));
    const first=sameDay[0];
    periods.push({cik:first.cik,taxonomy:first.taxonomy,tag:first.tag,unit:first.unit,start:first.start,end:first.end,
      selectedFiled:date,status:values.size===1?"reported":"same-day-conflict",value:values.size===1?first.value:null,
      selectedEvidence:sameDay.map(projectFact),
      retainedEligibleVintages:sorted.length});
  }
  periods.sort((a,b)=>compareAscii(a.end,b.end)||compareAscii(a.start??"",b.start??"")||compareAscii(a.tag,b.tag)||compareAscii(a.unit,b.unit));
  return {schemaVersion:1,cik:snapshot.cik,mode,asOf,tag,unit,collectionStatus:snapshot.collectionStatus,lastSuccess:snapshot.lastSuccess,
    notice:"First/latest retained reported fact per exact concept, unit and period. Filing-date cutoff is not historical snapshot availability or proof of restatement. Scope differences may remain.",periods};
}

export {normalizeIssuer,pageObservations,selectFilingVintages,validateSnapshot};
