// Review-only geography and project investment selectors. No geocoding, I/O or publication authority.
const str=x=>typeof x==="string"&&x.trim().length>0;
const hold=x=>x&&typeof x==="object"&&x.publicationAuthorized===false;
const https=x=>{try{const u=new URL(x);return u.protocol==="https:"&&!u.username&&!u.password;}catch{return false;}};
const day=x=>typeof x==="string"&&/^\d{4}-\d{2}-\d{2}$/.test(x)&&Number.isFinite(Date.parse(x))&&new Date(x).toISOString().slice(0,10)===x;
export function geoPoints(packet,versions){
 const known=new Set(versions.map(v=>v.record.id)), valid=[],seen=new Set(),duplicates=new Set();
 if(!hold(packet)||packet.kind!=="a03_project_coordinates_review"||packet.schemaVersion!==1||!Array.isArray(packet.points))return valid;
 for(const p of packet.points){
  if(!hold(p)||!known.has(p.projectId)||!str(p.label)||!https(p.source)||!day(p.observedOn)||!["site","municipality","route_reference"].includes(p.precision)||!Number.isFinite(p.lat)||!Number.isFinite(p.lon)||Math.abs(p.lat)>85||Math.abs(p.lon)>180)continue;
  if(seen.has(p.projectId)){duplicates.add(p.projectId);continue;}
  seen.add(p.projectId);valid.push({projectId:p.projectId,label:p.label,lat:p.lat,lon:p.lon,precision:p.precision,source:p.source,observedOn:p.observedOn});
 }
 return valid.filter(p=>!duplicates.has(p.projectId));
}
export function coordinateLayout(points){
 if(!points.length)return [];
 const rad=Math.PI/180, center=points.reduce((s,p)=>s+p.lat,0)/points.length, factor=Math.cos(center*rad);
 const xs=points.map(p=>p.lon*factor),ys=points.map(p=>p.lat),xmin=Math.min(...xs),xmax=Math.max(...xs),ymin=Math.min(...ys),ymax=Math.max(...ys);
 // Avoid misleading connections across the antimeridian.
 if(Math.max(...points.map(p=>p.lon))-Math.min(...points.map(p=>p.lon))>180)return [];
 const scale=Math.min(640/Math.max(xmax-xmin,0.1),320/Math.max(ymax-ymin,0.1));
 return points.map((p,i)=>({...p,x:360+(xs[i]-(xmin+xmax)/2)*scale,y:200-(ys[i]-(ymin+ymax)/2)*scale}));
}
export function budgetVersions(versions){
 const out=[];
 for(const {record:r,origin} of versions){
  if(!hold(r)||!str(r.id)||!https(r.source))continue;
  if(Number.isFinite(r.budget)&&r.budget>=0)out.push({id:r.id,name:r.name||r.id,origin,value:r.budget,unit:r.currency??null,basis:r.budgetBasis??null,source:r.source,date:r.disclosed??null});
  for(const o of Array.isArray(r.observations)?r.observations:[]){
   if(!o||!["project_cost_ceiling","project_control_budget","cost_ceiling","control_budget","project_budget","estimated_cost","cost_ceiling_nok","control_budget_nok"].includes(o.metric)||!Number.isFinite(o.value)||o.value<0)continue;
   out.push({id:r.id,name:r.name||r.id,origin,value:o.value,unit:o.unit??null,basis:o.basis??null,source:r.source,date:r.disclosed??null});
  }
 }
 return out;
}
