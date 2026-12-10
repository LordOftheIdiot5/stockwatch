export function reconcile(med,pilot,transport){
 const ids=new Map(),heldFlags=['publicationAuthorized','sourceBytesArchived'];
 const requireHeld=r=>{if(!heldFlags.every(k=>r[k]===false))throw Error('unexpected authority');};
 for(const [origin,rows] of [['lead_pilot',pilot.projects],['a01_17',med.projects]]){
  const seen=new Set();
  for(const r of rows){
   requireHeld(r);
   if(typeof r.id!=='string'||!/^project:NO:[a-z0-9-]+$/.test(r.id)||seen.has(r.id)||!r.source||!r.stage)throw Error('invalid project identity');
   seen.add(r.id);
   const existing=ids.get(r.id)||{id:r.id,versions:[],publicationAuthorized:false};
   if(existing.versions.some(x=>x.record.buyer&&r.buyer&&x.record.buyer!==r.buyer))throw Error('buyer conflict requires review');
   existing.versions.push({origin,record:r});
   ids.set(r.id,existing);
  }
 }
 const projectRows=[...ids.values()].sort((a,b)=>a.id.localeCompare(b.id));
 const priceRows=[],seenPrices=new Set();
 for(const p of med.prices){
  requireHeld(p);
  if(!p.number||!p.market||!p.pack||!p.strength||!p.currency||!p.form||!p.source)throw Error('incomplete price identity');
  for(const v of p.prices){
   const id=[p.market,p.number,p.currency,v.type,p.observedOn].join('|');
   if(seenPrices.has(id)||!Number.isFinite(v.amount)||v.amount<0||!['maximum_pharmacy_retail','maximum_pharmacy_acquisition'].includes(v.type))throw Error('invalid price observation');
   seenPrices.add(id);
   // Agent snapshot is cached. An effective date alone does not grant current-price eligibility.
   priceRows.push({id,packageId:p.id,number:p.number,market:p.market,currency:p.currency,priceType:v.type,value:v.amount,observedOn:p.observedOn,effectiveDate:p.priceEffectiveDate,source:p.source,sourceAccess:p.sourceAccess,disposition:'research_only_cached_reference',currentPriceEligible:false,publicationAuthorized:false});
  }
 }
 return {kind:'cross_sector_research_review_index',projects:projectRows,priceRows,summary:{distinctProjects:projectRows.length,projectVersions:projectRows.reduce((n,p)=>n+p.versions.length,0),overlap:projectRows.filter(p=>p.versions.length>1).length,medicinePriceReferences:priceRows.length,currentPricesEligible:0,priceLeadsHeld:med.priceLeads.length,transportObservations:transport.observations.length},publicationAuthorized:false,executionAuthorized:false};
}
