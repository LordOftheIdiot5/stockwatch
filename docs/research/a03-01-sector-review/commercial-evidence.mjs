// A03 local-review commercial evidence. No identity admission or publication authority.
const held=r=>r&&typeof r==="object"&&r.publicationAuthorized===false;
const str=x=>typeof x==="string"&&x.trim().length>0;
const https=x=>{try{const u=new URL(x);return u.protocol==="https:"&&!u.username&&!u.password;}catch{return false;}};
const arr=x=>Array.isArray(x)?x:[];
export const listingIds=Object.freeze({"Eckert & Ziegler SE":"EUZ.DE","Elekta AB":"EKTA-B.ST","Ion Beam Applications SA":"IBAB.BR","Thor Medical ASA":"TRMED.OL"});
export function existingListing(name){return Object.hasOwn(listingIds,name)?listingIds[name]:null;}
export function projectCommercialEvidence(versions){
 const grouped=new Map();
 for(const {record:r,origin} of versions){
  if(!held(r)||!str(r.id)||!str(origin))continue;
  for(const [field,kind] of [["contractors","Construction contractor"],["equipmentSuppliers","Equipment supplier"],["suppliers","Reported supplier"]]){
   for(const c of arr(r[field])){
    if(!c||!str(c.name)||!str(c.role)||!https(c.source)||c.publicationAuthorized===true)continue;
    const key=JSON.stringify([r.id,kind,c.name,c.role,c.source]);
    if(!grouped.has(key))grouped.set(key,{projectId:r.id,projectName:r.name||r.id,kind,name:c.name,role:c.role,source:c.source,origins:[]});
    const item=grouped.get(key);if(!item.origins.includes(origin))item.origins.push(origin);
   }
  }
 }
 return [...grouped.values()].map(r=>({...r,listingId:existingListing(r.name)}));
}
export function relationshipEvidence(medicine){
 if(!held(medicine))return [];
 const out=new Map();
 for(const r of arr(medicine.relationships)){
  if(!held(r)||![r.supplier,r.customer,r.role].every(str)||!https(r.source))continue;
  const key=JSON.stringify([r.supplier,r.customer,r.role,r.source]);
  if(!out.has(key))out.set(key,{party:r.supplier,counterparty:r.customer,role:r.role,source:r.source,listingId:existingListing(r.supplier)});
 }
 return [...out.values()];
}
export function candidateEvidence(medicine){
 if(!held(medicine))return [];
 return arr(medicine.candidates).filter(r=>held(r)&&str(r.name)&&str(r.status)&&https(r.source)).map(r=>({name:r.name,status:r.status,source:r.source}));
}
export function findingEvidence(medicine){
 if(!held(medicine))return [];
 return arr(medicine.findings).filter(r=>held(r)&&[r.name,r.finding,r.counterEvidence].every(str)&&Array.isArray(r.sources)&&r.sources.length>0&&r.sources.every(https)).map(r=>({name:r.name,finding:r.finding,counterEvidence:r.counterEvidence,sources:[...new Set(r.sources)]}));
}
