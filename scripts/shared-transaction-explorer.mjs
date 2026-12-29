// Read-only synthetic transaction timeline. No acquisition or real-entity joins.
function buildSyntheticTransactionView(record,{asOf=null}={}){
 const obj=x=>x!==null&&typeof x==="object"&&!Array.isArray(x);
 const id=x=>typeof x==="string"&&/^synthetic:[A-Za-z0-9._-]{1,100}$/.test(x);
 const day=x=>typeof x==="string"&&/^\d{4}-\d{2}-\d{2}$/.test(x)&&Number.isFinite(Date.parse(x+"T00:00:00Z"))&&new Date(x+"T00:00:00Z").toISOString().slice(0,10)===x;
 const string=(x,max)=>typeof x==="string"&&x.trim().length>0&&x.length<=max;
 const kinds=["announcement","completion","accounting-disclosure","measurement-revision"];
 const bases=["enterprise-value","equity-value","gross-consideration","net-proceeds","cash-consideration","cash-paid-net-of-acquired-cash","goodwill-residual","combined-market-capitalization"];
 if(!obj(record)||record.dataset!=="synthetic"||!id(record.transactionId)||!id(record.scopeId)||!string(record.title,200)||!Array.isArray(record.parties)||record.parties.length<2||record.parties.length>20||!Array.isArray(record.events)||!record.events.length||record.events.length>250)throw Error("invalid_record");
 if(asOf!==null&&!day(asOf))throw Error("invalid_cutoff");
 const partyIds=new Set();
 const parties=record.parties.map(p=>{
   if(!obj(p)||!id(p.entityId)||partyIds.has(p.entityId)||!string(p.name,200)||!["buyer","seller","target","merger-participant"].includes(p.role))throw Error("invalid_party");
   partyIds.add(p.entityId);return {entityId:p.entityId,name:p.name,role:p.role};
 });
 const eventIds=new Set(),factIds=new Set(),events=[];
 for(const event of record.events){
   if(!obj(event)||!id(event.eventId)||eventIds.has(event.eventId)||!kinds.includes(event.kind)||!day(event.eventDate)||!day(event.publishedDate)||event.publishedDate<event.eventDate||!Array.isArray(event.measurements)||event.measurements.length>50||!obj(event.source)||!id(event.source.documentId)||!string(event.source.section,240)||!partyIds.has(event.source.issuerId)||typeof event.source.reference!=="string"||!/^https:\/\/example\.invalid\/[A-Za-z0-9/_-]{1,180}$/.test(event.source.reference))throw Error("invalid_event");
   eventIds.add(event.eventId);
   const measurements=event.measurements.map(m=>{
     if(!obj(m)||!id(m.factId)||factIds.has(m.factId)||!bases.includes(m.basis)||!day(m.measurementDate)||m.measurementDate>event.publishedDate||!["announced","estimated","final","unknown"].includes(m.status)||typeof m.currency!=="string"||!/^[A-Z]{3}$/.test(m.currency)||!Number.isInteger(m.exponent)||m.exponent<0||m.exponent>4||!(m.reportedMinorUnits===null||typeof m.reportedMinorUnits==="string"&&/^(0|-?[1-9]\d{0,29})$/.test(m.reportedMinorUnits))||!(m.precisionMinorUnits===null||typeof m.precisionMinorUnits==="string"&&/^[1-9]\d{0,29}$/.test(m.precisionMinorUnits)))throw Error("invalid_measurement");
     factIds.add(m.factId);return {factId:m.factId,basis:m.basis,measurementDate:m.measurementDate,status:m.status,currency:m.currency,exponent:m.exponent,reportedMinorUnits:m.reportedMinorUnits,precisionMinorUnits:m.precisionMinorUnits};
   });
   if(asOf===null||event.publishedDate<=asOf)events.push({eventId:event.eventId,kind:event.kind,eventDate:event.eventDate,publishedDate:event.publishedDate,source:{documentId:event.source.documentId,section:event.source.section,issuerId:event.source.issuerId,reference:event.source.reference},measurements});
 }
 events.sort((a,b)=>a.publishedDate.localeCompare(b.publishedDate)||a.eventDate.localeCompare(b.eventDate)||a.eventId.localeCompare(b.eventId));
 // A cutoff view exposes only parties explicitly identified as the publishing entities of eligible events.
 // The title and transaction scope are static synthetic metadata, not a historical archive guarantee.
 const visibleIds=new Set(events.map(e=>e.source.issuerId));
 return {schemaVersion:1,dataset:"synthetic",transactionId:record.transactionId,scopeId:record.scopeId,title:record.title,asOf,parties:asOf===null?parties:parties.filter(p=>visibleIds.has(p.entityId)),events,notice:"Synthetic explorer fixture. Different amount bases, dates and publication sources are not automatically reconciled. No real company, regulatory or investment conclusion."};
}

export {buildSyntheticTransactionView};
