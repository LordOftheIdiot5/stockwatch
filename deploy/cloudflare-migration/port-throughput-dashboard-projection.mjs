// CF-M05 offline projection only. Caller must first verify immutable bytes and D1 index via retrievePortVersion. No fetch, pointer, storage or route.
const COUNTRIES={"WLD":"World","CHN":"China","SGP":"Singapore","USA":"United States","NLD":"Netherlands","DEU":"Germany","NOR":"Norway","SWE":"Sweden","DNK":"Denmark","GBR":"United Kingdom","JPN":"Japan","KOR":"South Korea","IND":"India","ARE":"United Arab Emirates","VNM":"Viet Nam"};
const SOURCE="https://data.worldbank.org/indicator/IS.SHP.GOOD.TU";
const LICENSE="CC BY 4.0 — World Bank WDI / UNCTAD-origin indicator; attribution required";
const TERMS="https://www.worldbank.org/ext/en/legal/terms-conditions/datasets";
const PROVIDER="World Bank WDI (source: UNCTAD)";
const DATASET="worldbank-port-traffic";
const NOTICE="Annual country container-port throughput in TEUs; NOT spot freight rates, charter earnings, daily vessel movements or Baltic benchmarks.";
export function projectPortVersion(version){
 const {sha,index,doc}=version??{};
 if(typeof sha!=="string"||!/^[a-f0-9]{64}$/.test(sha)||index?.content_sha!==sha||index.object_key!=="official-statistics/v2/worldbank-port-traffic/objects/"+sha+".json"||index.dataset!==DATASET||index.source_url!==SOURCE||index.license!==LICENSE)throw Error("verified-version-required");
 const stamp=index.first_indexed_check;
 if(typeof stamp!=="string"||!Number.isFinite(Date.parse(stamp))||new Date(stamp).toISOString()!==stamp)throw Error("invalid-acquisition-time");
 if(doc?.schemaVersion!==2||doc.dataset!==DATASET||doc.provider!==PROVIDER||doc.indicator!=="IS.SHP.GOOD.TU"||doc.sourceUrl!==SOURCE||doc.license!==LICENSE||doc.licenseUrl!==TERMS||doc.unit!=="TEU"||doc.frequency!=="annual"||doc.isActualRate!==false||doc.isBalticBenchmark!==false||!Array.isArray(doc.series)||doc.series.length<5||doc.series.length>15)throw Error("archive-contract");
 const byCode=new Map();let count=0,through="";
 for(const s of doc.series){
  if(!s||!Object.hasOwn(COUNTRIES,s.code)||byCode.has(s.code)||!Array.isArray(s.history)||!s.history.length||s.history.length>22)throw Error("archive-series");
  let prior="";
  const history=s.history.map(p=>{
   if(!p||typeof p.date!=="string"||!/^\d{4}-12-31$/.test(p.date)||p.date<"2005-12-31"||p.date>stamp.slice(0,4)+"-12-31"||p.date<=prior||typeof p.value!=="number"||!Number.isFinite(p.value)||p.value<=0||p.value>1e12)throw Error("archive-point");
   prior=p.date;if(p.date>through)through=p.date;count++;return {date:p.date,value:p.value};
  });
  byCode.set(s.code,history);
 }
 if(!byCode.has("WLD")||count>330||index.observations!==count||index.series!==byCode.size||index.through_date!==through)throw Error("archive-index-coverage");
 const series=Object.entries(COUNTRIES).filter(([code])=>byCode.has(code)).map(([code,name])=>{
  const history=byCode.get(code),latest=history.at(-1);
  return {key:"worldbank:container-port-teu:"+code,countryCode:code,label:name+" container port throughput",provider:PROVIDER,category:"Container port activity",unit:"TEU",frequency:"annual",sourceUrl:SOURCE,licenseUrl:TERMS,license:LICENSE,period:latest.date.slice(0,4),value:latest.value,history,observedAt:stamp,isActualRate:false,isBalticBenchmark:false};
 });
 return {generated:stamp,notice:NOTICE,source:{status:"ok",sourceUrl:SOURCE,lastSuccessAt:stamp,series:series.length,observations:count},series};
}
