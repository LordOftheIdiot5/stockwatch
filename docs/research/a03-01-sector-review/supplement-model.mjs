// A03 review-only supplements; no I/O or release authority.
export const OPTIONAL=Object.freeze({ssb:'1f1c87962c1f4405f6127e6caa3c980827f0a4c2',geo:'0c13e656f62a85ee3f3bb9841cfb9df9bda65f01',med19:'3442568f4b1085e40c4fbfab7b3eb03c923fcc7d'});
const held=r=>r&&typeof r==='object'&&r.publicationAuthorized===false;
const arr=r=>Array.isArray(r)?r:[];
const fields=['source','scope','metric','period','value','unit','status','priceBasis'];
export function ssbReview(packet,baseline){
 if(!held(packet)||packet.kind!=='ssb_road_rail_public_projection_candidate'||packet.schemaVersion!==1||!packet.sources)throw Error('Invalid SSB candidate');
 const old=arr(baseline?.observations).filter(r=>r.status==='observed'),rows=arr(packet.observations),byId=new Map();
 for(const r of rows){const s=packet.sources[r.source];if(!held(r)||r.status!=='observed'||!Number.isFinite(r.value)||!held(s)||s.publisher!=='Statistics Norway'||s.license!=='CC BY 4.0'||!s.attribution||!['year','quarter'].includes(r.periodFrequency)||byId.has(r.id))throw Error('Invalid SSB row');byId.set(r.id,r);}
 for(const r of old){const n=byId.get(r.id);if(!n||!fields.every(k=>(r[k]??null)===(n[k]??null)))throw Error('Retained observation mismatch');}
 const existing=new Set(old.map(r=>r.id));const additions=rows.filter(r=>!existing.has(r.id));
 if(old.length!==110||rows.length!==150||additions.length!==40||additions.some(r=>r.origin!=='new_official_quarter'||r.periodFrequency!=='quarter'))throw Error('Candidate coverage mismatch');
 return {dataset:packet,retained:old.length,additional:additions.length,publicationAuthorized:false};
}
export function medicalSupplement(packet,model){
 if(!held(packet)||packet.schemaVersion!=='A01-19-overlay-1'||packet.parent!=='db971046c9567a6e2304fd050a1aa4fb8f3920f6')throw Error('Invalid medical supplement');
 const known=new Set(model.projects.filter(p=>p.sector==='medicine').map(p=>p.id));
 const keys=['prices','reimbursementEvents','geography','projectMilestones','procurements','events','candidates','findings'];
 for(const k of keys)if(!Array.isArray(packet[k])||!packet[k].every(held))throw Error('Unheld or absent medical evidence');
 if(packet.prices.some(r=>r.currentPriceEligible!==false||!Number.isFinite(r.amount)))throw Error('Price eligibility');
 const seen=new Set();for(const r of packet.geography){if(!known.has(r.projectId)||seen.has(r.projectId)||r.mapEligible!==false||r.latitude!==null||r.longitude!==null)throw Error('Unverified or duplicate geography');seen.add(r.projectId);}
 if(seen.size!==known.size||packet.projectMilestones.some(r=>!known.has(r.projectId)))throw Error('Medical project join');
 return Object.fromEntries(keys.map(k=>[k,packet[k]]));
}
