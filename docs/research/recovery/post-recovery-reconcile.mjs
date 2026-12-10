function reconcile(dataset,review,industrial,batch){
 const check=(b,m)=>{if(!b)throw Error(m)},sorted=x=>JSON.stringify([...x].sort()),statuses=["primary_review_pending","confirmed_1000x_discrepancy","matches_displayed_amount","consistent_with_display_rounding"];
 check(dataset.companies.length===96&&review.rows.length===96&&review.approval===false&&review.productionAuthorized===false&&review.publicationAuthorized===false&&review.valuationAuthorized===false,"envelope");
 const priority=new Set(industrial.records.map(x=>x.listingId)),seen=new Set(),listings=new Set(),counts=Object.fromEntries(statuses.map(s=>[s,0])),rows=[];let inherited=0;
 for(const row of review.rows){
  const source=dataset.companies.find(x=>x.issuerLei===row.issuerLei);check(source&&!seen.has(row.issuerLei)&&source.currency===row.currency&&source.periodStart===row.periodStart&&source.periodEnd===row.periodEnd&&sorted(source.listingIds)===sorted(row.listingIds)&&JSON.stringify(source.filings)===JSON.stringify(row.filings),"issuer context");seen.add(row.issuerLei);for(const id of row.listingIds){check(!listings.has(id),"duplicate listing");listings.add(id)}
  check(row.approval===false&&row.sourceDocumentDigest===null&&Array.isArray(row.facts)&&sorted(row.facts.map(x=>x.metric))===sorted(Object.keys(source.metrics))&&sorted(row.requiredMetricKeys)===sorted(Object.keys(source.metrics)),"metric identity");
  let checked=0,discrepancies=0;const pending=[];
  for(const f of row.facts){check(Object.hasOwn(counts,f.status)&&f.originalRetainedValue===source.metrics[f.metric]&&f.correctionAuthorized===false,"retained identity");counts[f.status]++;
   if(f.status==="primary_review_pending"){check(f.comparison===null,"unexpected comparison");pending.push(f.metric);continue}
   checked++;const c=f.comparison;check(c&&c.approved===false&&c.comparison===f.status&&c.issuerLei===row.issuerLei&&c.retainedMetric===f.metric&&Number(c.retainedValue)===Number(f.originalRetainedValue),"comparison identity");
   if(c.inherited===true){const b=batch.rows.find(x=>x.lei===row.issuerLei);const m=b?.metrics.find(x=>x.metric===f.metric);check(b&&m&&b.currency===row.currency&&b.periodStart===row.periodStart&&b.periodEnd===row.periodEnd&&b.source===c.source&&m.retained===Number(c.retainedValue)&&m.normalized===Number(c.sourceValue)&&m.status===f.status,"inherited evidence");inherited++;}
   else check(c.currency===row.currency,"comparison currency");
   if(f.status==="confirmed_1000x_discrepancy"){check(Number(f.originalRetainedValue)===1000*Number(c.sourceValue)&&Number(c.sourceValue)!==0,"scale discrepancy");discrepancies++;}
  }
  check(checked===row.checkedMetricCount,"review count");check(row.reviewStatus===(discrepancies?"quarantine":checked?"partial_statement_review":"primary_review_pending"),"issuer status");
  const isIndustrial=row.listingIds.some(id=>priority.has(id));
  rows.push({issuerLei:row.issuerLei,name:row.name,listingIds:row.listingIds,currency:row.currency,periodEnd:row.periodEnd,industrialPriority:isIndustrial,checked,total:row.facts.length,pendingMetrics:pending,discrepancies,priority:discrepancies?0:isIndustrial?1:checked?2:3,unitScopeVerificationRequired:true,originalBytesRequired:true,commercialUseAuthorized:false,publicationAuthorized:false});
 }
 check(listings.size===98&&Object.values(counts).reduce((a,b)=>a+b,0)===825&&inherited===18,"coverage");
 rows.sort((a,b)=>a.priority-b.priority||a.pendingMetrics.length-b.pendingMetrics.length||a.issuerLei.localeCompare(b.issuerLei));
 return {counts,issuerCount:seen.size,listingCount:listings.size,checked:825-counts.primary_review_pending,inheritedVerified:inherited,issuersTouched:rows.filter(x=>x.checked).length,fullyComparedAtStatementLevel:rows.filter(x=>x.checked===x.total&&!x.discrepancies).length,industrialMatches:rows.filter(x=>x.industrialPriority).length,industrialPending:rows.filter(x=>x.industrialPriority).reduce((a,b)=>a+b.pendingMetrics.length,0),approved:0,rows};
}
export {reconcile};
