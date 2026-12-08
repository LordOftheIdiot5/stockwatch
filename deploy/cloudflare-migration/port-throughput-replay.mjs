// CF-M03 collector candidate: pure offline review, never a deployed Worker.
// This reconstructs source-like rows from a published projection; it is not raw API parity.
// No fetch, credentials, bindings, storage writes, cron, or publication.
// More conservative than the Python collector: conflicting duplicates fail closed;
// raw finite numeric values are retained here, not rounded to Python's 3 decimals.
// A real raw-response replay, explicit rounding policy and last-good merge are required before integration.
const CODES=["WLD","CHN","SGP","USA","NLD","DEU","NOR","SWE","DNK","GBR","JPN","KOR","IND","ARE","VNM"];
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
  const result=CODES.map(code=>({code,history:[...points.get(code)].sort((a,b)=>a[0].localeCompare(b[0])).map(([date,value])=>({date,value}))})).filter(s=>s.history.length);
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
