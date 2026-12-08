// CF-M03 collector candidate: pure offline review, never a deployed Worker.
// This reconstructs source-like rows from a published projection; it is not raw API parity.
// No fetch, credentials, bindings, storage writes, cron, or publication.
// More conservative than the Python collector: conflicting duplicates fail closed;
// round finite positive binary64 values like Python round(x, 3), without hiding raw duplicate conflicts.
// Real raw-response replay and last-good persistence are required before integration.
const CODES=["WLD","CHN","SGP","USA","NLD","DEU","NOR","SWE","DNK","GBR","JPN","KOR","IND","ARE","VNM"];
// Exact binary64 rational rounding to thousandths, ties to even. The scaled
// integer is <= 10^15, exactly representable in binary64 before division.
export function roundPortValue(value){
  if(typeof value!=="number"||!Number.isFinite(value)||value<=0||value>1e12)throw Error("invalid-round-input");
  const view=new DataView(new ArrayBuffer(8));
  view.setFloat64(0,value);
  const bits=view.getBigUint64(0), exponent=Number((bits>>52n)&2047n);
  const mantissa=(bits&((1n<<52n)-1n))+(exponent===0?0n:1n<<52n);
  const shift=exponent===0?-1074:exponent-1023-52;
  const numerator=mantissa*1000n;
  if(shift>=0)return Number(numerator<<BigInt(shift))/1000;
  const denominator=1n<<BigInt(-shift);
  let q=numerator/denominator;
  const twice=2n*(numerator%denominator);
  if(twice>denominator||(twice===denominator&&(q&1n)===1n))q++;
  return Number(q)/1000;
}
export function normalizePortRows(payload, maxYear=2026){
  if(!Number.isInteger(maxYear)||maxYear<2005||maxYear>9999)throw Error("invalid-year-bound");
  if(!Array.isArray(payload)||payload.length!==2||!payload[0]||payload[0].pages!==1||!Array.isArray(payload[1]))throw Error("invalid-or-paginated-response");
  if(payload[1].length>2000)throw Error("row-limit");
  const points=new Map(CODES.map(c=>[c,new Map()]));
  for(const row of payload[1]){
    if(!row||row.indicator?.id!=="IS.SHP.GOOD.TU"||!points.has(row.countryiso3code))continue;
    const year=String(row.date??"");
    if(!/^\d{4}$/.test(year)||+year<2005||+year>maxYear)continue;
    if(typeof row.value!=="number"&&typeof row.value!=="string")continue;
    if(typeof row.value==="string"&&!/^[+-]?(?:\d+(?:\.\d*)?|\.\d+)(?:[eE][+-]?\d+)?$/.test(row.value.trim()))continue;
    const value=Number(row.value);
    if(!Number.isFinite(value)||value<=0||value>1e12)continue;
    const date=year+"-12-31",map=points.get(row.countryiso3code);
    if(map.has(date)&&map.get(date)!==value)throw Error("conflicting-duplicate");
    map.set(date,value);
  }
  const result=CODES.map(code=>({code,history:[...points.get(code)].sort((a,b)=>a[0].localeCompare(b[0])).map(([date,value])=>({date,value:roundPortValue(value)}))})).filter(s=>s.history.length);
  const populated=result.filter(s=>s.history.length>=2);
  if(!populated.some(s=>s.code==="WLD")||populated.length<5)throw Error("insufficient-coverage");
  return result;
}
export function verifyPortReplay(snapshot,maxYear=2026){
  if(!snapshot||snapshot.source?.status!=="ok"||!Array.isArray(snapshot.series))throw Error("bad-replay-snapshot");
  const expected=snapshot.series.map(s=>{
    if(s.unit!=="TEU"||s.frequency!=="annual"||s.isActualRate!==false||s.isBalticBenchmark!==false||!Array.isArray(s.history))throw Error("unexpected-baseline-contract");
    return {code:s.countryCode,history:s.history};
  });
  const rows=expected.flatMap(s=>s.history.map(p=>({indicator:{id:"IS.SHP.GOOD.TU"},countryiso3code:s.code,date:p.date.slice(0,4),value:p.value})));
  const payload=[{pages:1},rows];
  const result=normalizePortRows(payload,maxYear);
  const assert=(ok,label)=>{if(!ok)throw Error("replay:"+label);};
  const rejects=(p,error)=>{try{normalizePortRows(p,maxYear);}catch(e){assert(e.message===error,error);return;}throw Error("replay:expected-"+error);};
  const checks=[];
  assert(JSON.stringify(result)===JSON.stringify(expected),"exact-normalized-observations");checks.push("exact-normalized-observations");
  assert(result.length===snapshot.source.series&&rows.length===snapshot.source.observations,"source-counts");checks.push("source-counts");
  assert(new Set(result.map(s=>s.code)).size===result.length,"unique-geographies");checks.push("unique-geographies");
  rejects([{pages:2},rows],"invalid-or-paginated-response");checks.push("pagination-rejected");
  rejects([{pages:1},rows.filter(r=>r.countryiso3code==="WLD")],"insufficient-coverage");checks.push("sparse-rejected");
  rejects([{pages:1},[...rows,{...rows[0],value:rows[0].value+1}]],"conflicting-duplicate");checks.push("conflicting-duplicate-rejected");
  assert(JSON.stringify(normalizePortRows([{pages:1},[...rows,rows[0]]],maxYear))===JSON.stringify(result),"identical-duplicate");checks.push("identical-duplicate-deduplicated");
  const bad=[{...rows[0],indicator:{id:"WRONG"}},{...rows[0],countryiso3code:"UNKNOWN"},{...rows[0],date:String(maxYear+1)},{...rows[0],value:true},{...rows[0],value:null},{...rows[0],value:"0x10"},{...rows[0],value:-1},{...rows[0],value:Infinity}];
  assert(JSON.stringify(normalizePortRows([{pages:1},[...rows,...bad]],maxYear))===JSON.stringify(result),"invalid-rows");checks.push("invalid-rows-excluded");
  rejects([{pages:1},Array(2001).fill(rows[0])],"row-limit");checks.push("row-limit");
  return {scope:"reconstructed-published-projection-replay-only",geographies:result.length,observations:rows.length,checks};
}


const PROVIDER="World Bank WDI (source: UNCTAD)";
const SOURCE="https://data.worldbank.org/indicator/IS.SHP.GOOD.TU";
const LICENSE="CC BY 4.0 — World Bank WDI / UNCTAD-origin indicator; attribution required";
function index(series,maxYear){
  if(!Array.isArray(series)||!series.length||series.length>15)throw Error("invalid-series");
  const map=new Map(), codes=new Set();
  for(const s of series){
    if(!s||!CODES.includes(s.code)||codes.has(s.code)||!Array.isArray(s.history)||!s.history.length)throw Error("invalid-series");
    codes.add(s.code);
    for(const p of s.history){
      if(!p||typeof p.date!=="string"||!/^\d{4}-12-31$/.test(p.date)||+p.date.slice(0,4)<2005||+p.date.slice(0,4)>maxYear||typeof p.value!=="number"||!Number.isFinite(p.value)||p.value<=0||p.value>1e12)throw Error("invalid-point");
      const key=s.code+":"+p.date;
      if(map.has(key))throw Error("duplicate-point");
      map.set(key,p.value);
    }
  }
  return map;
}
export function assessPortCandidate(snapshot,payload,maxYear=2026){
  // Validate trusted previous projection independently. Never bootstrap from a broken baseline.
  if(snapshot?.source?.status!=="ok"||snapshot.source.sourceUrl!==SOURCE||!Array.isArray(snapshot.series))throw Error("invalid-baseline");
  const prev=snapshot.series.map(s=>{
    if(s.key!=="worldbank:container-port-teu:"+s.countryCode||s.provider!==PROVIDER||s.sourceUrl!==SOURCE||s.license!==LICENSE||s.unit!=="TEU"||s.frequency!=="annual"||s.isActualRate!==false||s.isBalticBenchmark!==false)throw Error("invalid-baseline-contract");
    return {code:s.countryCode,history:s.history};
  });
  const old=index(prev,maxYear);
  if(prev.length!==snapshot.source.series||old.size!==snapshot.source.observations)throw Error("invalid-baseline-count");
  const receipt={scope:"offline-change-review-only",provider:PROVIDER,sourceUrl:SOURCE,license:LICENSE,baselineObservations:old.size,publicationAllowed:false,storageWrites:0};
  try{
    const candidate=normalizePortRows(payload,maxYear), next=index(candidate,maxYear);
    const missing=[...old.keys()].filter(k=>!next.has(k)).sort();
    const revisions=[...old].filter(([k,v])=>next.has(k)&&next.get(k)!==v).map(([k,v])=>({key:k,previous:v,candidate:next.get(k)})).sort((a,b)=>a.key.localeCompare(b.key));
    const additions=[...next.keys()].filter(k=>!old.has(k)).sort();
    return {...receipt,status:missing.length?"retain-last-good":revisions.length?"revision-review":additions.length?"addition-review":"unchanged",candidateObservations:next.size,missing,revisions,additions};
  }catch(e){
    // No upstream data or exception contents returned.
    return {...receipt,status:"retain-last-good",reason:"candidate-invalid",candidateObservations:null,missing:[],revisions:[],additions:[]};
  }
}
export function verifyPortChangeGate(snapshot,maxYear=2026){
  const rows=snapshot.series.flatMap(s=>s.history.map(p=>({indicator:{id:"IS.SHP.GOOD.TU"},countryiso3code:s.countryCode,date:p.date.slice(0,4),value:p.value})));
  const payload=r=>[{pages:1},r], check=(ok,name)=>{if(!ok)throw Error("gate:"+name);checks.push(name);};
  const checks=[], before=JSON.stringify(snapshot);
  const a=assessPortCandidate(snapshot,payload(rows),maxYear);
  check(a.status==="unchanged"&&a.additions.length===0&&a.revisions.length===0,"unchanged-not-new-data");
  const b=assessPortCandidate(snapshot,payload(rows.slice(1)),maxYear);
  check(b.status==="retain-last-good"&&b.missing.length===1,"missing-observation-retained");
  const c=assessPortCandidate(snapshot,payload(rows.filter(r=>r.countryiso3code!=="NOR")),maxYear);
  check(c.status==="retain-last-good"&&c.missing.length===snapshot.series.find(s=>s.countryCode==="NOR").history.length,"missing-geography-retained");
  const d=assessPortCandidate(snapshot,payload(rows.map((r,i)=>i===0?{...r,value:r.value+1}:r)),maxYear);
  check(d.status==="revision-review"&&d.revisions.length===1&&d.additions.length===0,"revision-not-addition");
  const w=rows.filter(r=>r.countryiso3code==="WLD"), latest=Math.max(...w.map(r=>+r.date));
  if(latest<maxYear){
    const e=assessPortCandidate(snapshot,payload([...rows,{...w[0],date:String(latest+1)}]),maxYear);
    check(e.status==="addition-review"&&e.additions.length===1,"new-period-review");
  }
  const f=assessPortCandidate(snapshot,[{pages:2},rows],maxYear);
  check(f.status==="retain-last-good"&&f.reason==="candidate-invalid","invalid-source-retained");
  check([a,b,c,d,f].every(r=>!r.publicationAllowed&&r.storageWrites===0),"no-publication-or-storage");
  check(JSON.stringify(snapshot)===before,"baseline-immutable");
  let rejected=false;try{assessPortCandidate({...snapshot,source:{...snapshot.source,observations:0}},payload(rows),maxYear);}catch{rejected=true;}
  check(rejected,"invalid-baseline-rejected");
  return {checks,baselineObservations:a.baselineObservations};
}
