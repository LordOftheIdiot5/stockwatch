function reconcile(history,prior,batch){
 const check=(b,m)=>{if(!b)throw Error(m)};
 check(history.productionAuthorized===false&&prior.productionAuthorized===false&&batch.publicationAuthorized===false&&batch.productionAuthorized===false,'scope');
 const q=new Map(history.awardReviewQueue.map(r=>[r.noticeId,r]));
 check(q.size===history.awardReviewQueue.length,'duplicate queue');
 const seen=new Set(prior.records.map(r=>r.noticeId));check(seen.size===prior.records.length&&[...seen].every(id=>q.has(id)),'prior');
 const states=new Set(['secondary_supplier_candidate','secondary_conflict','secondary_buyer_only','existing_issuer_evidence_link']);
 const counts={};
 for(const r of batch.records){
  check(q.has(r.noticeId)&&!seen.has(r.noticeId)&&states.has(r.state),'new review identity');
  check(r.verifiedAward===false&&r.sourceBytesArchived===false&&r.commercialUseAuthorized===false,'unauthorized escalation');
  check(Array.isArray(r.sourceUrls)&&r.sourceUrls.length&&r.sourceUrls.every(u=>typeof u==='string'&&u.startsWith('https://'))&&Array.isArray(r.supplierCandidates)&&Array.isArray(r.reportedAmounts)&&Array.isArray(r.conflicts),'evidence fields');
  check(r.reportedAmounts.every(a=>Number.isSafeInteger(a.value)&&a.value>0&&/^[A-Z]{3}$/.test(a.currency)&&typeof a.basis==='string'&&a.basis.length),'amount');
  check(r.state!=='secondary_buyer_only'||r.supplierCandidates.length===0,'buyer-only supplier');
  seen.add(r.noticeId);counts[r.state]=(counts[r.state]||0)+1;
 }
 const remaining=[...q.values()].filter(r=>!seen.has(r.noticeId)).map(r=>({...r,priority:r.country==='POL'&&r.equipmentFamilies.includes('transformers')||r.country==='DEU'&&r.equipmentFamilies.includes('switchgear')?'P1_regional_concentration':'P2_standard_review'})).sort((a,b)=>a.priority.localeCompare(b.priority)||a.noticeId.localeCompare(b.noticeId));
 return {queue:q.size,priorReviewed:prior.records.length,newReviewDispositions:batch.records.length,reviewed:seen.size,remaining:remaining.length,counts,confirmedNetContractValuePLN:prior.confirmedNetContractValuePLN,newVerifiedAwards:0,remainingQueue:remaining,productionAuthorized:false,publicationAuthorized:false};
}
export {reconcile};
