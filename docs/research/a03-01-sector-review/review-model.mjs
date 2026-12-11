// A03 local-review selectors. No publication authority or I/O.
export const held = r => r !== null && typeof r === "object" && r.publicationAuthorized === false;
const own = (o,k) => o != null && Object.hasOwn(o,k);
const str = x => typeof x === "string" && x.trim().length > 0;
export function periodInfo(p) {
  if (typeof p !== "string") return null;
  const m = /^(\d{4})(?:-Q([1-4]))?$/.exec(p);
  if (!m) return null;
  const year = Number(m[1]), q = m[2] ? Number(m[2]) : null;
  return {year, frequency:q ? "quarterly" : "annual", index:q ? year*4+q-1 : year};
}
export function groupTransport(d) {
  const groups = new Map();
  for (const r of Array.isArray(d?.observations) ? d.observations : []) {
    if (!held(r) || ![r.id,r.period,r.scope,r.metric,r.unit,r.status,r.source].every(str) || !Number.isFinite(r.value) || !own(d.sources,r.source)) continue;
    const key = JSON.stringify([r.scope,r.metric,r.unit,r.status,r.priceBasis??null,r.source,periodInfo(r.period)?.frequency??"plan interval"]);
    if (!groups.has(key)) groups.set(key,[]);
    groups.get(key).push(r);
  }
  return groups;
}
export function selectTransport(rows,range="all") {
  const all = [...rows].sort((a,b)=>a.period.localeCompare(b.period));
  const chronological = all.length>0 && all.every(r=>periodInfo(r.period));
  const last = all.at(-1), latest = chronological ? periodInfo(last.period) : null;
  const selected = chronological && ["1","3","5","10"].includes(range) ? all.filter(r=>periodInfo(r.period).year>=latest.year-Number(range)+1) : all;
  const unique = new Set(all.map(r=>r.period)).size===all.length;
  const chartable = unique && selected.length>=2 && chronological && selected.every((r,i)=>r.status==="observed" && (!i || periodInfo(r.period).index===periodInfo(selected[i-1].period).index+1));
  let comparison=null;
  if (unique && latest && last.status==="observed") {
    const lag=latest.frequency==="quarterly" ? 4 : 1;
    const previous=all.find(r=>r.status==="observed" && periodInfo(r.period)?.index===latest.index-lag);
    if (previous && previous.value!==0) comparison={period:previous.period,latest:last.period,percent:(last.value-previous.value)/Math.abs(previous.value)*100};
  }
  return {selected,chartable,comparison,latest:last??null};
}
export function projectVersions(index,medicine,kind) {
  const out=[], seen=new Set();
  const isRoad=id=>id==="project:NO:nykirke-barkaker";
  function append(record,origin) {
    if (!held(record)||!str(record.id)||!str(record.source)||(kind==="road"?!isRoad(record.id):isRoad(record.id))) return;
    const key=JSON.stringify([record.id,origin,record]);
    if (!seen.has(key)) {seen.add(key);out.push({record,origin});}
  }
  if (held(index)) for (const p of Array.isArray(index.projects)?index.projects:[]) {
    if (!held(p)||!Array.isArray(p.versions)) continue;
    for (const v of p.versions) if (v?.record?.id===p.id && str(v.origin)) append(v.record,v.origin);
  }
  if (kind==="medicine" && held(medicine)) for (const p of Array.isArray(medicine.projects)?medicine.projects:[]) append(p,"a01_17");
  return out.sort((a,b)=>a.record.id.localeCompare(b.record.id)||a.origin.localeCompare(b.origin));
}
export function priceReferences(medicine) {
  const refs=[], seen=new Set(), duplicates=new Set();
  if (!held(medicine)) return refs;
  for (const row of Array.isArray(medicine.prices)?medicine.prices:[]) {
    if (!held(row)||![row.id,row.product,row.market,row.currency,row.strength,row.form,row.pack,row.source].every(str)) continue;
    for (const q of Array.isArray(row.prices)?row.prices:[]) {
      if (!q||!str(q.type)||!Number.isFinite(q.amount)||q.amount<0) continue;
      const key=JSON.stringify([row.id,row.market,row.currency,q.type,row.priceEffectiveDate??null,row.observedOn??null]);
      if (seen.has(key)) {duplicates.add(key);continue;}
      seen.add(key);refs.push({key,row,q,currentPriceEligible:false});
    }
  }
  return refs.filter(r=>!duplicates.has(r.key));
}
