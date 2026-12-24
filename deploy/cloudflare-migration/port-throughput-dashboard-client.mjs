// Offline candidate for a browser loader. Not imported by the live page.
const PATH="/api/research/port-throughput";
const MAX_BYTES=131072;
const SOURCE="https://data.worldbank.org/indicator/IS.SHP.GOOD.TU";
const LICENSE="CC BY 4.0 — World Bank WDI / UNCTAD-origin indicator; attribution required";
const TERMS="https://www.worldbank.org/ext/en/legal/terms-conditions/datasets";
const PROVIDER="World Bank WDI (source: UNCTAD)";
const CODES=new Set("WLD CHN SGP USA NLD DEU NOR SWE DNK GBR JPN KOR IND ARE VNM".split(" "));
function points(doc){
 if(!Array.isArray(doc?.series)||doc.series.length<5||doc.series.length>15)throw Error("series");
 const m=new Set(),codes=new Set();
 for(const s of doc.series){
  if(!CODES.has(s.countryCode)||codes.has(s.countryCode)||s.key!=="worldbank:container-port-teu:"+s.countryCode||s.provider!==PROVIDER||s.sourceUrl!==SOURCE||s.license!==LICENSE||s.licenseUrl!==TERMS||s.unit!=="TEU"||s.frequency!=="annual"||s.isActualRate!==false||s.isBalticBenchmark!==false||typeof s.label!=="string"||!Array.isArray(s.history)||!s.history.length||s.history.length>22)throw Error("series-contract");
  codes.add(s.countryCode);let prev="";
  for(const p of s.history){
   if(!p||typeof p.date!=="string"||!/^20\d\d-12-31$/.test(p.date)||p.date<"2005-12-31"||p.date<=prev||typeof p.value!=="number"||!Number.isFinite(p.value)||p.value<=0||p.value>1e12)throw Error("point");
   prev=p.date;m.add(s.countryCode+":"+p.date);
  }
  const last=s.history.at(-1);
  if(s.value!==last.value||s.period!==last.date.slice(0,4))throw Error("latest-point");
 }
 if(!codes.has("WLD")||m.size>330)throw Error("coverage");
 return m;
}
async function body(response){
 if(!response.ok||response.status!==200||!/^application\/json(?:;|$)/i.test(response.headers.get("content-type")||"")||response.headers.get("x-nordl-data-mode")!=="verified-archive"||!response.body)throw Error("http");
 const declared=response.headers.get("content-length");if(declared!==null&&(!/^\d+$/.test(declared)||Number(declared)>MAX_BYTES))throw Error("length");
 const reader=response.body.getReader(),parts=[];let n=0;
 try{for(;;){const {done,value}=await reader.read();if(done)break;if(!(value instanceof Uint8Array)||n+value.length>MAX_BYTES)throw Error("length");n+=value.length;parts.push(value);}}
 finally{try{await reader.cancel();}finally{reader.releaseLock();}}
 const bytes=new Uint8Array(n);let offset=0;for(const p of parts){bytes.set(p,offset);offset+=p.length;}
 return JSON.parse(new TextDecoder("utf-8",{fatal:true}).decode(bytes));
}
export async function loadPortDashboardCandidate({enabled=false,staticData,fetcher=globalThis.fetch,now=Date.now(),timeoutMs=1500}={}){
 // Static data is already owned by the existing release loader; never delete it.
 const fallback=reason=>({data:staticData,mode:"existing-static",reason});
 if(enabled!==true)return fallback("disabled");
 let prior;
 try{prior=points(staticData);if(!Number.isFinite(now)||!Number.isFinite(Date.parse(staticData.source?.lastSuccessAt)))throw Error("baseline");}catch{return fallback("baseline-unverified");}
 const ctrl=new AbortController();let timer;
 try{
  const work=(async()=>{
   const response=await fetcher(PATH,{method:"GET",credentials:"omit",redirect:"error",signal:ctrl.signal,headers:{Accept:"application/json"}});
   const d=await body(response),next=points(d);
   const at=Date.parse(d.source?.lastSuccessAt);
   if(d.source?.status!=="ok"||d.source.sourceUrl!==SOURCE||d.source.observations!==next.size||d.source.series!==d.series.length||!Number.isFinite(at)||at>now||at<Date.parse(staticData.source.lastSuccessAt)||typeof d.notice!=="string"||!d.notice.includes("Annual country container-port throughput")||d.series.some(s=>s.observedAt!==d.source.lastSuccessAt||s.history.at(-1).date.slice(0,4)>new Date(at).toISOString().slice(0,4)))throw Error("freshness");
   if([...prior].some(k=>!next.has(k)))throw Error("coverage");
   return {data:d,mode:"verified-archive",reason:null};
  })();
  // Bound the full operation even if an injected transport ignores abort.
  const timeout=new Promise((_,reject)=>{timer=setTimeout(()=>{ctrl.abort();reject(Error("timeout"));},Math.min(3000,Math.max(1,Number.isFinite(timeoutMs)?timeoutMs:1500)));});
  return await Promise.race([work,timeout]);
 }catch{return fallback("archive-unavailable-or-unverified");}
 finally{clearTimeout(timer);ctrl.abort();}
}
