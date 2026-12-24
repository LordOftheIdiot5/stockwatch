// A03-01 held research adapters. No public projection, network or company admission.
const held=r=>r&&typeof r==="object"&&r.publicationAuthorized===false;
const rows=(d,k)=>Array.isArray(d?.[k])?d[k]:[];
const text=x=>typeof x==="string"&&x.trim().length>0;
const url=x=>{try{const u=new URL(x);return u.protocol==="https:"&&!u.username&&!u.password;}catch{return false;}};
export function inputKind(d){
 if(!held(d))return null;
 if(d.schemaVersion==="A01-18-overlay-1"&&d.parent==="8ca10eb921f584243f26c9bc9b93215a735b6de5"&&["prices","annualCostReferences","reimbursementEvents","projects","procurements","events","candidates"].every(k=>Array.isArray(d[k])&&d[k].every(held)))return "medicineOverlay";
 if(d.schemaVersion===1&&["road_rail_procurement_research","european_road_rail_procurement_research"].includes(d.kind)&&["sources","projects","procurement"].every(k=>Array.isArray(d[k])&&d[k].every(held)))return d.kind==="road_rail_procurement_research"?"roadNO":"roadEU";
 return null;
}
export function roadProcurement(packets){
 const out=[];
 for(const d of packets){
  if(!["roadNO","roadEU"].includes(inputKind(d)))continue;
  const sources=new Map(rows(d,"sources").filter(s=>text(s.id)&&url(s.url)).map(s=>[s.id,s]));
  const projects=new Map(rows(d,"projects").filter(p=>text(p.id)&&text(p.name)).map(p=>[p.id,p]));
  for(const r of rows(d,"procurement")){
   const p=projects.get(r.projectId),refs=(r.sourceIds||[r.sourceId]).map(id=>sources.get(id)).filter(Boolean);
   if(!p||!text(r.id)||!text(r.status)||!refs.length)continue;
   out.push({id:r.id,project:p.name,country:p.country||(d.kind==="road_rail_procurement_research"?"NO":null),buyer:p.buyer,status:r.status,date:r.eventDate??null,contractor:r.contractorReported,amount:r.amount??null,completion:r.plannedCompletion??null,sources:refs.map(s=>s.url)});
  }
 }
 const counts=new Map();for(const r of out)counts.set(r.id,(counts.get(r.id)||0)+1);
 return out.filter(r=>counts.get(r.id)===1);
}
export function medicineOverlay(d){
 if(inputKind(d)!=="medicineOverlay")return {prices:[],annual:[],reimbursement:[],projects:[],procurements:[],events:[]};
 const priced=k=>rows(d,k).filter(r=>text(r.id)&&text(r.market)&&text(r.product)&&text(r.currency)&&text(r.priceType)&&Number.isFinite(r.amount)&&r.amount>=0&&url(r.source)&&r.currentPriceEligible===false);
 return {prices:priced("prices"),annual:priced("annualCostReferences"),reimbursement:rows(d,"reimbursementEvents").filter(r=>url(r.source)),projects:rows(d,"projects").filter(r=>text(r.id)&&url(r.source)),procurements:rows(d,"procurements").filter(r=>text(r.id)&&url(r.source)),events:rows(d,"events").filter(r=>text(r.id)&&url(r.source))};
}
