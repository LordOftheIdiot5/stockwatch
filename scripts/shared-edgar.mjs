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
  const units={RevenueFromContractWithCustomerExcludingAssessedTax:"USD",Revenues:"USD",SalesRevenueNet:"USD",NetIncomeLoss:"USD",OperatingIncomeLoss:"USD",Assets:"USD",Liabilities:"USD",StockholdersEquity:"USD",CashAndCashEquivalentsAtCarryingValue:"USD",NetCashProvidedByUsedInOperatingActivities:"USD",PaymentsToAcquirePropertyPlantAndEquipment:"USD",EarningsPerShareDiluted:"USD/shares",CommonStockSharesOutstanding:"shares",LongTermDebtCurrent:"USD",LongTermDebtNoncurrent:"USD"};
  const forms=new Set(["10-K","10-Q","20-F","40-F","10-K/A","10-Q/A","20-F/A","40-F/A"]);
  const observations=[];
  for(const [key,r] of entries){
    if(!plainRecord(r)||!Object.hasOwn(units,r.tag)||units[r.tag]!==r.unit||!forms.has(r.form)||!validDay(r.end)||!validDay(r.filed)||r.end>r.filed||r.filed>meta.lastSuccess.slice(0,10)||!(r.start===null||validDay(r.start)&&r.start<=r.end)||typeof r.accession!=="string"||!/^\d{10}-\d{2}-\d{6}$/.test(r.accession)||typeof r.value!=="number"||!Number.isFinite(r.value)||Number.isInteger(r.value)&&!Number.isSafeInteger(r.value))throw new Error("invalid_observation");
    const expected=[r.tag,r.unit,r.start??"",r.end,r.accession].join("|");
    const expectedUrl=`https://www.sec.gov/Archives/edgar/data/${Number(cik)}/${r.accession.replaceAll("-","")}/${r.accession}-index.htm`;
    if(key!==expected||r.sourceUrl!==expectedUrl)throw new Error("observation_provenance_mismatch");
    observations.push({id:`sec:${cik}:us-gaap:${expected}`,cik,taxonomy:"us-gaap",tag:r.tag,unit:r.unit,start:r.start,end:r.end,filed:r.filed,accession:r.accession,form:r.form,value:r.value,sourceUrl:r.sourceUrl});
  }
  observations.sort((a,b)=>compareAscii(a.id,b.id));
  return {schemaVersion:1,cik,taxonomy:"us-gaap",listingIds:[...meta.listingIds].sort(compareAscii),collectionStatus:meta.status,lastAttempt:index.lastAttempt,lastSuccess:meta.lastSuccess,sourceUrl:"https://www.sec.gov/search-filings/edgar-application-programming-interfaces",observations};
}

function pageObservations(snapshot,{tag=null,unit=null,offset=0,limit=100}={}) {
  if(!plainRecord(snapshot)||snapshot.schemaVersion!==1||!Array.isArray(snapshot.observations))throw new Error("invalid_snapshot");
  if(!Number.isSafeInteger(offset)||offset<0||!Number.isSafeInteger(limit)||limit<1||limit>250||!Number.isSafeInteger(offset+limit))throw new Error("invalid_page");
  for(const filter of [tag,unit])if(filter!==null&&(typeof filter!=="string"||!filter||filter.length>128))throw new Error("invalid_filter");
  const records=snapshot.observations.filter(r=>(tag===null||r.tag===tag)&&(unit===null||r.unit===unit));
  return {schemaVersion:1,cik:snapshot.cik,taxonomy:snapshot.taxonomy,collectionStatus:snapshot.collectionStatus,lastAttempt:snapshot.lastAttempt,lastSuccess:snapshot.lastSuccess,sourceUrl:snapshot.sourceUrl,tag,unit,total:records.length,offset,limit,nextOffset:offset+limit<records.length?offset+limit:null,observations:records.slice(offset,offset+limit).map(r=>({...r}))};
}

export {normalizeIssuer,pageObservations};
