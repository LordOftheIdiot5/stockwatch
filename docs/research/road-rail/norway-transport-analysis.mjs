export function analyze(d){
 const seen=new Set(),m=new Map();
 for(const r of d.observations){
  if(!d.sources[r.source]||seen.has(r.id)||!Number.isFinite(r.value)||r.value<0||!r.unit||!r.scope||!r.period||r.publicationAuthorized!==false||r.sourceBytesArchived!==false)throw Error('invalid observation');
  if(r.id!==[r.source,r.scope,r.metric,r.period,r.status].join('|'))throw Error('identity mismatch');
  seen.add(r.id);m.set(r.id,r);
 }
 const get=(s,c,k,p,t)=>{const x=m.get([s,c,k,p,t].join('|'));if(!x)throw Error('missing observation');return x;};
 function change(s,c,k,p0,p1,t){const a=get(s,c,k,p0,t),b=get(s,c,k,p1,t);if(a.unit!==b.unit||a.priceBasis!==b.priceBasis||a.value===0||/^\d{4}$/.test(p0)!==/^\d{4}$/.test(p1))throw Error('incompatible comparison');return (b.value/a.value-1)*100;}
 const ratio=(scope,period)=>{const x=get('domestic',scope,'freight_work',period,'observed'),y=get('domestic','mainland_freight','freight_work',period,'observed');if(x.unit!==y.unit||y.value<=0)throw Error('denominator');return 100*x.value/y.value;};
 return {observations:seen.size,sourceCount:Object.keys(d.sources).length,observed: d.observations.filter(r=>r.status==='observed').length,planMaintenancePct:change('ntp','all_transport','operations_maintenance','2022-2033','2025-2036','plan_annual_average'),planMajorPct:change('ntp','all_transport','major_investment','2022-2033','2025-2036','plan_annual_average'),nationalLorryFreight2025Pct:change('lorry','NO_lorries_national','freight_work','2024','2025','observed'),nationalLorryFreightQ2Pct:change('lorry','NO_lorries_national','freight_work','2025-Q2','2026-Q2','observed'),railMainlandShare2024:ratio('rail_freight','2024'),railMainlandShare2025:ratio('rail_freight','2025'),roadMainlandShare2025:ratio('road_freight','2025')};
}
