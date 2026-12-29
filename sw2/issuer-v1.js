import {companyIndex} from "./common-v2.js?v=2h10";

function validLei(value){
  if(typeof value!=="string"||!/^[A-Z0-9]{18}\d{2}$/.test(value))return false;
  const digits=[...value].map(c=>parseInt(c,36)).join("");
  return BigInt(digits)%97n===1n;
}
function day(s){
  return typeof s==="string"&&/^\d{4}-\d{2}-\d{2}$/.test(s)&&Number.isFinite(Date.parse(s))&&
    new Date(s).toISOString().slice(0,10)===s;
}
const cleared=x=>x&&!x.private&&!x.restricted&&!x.reviewOnly&&!x.revoked&&!x.held&&!x.reviewRequired;
function annualSource(kind,doc,r){
  const end=r.periodEnd, days=1+(Date.parse(end)-Date.parse(r.periodStart))/86400000;
  const esef=kind==="esef", asOf=esef?doc.asOf:doc.generated?.slice?.(0,10);
  if(!cleared(doc)||!cleared(r)||doc.schemaVersion!==1||doc.dataset!==kind+"-annual-fundamentals"||
     !day(asOf)||Date.parse(asOf)>Date.now()||!day(r.periodStart)||!day(end)||end>asOf||days<350||days>380||
     typeof r.currency!=="string"||!/^[A-Z]{3}$/.test(r.currency)||!Array.isArray(r.filings)||!r.filings.length)return false;
  const m=r.metrics;
  if(!m||m.assets===undefined||(m.netIncome===undefined&&m.parentNetIncome===undefined)||
     Object.values(m).some(v=>typeof v!=="string"||!/^-?\d+(?:\.\d+)?$/.test(v)||!Number.isFinite(Number(v))))return false;
  if(!esef){
    const f=r.filings[0], a=f?.accession;
    return r.currency==="USD"&&r.filings.length===1&&cleared(f)&&typeof r.issuerCik==="string"&&
      /^\d{10}$/.test(r.issuerCik)&&typeof a==="string"&&/^\d{10}-\d{2}-\d{6}$/.test(a)&&
      f.url==="https://www.sec.gov/Archives/edgar/data/"+Number(r.issuerCik)+"/"+a.replaceAll("-","")+"/"+a+"-index.htm"&&
      day(f.published)&&end<=f.published&&f.published<=asOf;
  }
  if(!validLei(r.issuerLei)||m.equity===undefined||r.consolidationVerified!==false||
     r.identityMatch!=="exact_isin_mic_figi_to_lei_unreviewed")return false;
  const prefix="https://filings.xbrl.org/filing/"+r.issuerLei+"-"+end+"-ESEF-";
  const links=new Set();
  for(const f of r.filings){
    if(!cleared(f)||typeof f.url!=="string"||!f.url.startsWith(prefix)||!/^[A-Z]{2}-\d+$/.test(f.url.slice(prefix.length))||
       links.has(f.url)||!day(f.available)||f.available<end||f.available>asOf||
       (f.published!=null&&(!day(f.published)||f.published<end||f.published>f.available)))return false;
    links.add(f.url);
  }
  return true;
}

// Count all claims before validation so a conflicting record cannot be silently overwritten.
export function annualReports(d){
  const directory=companyIndex(d), out=new Map();
  if(!directory||d.onboard.signed!==true||!Number.isSafeInteger(d.onboard.generation)||
     !/^[a-f0-9]{64}$/.test(d.onboard.payloadHash))return out;
  const owner=new Map(), claims=new Map(), identities=new Map(), records=[];
  for(const issuer of directory)for(const id of issuer.listingIds)owner.set(id,issuer.id);
  for(const [kind,doc] of [["esef",d.fund],["sec",d.sec]]){
    if(!Array.isArray(doc?.companies))continue;
    for(const row of doc.companies){
      const ids=row?.listingIds;
      if(!Array.isArray(ids)||!ids.length)continue;
      const identity=kind==="esef"?row.issuerLei:row.issuerCik;
      identities.set(identity,(identities.get(identity)||0)+1);
      const issuers=new Set(ids.map(id=>owner.get(id)));
      for(const issuer of issuers)claims.set(issuer,(claims.get(issuer)||0)+1);
      if(issuers.size===1&&!issuers.has(undefined)&&new Set(ids).size===ids.length)
        records.push({kind,doc,row,identity,issuer:owner.get(ids[0])});
    }
  }
  for(const {kind,doc,row,identity,issuer} of records){
    if(claims.get(issuer)!==1||identities.get(identity)!==1||!annualSource(kind,doc,row))continue;
    for(const id of row.listingIds)out.set(id,{...row,kind});
  }
  return out;
}

// Retained Stockwatch evidence. Market values stay attached to their own listing.
export function unlistedNews(d) {
  const out=[];
  for(const [doc,reviewed] of [[d.cards,true],[d.unlisted,false]]) for(const x of doc?.items || []){
    if(!x.company || !x.title || !Number.isFinite(Date.parse(x.date)))continue;
    try{
      const url=new URL(x.url);
      if(url.protocol!=="https:"||url.username||url.password||(!reviewed && (x.tier!=="named reference"||
          url.hostname!=="news.google.com"||!url.pathname.startsWith("/rss/articles/"))))continue;
    }catch{continue}
    out.push({...x,ticker:"unlisted:"+x.company,headline:x.title,published:x.date,identityTier:reviewed?"reviewed":"named_reference"});
  }
  return out;
}

// Use the published coverage audit, never quote pairs or undated chart points.
function priceSeries(u,audit){
  const generated=audit?.generated;
  if(typeof generated!=="string"||!/^\d{4}-\d\d-\d\dT\d\d:\d\d:\d\d(?:\.\d+)?(?:Z|\+00:00)$/.test(generated))return null;
  const stamp=Date.parse(generated);
  const day=s=>typeof s==="string"&&/^\d{4}-\d{2}-\d{2}$/.test(s)&&
    Number.isFinite(Date.parse(s))&&new Date(s).toISOString().slice(0,10)===s;
  if(u.issuer?.kind!=="listed"||!Array.isArray(u.issuer.listingIds)||!u.issuer.listingIds.includes(u.id)||
     !day(generated.slice(0,10))||!Number.isFinite(stamp)||stamp>Date.now())return null;
  const quote=u.c||u.ms;
  if(quote?.date&&(!day(quote.date)||quote.date>generated.slice(0,10)))return null;
  const hits=[];
  for(const [group,key] of [[audit.licensedEquityHistory,"ticker"],[audit.licensedReferenceHistory,"listingId"]]){
    if(!Array.isArray(group?.details))continue;
    for(const row of group.details)if(row?.[key]===u.id)hits.push({group,row});
  }
  if(hits.length!==1)return null;
  const [{group,row}]=hits;
  const excluded=r=>r.private||r.privateOnly||r.restricted||r.revoked||r.reviewOnly||r.reviewRequired||
    r.held||r.unverified||r.pendingReview||r.evaluationOnly||r.blocked||r.displayOnly||r.stale||
    (r.status!==undefined&&!["available","partial"].includes(r.status))||
    ["publicDisplay","historicalStorage","identityReviewed","redistributionPermitted","publicRawRedistribution",
      "rawRedistributionPermitted","public","approved","publishable"].some(k=>k in r&&r[k]!==true);
  if(!["available","partial"].includes(group.status)||group.series!==group.details.length||
     [audit,group,row].some(excluded)||
     !Number.isSafeInteger(row.observations)||row.observations<2||!day(row.first)||!day(row.last)||
     row.first>=row.last||Date.parse(row.last)>stamp||row.observations>1+(Date.parse(row.last)-Date.parse(row.first))/86400000||
     typeof row.source!=="string"||!row.source.trim()||typeof row.currency!=="string"||!/^[A-Z]{3}$/.test(row.currency)||
     !["raw","split_only","dividend_inclusive"].includes(row.adjustmentBasis)||row.adjusted!==(row.adjustmentBasis!=="raw"))return null;
  if(group===audit.licensedEquityHistory){
    for(const address of [row.sourceUrl,row.licenseReference]){
      try{
        if(typeof address!=="string")return null;
        const url=new URL(address);
        if(url.protocol!=="https:"||url.username||url.password)return null;
      }catch{return null;}
    }
  }
  if((row.listingId!=null&&row.listingId!==u.id)||(row.ticker!=null&&row.ticker!==u.id)||
     (row.mic!=null&&row.mic!==u.mic)||(row.isin!=null&&row.isin!==u.isin)||
     (quote?.currency&&quote.currency!==row.currency))return null;
  return row;
}

export function evidence(u,d){
  const company=u.issuer, keys=new Set(company?.listingIds?.length?company.listingIds:[u.id]);
  const periods=d.history?.payloadHash===d.onboard?.payloadHash && d.history?.generation===d.onboard?.generation
    ? d.history?.periods?.[company?.id || u.id] : null;
  const ops=(d.metrics?.companies||[]).filter(r=>keys.has(r.ticker)).flatMap(c=>c.series.flatMap(s=>
    s.observations.filter(v=>Number.isFinite(v.value)&&v.sourceUrl).map(v=>({date:v.periodEnd,title:s.label+" · "+v.value+" "+s.unit,url:v.sourceUrl}))));
  const links=d.network?.get(company.id)||[];
  const research=periods?d.history?.research?.[company.id]:null;
  const events=(d.events?.items||[]).filter(e=>e.ticker===u.id && e.sourceUrl && e.date);
  return {periods,ops,links,research,events,priceSeries:priceSeries(u,d.priceCoverage)};
}

// True = observed here, false = unavailable, null = outside the company's scope.
export function coverageRows(u,news,e){
  const listed=u.kind!=="unlisted", market=v=>listed?!!v:null;
  return [
    ["Company profile",!!u.name],["Price",market(u.c||u.ms)],["Price history",market(e.priceSeries)],
    ["News and filings",!!news.length||!!Object.keys(e.periods||{}).length],["Financial statements",!!u.fund],
    ["Sector",!!u.sector],["Description",!!u.description],["Operating metrics",!!e.ops?.length],
    ["Issuer identifiers",!!(u.issuer?.members.length || u.isin || u.figi)],
    ["Corporate actions",market(e.events?.some(a=>a.type==="corporate_action"))],
    ["Earnings and dividends",market(e.events?.some(a=>["earnings","dividend"].includes(a.type)))],
    ["Contracts and capacity",!!e.links?.some(a=>["supply_contract","service_contract","supplies"].includes(a.kind))],
    ["Briefing archive access",true]
  ];
}
