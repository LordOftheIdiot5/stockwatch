function reconcile(packets,previous,asOf){
 const day=s=>typeof s==="string"&&/^\d{4}-\d{2}-\d{2}$/.test(s)&&Number.isFinite(Date.parse(s))&&new Date(s).toISOString().slice(0,10)===s;
 const canonical=x=>{if(x===null||typeof x==="boolean"||typeof x==="string")return x;if(typeof x==="number"&&Number.isFinite(x))return x;if(Array.isArray(x))return x.map(canonical);if(x&&typeof x==="object")return Object.fromEntries(Object.keys(x).sort().map(k=>[k,canonical(x[k])]));throw Error("invalid payload")};
 const signature=x=>JSON.stringify(canonical(x));
 if(!day(asOf)||!Array.isArray(previous))throw Error("invalid replay");
 const records=[],events=new Map(),ids=new Set(),old=new Map();
 for(const x of previous){if(!x||typeof x.id!=="string"||old.has(x.id)||typeof x.contentKey!=="string"||x.publicationAuthorized!==false||x.executionAuthorized!==false)throw Error("invalid prior ledger");const {engine,eventKey,subject,period,metric,evidence,urls,limitations,knownFrom}=x;if(!day(knownFrom)||knownFrom>asOf||signature({engine,eventKey,subject,period,metric,evidence,urls,limitations,knownFrom})!==x.contentKey)throw Error("prior content mismatch");old.set(x.id,x)}
 for(const [engine,packet] of Object.entries(packets).sort(([a],[b])=>a.localeCompare(b))){
 if(!["d01","d02","d03"].includes(engine)||packet.publicationAuthorized!==false||packet.executionAuthorized!==false||!day(packet.asOf)||packet.asOf>asOf||!Array.isArray(packet.findings))throw Error("invalid engine packet");
 for(const x of packet.findings){
 if(typeof x.id!=="string"||ids.has(x.id)||x.publicationAuthorized!==false||x.executionAuthorized!==false||!day(x.knownFrom)||x.knownFrom>packet.asOf)throw Error("invalid finding");ids.add(x.id);
 let eventKey,subject,period,metric,evidence,urls,limitations;
 if(engine==="d02"){eventKey=`contract|${x.eventId}`;subject=x.company;period=x.signature;metric={amountEURm:x.amountEURm,revenueScalePct:x.revenueScalePct,backlogScalePct:x.backlogScalePct,backlogState:x.backlogState};evidence=x.evidence;urls=x.evidence.urls;limitations=[x.limitation]}
 else {subject=x.subject;period=x.period;metric=x.metrics;evidence=x.evidence;urls=x.sourceUrls;limitations=x.limitations;eventKey=x.rule==="historical_tariff_shock"?`tariff|GB|Mounjaro KwikPen|${x.period}|${urls[0]}`:`${x.rule}|${subject}|${period}`}
 if(!subject||!period||!urls?.length||!urls.every(u=>typeof u==="string"&&/^https:\/\/[^/\s@]+/.test(u))||!evidence||!limitations?.length)throw Error("missing evidence");
 const payload={engine,eventKey,subject,period,metric,evidence,urls:[...new Set(urls)].sort(),limitations,knownFrom:x.knownFrom};
 const contentKey=signature(payload),previousRow=old.get(x.id);
 const status=!previousRow?"new_to_register":previousRow.contentKey===contentKey?"unchanged":"revised";
 const record={id:x.id,...payload,contentKey,status,publicationAuthorized:false,executionAuthorized:false};
 records.push(record);if(!events.has(eventKey))events.set(eventKey,[]);events.get(eventKey).push(x.id);
 }}
 const missing=[...old.keys()].filter(id=>!ids.has(id)).sort();
 return {schemaVersion:1,asOf,records:records.sort((a,b)=>a.id.localeCompare(b.id)),eventGroups:[...events].sort(([a],[b])=>a.localeCompare(b)).map(([eventKey,memberIds])=>({eventKey,memberIds:memberIds.sort(),publicationAuthorized:false,executionAuthorized:false})),missingFromCurrentRun:missing,publicationAuthorized:false,executionAuthorized:false};
}
module.exports={reconcile};
