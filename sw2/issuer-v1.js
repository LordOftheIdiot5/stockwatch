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
