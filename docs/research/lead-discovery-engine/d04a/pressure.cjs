function pressure(d,asOf){
 const day=x=>typeof x==="string"&&/^\d{4}-\d{2}-\d{2}$/.test(x)&&Number.isFinite(Date.parse(x))&&new Date(x).toISOString().slice(0,10)===x;
 const pos=x=>Number.isFinite(x)&&x>0, held=x=>x&&x.publicationAuthorized===false&&x.executionAuthorized===false;
 const auth={publicationAuthorized:false,executionAuthorized:false,admissionAuthorized:false};
 const unique=(a,k="id")=>{const m=new Map();for(const x of a){if(typeof x[k]!=="string"||!x[k]||m.has(x[k]))throw Error("duplicate or absent "+k);m.set(x[k],x)}return m};
 const pct=(a,b)=>(a/b-1)*100, url=x=>typeof x==="string"&&/^https:\/\/[^/\s@?#]+(?:\/|$)/.test(x);
 if(!day(asOf)||!held(d.graph)||!day(d.graph.asOf)||d.graph.asOf>asOf)throw Error("graph cutoff");
 for(const [doc,key] of [[d.supply,"reviewed"],[d.factory,"reviewed"],[d.procurement,"retrievedAt"],[d.ppi,"retrievedAt"]])if(doc.schemaVersion!==1||!day(doc[key]?.slice(0,10))||doc[key].slice(0,10)>asOf)throw Error("snapshot cutoff");
 const ind=unique(d.supply.indicators),plants=unique(d.factory.rows),notices=unique(d.procurement.rows,"publicationNumber"),series=unique(d.ppi.series),findings=[],plan=[],factory=[],prices=[],tasks=[];
 for(const x of ind.values()){
 if(!pos(x.value)||!url(d.supply.sources[x.source])||(x.published&&(!day(x.published)||x.published>asOf)))throw Error("indicator invalid");
 let derived=null;
 if(x.kind==="planned_additions"&&pos(x.baseline)&&x.unit===x.baselineUnit)derived={kind:"planned_additions_relative_to_installed_base",percent:100*x.value/x.baseline,notShortage:true};
 else if(x.kind==="planned_total"&&pos(x.baseline)&&x.unit===x.baselineUnit)derived={kind:"planned_endpoint_minus_baseline",increment:x.value-x.baseline,percent:pct(x.value,x.baseline),notShortage:true};
 const row={id:x.id,region:x.region,equipment:x.equipment,value:x.value,unit:x.unit,period:x.period,kind:x.kind,derived,source:d.supply.sources[x.source],shortageQuantity:null,reason:"Comparable period-specific deliverable supply not established",...auth};plan.push(row);
 if(derived&&Math.abs(derived.percent)>=40)findings.push({id:"D04a|plan|"+x.id,kind:"planning_scale_context",subject:x.equipment,region:x.region,metrics:derived,evidence:[{dataset:"supply",id:x.id}],sourceUrls:[row.source],limitations:["Plan versus installed base, not orders or manufacturing capacity."],...auth});
 }
 for(const x of plants.values()){if(!url(x.source)||!day(x.reported)||x.reported>asOf||!Array.isArray(x.metrics)||x.metrics.some(m=>m.length!==3||!pos(m[1])))throw Error("factory row");factory.push({id:x.id,company:x.company,location:x.location,equipment:x.equipment,status:x.status,target:x.target,metrics:x.metrics,source:x.source,note:x.note,realizedAnnualPhysicalOutput:null,incrementalPhysicalCapacity:null,...auth})}
 const p=d.procurement;if(!day(p.windowStart)||!day(p.windowEnd)||p.windowStart>p.windowEnd||p.windowEnd>p.retrievedAt.slice(0,10)||p.truncated!==false||p.reviewedNotices!==notices.size||p.returnedNotices!==p.totalMatchingNotices||p.reviewedNotices+p.excludedUnverifiedCpv!==p.returnedNotices)throw Error("procurement coverage");
 const categories={transformers:["31170000","31171000","31172000","31173000","31174000","31213200"],switchgear:["31214000"],cables:["31321300","31321500"],static_converters:["31151000"]};
 const noticeCounts={};const counts={};for(const c of Object.keys(categories))counts[c]={ids:[],tenderIds:[],awardNoticeIds:[]};
 for(const n of notices.values()){
 if(!day(n.publicationDate)||n.publicationDate<p.windowStart||n.publicationDate>p.windowEnd||!url(n.source)||!["cn-standard","can-standard"].includes(n.noticeType)||!Array.isArray(n.matchedCpv)||!n.matchedCpv.length||n.matchedCpv.some(c=>!Object.hasOwn(p.codes,c)))throw Error("invalid notice");
 noticeCounts[n.noticeType]=(noticeCounts[n.noticeType]??0)+1;
 for(const [k,codes] of Object.entries(categories))if(n.matchedCpv.some(c=>codes.includes(c))){counts[k].ids.push(n.publicationNumber);counts[k][n.noticeType==="cn-standard"?"tenderIds":"awardNoticeIds"].push(n.publicationNumber)}
 }
 const procurement={windowStart:p.windowStart,windowEnd:p.windowEnd,total: notices.size,noticeCounts,categories:Object.entries(counts).map(([category,v])=>({category,noticeCount:v.ids.length,tenderNotices:v.tenderIds.length,awardNotices:v.awardNoticeIds.length,noticeIds:v.ids.sort(),...auth})),limitations:["Unique publication numbers, not unique contracts; categories overlap; award notices not necessarily distinct supplier awards; no quantity or value inferred."],...auth};
 for(const s of series.values()){if(!url(s.source)||!s.base||!Array.isArray(s.observations))throw Error("series");const m=unique(s.observations,"period");for(const o of m.values())if(!day(o.period)||!o.period.endsWith("-01")||o.period>d.ppi.retrievedAt.slice(0,10)||!pos(o.value)||typeof o.preliminary!=="boolean")throw Error("ppi row");
 const sorted=[...m.values()].sort((a,b)=>a.period.localeCompare(b.period)),latest=sorted.at(-1),prior=m.get(`${Number(latest.period.slice(0,4))-1}${latest.period.slice(4)}`),start=sorted[0],final=sorted.filter(x=>!x.preliminary).at(-1);
 if(!prior||!final)throw Error("ppi comparison missing");
 prices.push({id:s.id,label:s.label,indexBase:s.base,observations:sorted.length,latest,prior,start,lastNonPreliminary:final,yoyPct:pct(latest.value,prior.value),changeSinceStartPct:pct(latest.value,start.value),comparisonPreliminary:latest.preliminary||prior.preliminary,source:s.source,...auth});
 }
 // Never use prices, money, announced multipliers, or installed assets as deliverable physical output.
 const scopeEdges=d.graph.edges.filter(x=>x.role==="documented_scope_category_not_manufacturer");
 for(const x of scopeEdges)if(!held(x)||x.manufacturer!==null||!x.evidence?.length)throw Error("scope edge");
 for(const [theme,category,question] of [["transformer_substation","transformers","Obtain power-class-specific annual MVA or unit throughput, existing order commitments, delivery slots and actual commissioning; separate distribution units from power transformers."],["digital_signalling",null,"Obtain equipment quantities, contracted delivery years and manufacturer-specific capacity, not framework ceiling."],["heavy_vehicle_charging",null,"Obtain confirmed charger counts, power rating, grid connection capacity and equipment supplier awards."],["traction_power",null,"Obtain autotransformer specifications, quantity, procurement award and installation schedule."]]){
 const refs=scopeEdges.filter(x=>x.to==="theme:"+theme);
 if(!refs.length)continue;
 tasks.push({id:"W02|scope|theme:"+theme,existingQueueId:"W02|scope|theme:"+theme,owner:"A01",assignment:"A01-20",kind:"refine_existing_task_not_new_dispatch",scopeEvidence:refs.map(x=>x.id),noticeCategory:category,question,shortageQuantity:null,...auth});
 }
 return {schemaVersion:1,version:"D04a-v1",asOf,plan:plan.sort((a,b)=>a.id.localeCompare(b.id)),factory:factory.sort((a,b)=>a.id.localeCompare(b.id)),procurement,prices:prices.sort((a,b)=>a.id.localeCompare(b.id)),findings:findings.sort((a,b)=>a.id.localeCompare(b.id)),tasks,shortageAssessment:{compatibleDemandSupplyPairs:0,quantifiedShortage:null,reason:"No retained physical annual production and deliverable demand pair with matched geography, equipment specifications and period."},...auth};
}
module.exports={pressure};
