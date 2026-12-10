function validate(packet,batch,base,grid){
 const check=(b,m)=>{if(!b)throw Error(m)};
 check(packet.kind==='industrial_supplier_research_register'&&packet.productionAuthorized===false&&packet.publicationAuthorized===false,'scope');
 const listingIds=new Set([...base.records,...grid.records].map(r=>r.id)),q=new Map(batch.records.map(r=>[r.noticeId,r])),ids=new Set(),biz=new Set(),groups=new Map();
 for(const r of packet.records){
  check(typeof r.id==='string'&&r.id.startsWith('supplier:')&&!ids.has(r.id)&&typeof r.name==='string'&&r.name.trim()&&/^[A-Z]{2}$/.test(r.country),'entity');
  ids.add(r.id);
  const n=q.get(r.noticeId);
  check(n&&['secondary_supplier_candidate','secondary_conflict'].includes(n.state)&&Number.isInteger(r.resultIndex)&&r.resultIndex>=0&&r.resultIndex<n.supplierCandidates.length,'notice candidate');
  check(r.awardVerified===false&&r.listingAdmissionAuthorized===false&&r.commercialUseAuthorized===false&&r.sourceBytesArchived===false&&r.financials===null,'authority');
  check(r.parentListingId===null||listingIds.has(r.parentListingId),'parent listing');
  check(r.sourceIds.length>0&&r.sourceIds.every(id=>Object.hasOwn(packet.sources,id)&&packet.sources[id].startsWith('https://')),'source');
  if(r.businessId){const k=r.businessId.scheme+':'+r.businessId.value;check(!biz.has(k),'duplicate business ID');biz.add(k);}
  check(r.operatingMetrics.every(m=>Number.isFinite(m.value)&&m.value>0&&m.unit&&m.basis&&r.sourceIds.includes(m.sourceId)),'metric');
  const k=r.noticeId+'|'+r.resultIndex;groups.set(k,(groups.get(k)||0)+1);
 }
 for(const m of packet.milestones)check(ids.has(m.supplierId)&&listingIds.has(m.parentListingId)&&m.eventDate<=m.disclosedDate&&m.disclosedDate<=packet.asOf&&m.realizedOutput===null&&Object.hasOwn(packet.sources,m.sourceId),'milestone');
 return {companies:ids.size,existingListedParentLinks:packet.records.filter(r=>r.parentListingId!==null).length,distinctNoticeResultGroups:groups.size,multiParticipantGroups:[...groups.values()].filter(n=>n>1).length,operatingMetrics:packet.records.reduce((n,r)=>n+r.operatingMetrics.length,0),milestones:packet.milestones.length,newListingAdmissions:0,newVerifiedAwards:0,newFinancialStatements:0};
}
export {validate};
