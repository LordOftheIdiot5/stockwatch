function analyze(history,contracts,cenergy){
 const check=(b,m)=>{if(!b)throw Error(m)}, flags=x=>x.productionAuthorized===false&&x.publicationAuthorized===false;
 check(history.kind==='retained_procurement_history_research'&&contracts.kind==='contract_evidence_research_overlay'&&cenergy.identity?.isin==='BE0974303357'&&[history,contracts,cenergy].every(flags),'scope');
 check(history.rows.length===history.total.notices&&history.snapshotOccurrences-history.duplicatesRemoved===history.rows.length,'history count');
 const families={31151000:'converters',31170000:'transformers',31171000:'transformers',31172000:'transformers',31173000:'transformers',31174000:'transformers',31213200:'transformers',31214000:'switchgear',31321300:'cables',31321500:'cables'};
 const ids=new Map(),matrix=new Map();
 for(const r of history.rows){
  check(/^\d+-\d{4}$/.test(r.id)&&!ids.has(r.id)&&['cn-standard','can-standard'].includes(r.type)&&/^[A-Z]{3}$/.test(r.country)&&r.date>=history.start&&r.date<=history.end&&Array.isArray(r.cpv)&&r.cpv.length&&r.cpv.every(c=>Object.hasOwn(families,c)),'notice identity');
  ids.set(r.id,r);
  for(const family of new Set(r.cpv.map(c=>families[c]))){
   const key=r.country+'|'+family;if(!matrix.has(key))matrix.set(key,{country:r.country,family,tenders:0,awardNotices:0,noticeIds:[]});
   const m=matrix.get(key);m[r.type==='cn-standard'?'tenders':'awardNotices']++;m.noticeIds.push(r.id);
  }
 }
 const cells=[...matrix.values()].map(m=>({...m,total:m.tenders+m.awardNotices,noticeIds:m.noticeIds.sort()})).sort((a,b)=>b.total-a.total||a.country.localeCompare(b.country)||a.family.localeCompare(b.family));
 const q=new Set(history.awardReviewQueue.map(r=>r.noticeId));
 check(q.size===history.awardReviewQueue.length&&q.size===history.total.types['can-standard']&&[...q].every(id=>ids.get(id)?.type==='can-standard'),'award queue');
 const seen=new Set(),signed=[],other=[];
 for(const r of contracts.records){
  check(q.has(r.noticeId)&&!seen.has(r.noticeId)&&r.noticePublicationDate===ids.get(r.noticeId).date&&r.tedPrimaryRetrieved===false&&r.sourceBytesArchived===false,'contract boundary');seen.add(r.noticeId);
  check(r.sourceIds.every(id=>Object.hasOwn(contracts.sourceRegistry,id)),'source reference');
  if(r.state==='issuer_contract_confirmed'){
   check(r.supplierBusinessId?.scheme==='PL-KRS'&&typeof r.supplierBusinessId.value==='string'&&typeof r.issuerReport==='string'&&r.currency==='PLN'&&Number.isSafeInteger(r.netContractValue)&&r.netContractValue>0&&r.contractDate<=r.noticePublicationDate,'contract details');
   signed.push({noticeId:r.noticeId,issuerReport:r.issuerReport,supplier:r.supplier,buyer:r.buyer,netPLN:r.netContractValue,contractDate:r.contractDate,noticeDate:r.noticePublicationDate,publicationLagDays:(Date.parse(r.noticePublicationDate)-Date.parse(r.contractDate))/864e5,projects:r.projects});
  }else{check(['secondary_award_reported','secondary_cancellation_reported','primary_access_blocked'].includes(r.state),'unknown contract stage');other.push({noticeId:r.noticeId,state:r.state,valueEligible:false});}
 }
 check(new Set(signed.map(r=>r.supplier+'|'+r.issuerReport)).size===signed.length,'duplicate issuer contract');
 const confirmedNetPLN=signed.reduce((s,r)=>s+r.netPLN,0);
 check(confirmedNetPLN===contracts.confirmedNetContractValuePLN,'contract total');
 const portfolio=cenergy.portfolio.map(r=>{
  const n=r.noticeId?ids.get(r.noticeId):null;
  check(['issuer_signed_turnkey','framework_award'].includes(r.contractType)&&r.alreadyIncludedBacklog&&r.announcement<=cenergy.asOf&&r.sourceIds.every(id=>Object.hasOwn(cenergy.sources,id)),'portfolio stage');
  if(r.noticeId)check(n?.type==='can-standard'&&n.country==='GRC'&&n.cpv.some(c=>families[c]==='cables'),'cenergy notice mismatch');
  return {id:r.id,noticeId:r.noticeId||null,stage:r.contractType,approximateValueEUR:r.valueEURApprox,announcement:r.announcement,noticeDate:n?.date||null,announcementToNoticeDays:n?(Date.parse(n.date)-Date.parse(r.announcement))/864e5:null,backlogAlreadyIncludes:r.alreadyIncludedBacklog,incrementalBacklogClaimAuthorized:false,revenueClaimAuthorized:false};
 });
 check(new Set(portfolio.map(x=>x.id)).size===portfolio.length,'duplicate portfolio');
 return {kind:'industrial_demand_contract_review',asOf:cenergy.asOf,history:{start:history.start,end:history.end,uniqueNotices:ids.size,awardNotices:q.size,reviewed:seen.size,unreviewed:q.size-seen.size,noticeCountsAreNotOrders:true},cells,signedContracts:signed.sort((a,b)=>a.noticeId.localeCompare(b.noticeId)),confirmedNetPLN,other:other.sort((a,b)=>a.noticeId.localeCompare(b.noticeId)),cenergyPortfolio:portfolio.sort((a,b)=>a.id.localeCompare(b.id)),limitations:['Publication lag is calendar days between documented contract or announcement and notice, not collection latency.','Country/equipment overlap is not supplier attribution.','Contract sums exclude secondary awards; Cenergy framework and signed values are not summed and are already included in reported backlog.','No verified original TED bytes or commercial rights.'],productionAuthorized:false,publicationAuthorized:false};
}
export {analyze};
