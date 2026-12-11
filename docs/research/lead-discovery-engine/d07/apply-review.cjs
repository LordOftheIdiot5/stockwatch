function applyReview(d,pins,asOf){
 const held=x=>x&&x.publicationAuthorized===false&&x.executionAuthorized===false;
 const day=x=>typeof x==="string"&&/^\d{4}-\d{2}-\d{2}$/.test(x)&&Number.isFinite(Date.parse(x))&&new Date(x).toISOString().slice(0,10)===x;
 const url=x=>typeof x==="string"&&/^https:\/\/[^/\s@?#]+(?:\/|$)/.test(x);
 const idx=(arr,key="id")=>{const m=new Map();for(const x of arr){if(!x||typeof x[key]!=="string"||!x[key]||m.has(x[key]))throw Error("duplicate identity");m.set(x[key],x)}return m};
 const flags={publicationAuthorized:false,executionAuthorized:false};const p=idx(pins,"key");
 if(!day(asOf)||["editorial","revision","overlay"].some(k=>!held(d[k])||!day(d[k].asOf)||d[k].asOf>asOf||!p.has(k)))throw Error("authority/cutoff");
 const e=d.editorial,v=d.revision,o=d.overlay,u=o.uppsalaRevision;
 // A pinned ancestry check, not authentication of the runtime bytes.
 if(v.prior.blob!==p.get("editorial").blob||v.overlay.blob!==p.get("overlay").blob||v.overlay.commit!==p.get("overlay").commit||v.status!=="revision_required_before_editorial_use"||!held(u)||JSON.stringify(v.revision)!==JSON.stringify(u))throw Error("revision ancestry");
 const cases=idx(e.cases),old=cases.get(v.caseId),sources=idx(o.sourceRegister),findings=idx(o.findings),capacity=idx(o.capacityAndDelivery);
 if(!held(old)||old.briefingEligible!==false||old.id!=="contract|"+u.id||v.prior.caseId!==old.id||!day(u.revisionObservedOn)||u.revisionObservedOn>asOf)throw Error("case identity");
 const g=u.allocation,m=u.materiality;
 if(g.grossValueLowerBoundEUR!==old.metrics.grossLowerBoundEUR||m.denominatorValueEUR!==old.metrics.fySalesEUR||!Number.isFinite(g.optionalScopeEUR)||g.optionalScopeEUR<=0||g.optionalScopeEUR>=g.grossValueLowerBoundEUR||g.nonOptionArithmeticFloorEUR!==g.grossValueLowerBoundEUR-g.optionalScopeEUR||g.firmContractAmountEUR!==null||g.attributableRevenueEUR!==null||g.optionExercised!==null||!day(m.grossBidKnownFrom)||!day(m.nonOptionKnownFrom)||m.grossBidKnownFrom>m.nonOptionKnownFrom||m.nonOptionKnownFrom>u.revisionObservedOn)throw Error("changed scope requires review");
 const refs=u.sourceIds.map(id=>{const s=sources.get(id);if(!held(s)||!url(s.url)||!day(s.observedOn)||s.observedOn>o.asOf)throw Error("source");return {dataset:"overlay",id:u.id,sourceId:id,url:s.url,observedOn:s.observedOn}});
 const metrics={grossLowerBoundEUR:g.grossValueLowerBoundEUR,optionalScopeEUR:g.optionalScopeEUR,nonOptionArithmeticFloorEUR:g.nonOptionArithmeticFloorEUR,fySalesEUR:m.denominatorValueEUR,grossStrictLowerBoundPct:g.grossValueLowerBoundEUR/m.denominatorValueEUR*100,nonOptionStrictArithmeticLowerBoundPct:g.nonOptionArithmeticFloorEUR/m.denominatorValueEUR*100,firmContractAmountEUR:null,attributableRevenue:null,grossBidKnownFrom:m.grossBidKnownFrom,optionScopeKnownFrom:m.nonOptionKnownFrom};
 if(JSON.stringify(metrics)!==JSON.stringify(v.correctedMetrics))throw Error("derived revision mismatch");
 const amended={...old,refs:[...old.refs,...refs],metrics,revisionNumber:2,revisionObservedOn:u.revisionObservedOn,reviewState:"revision_applied_pending_independent_acceptance",limitations:[...new Set([...old.limitations,...u.limitations,"Original gross scope includes optional works; gross bid announcement and option detail are different disclosure stages. No firm amount established."])],counterEvidence:"€180m optional scope included in gross lower bound; exercise, allocation and actual delivery remain unverified.",briefingEligible:false,...flags};
 const history=[{caseId:old.id,version:1,active:false,reason:"superseded_by_option_scope_revision",sourceBlob:p.get("editorial").blob,case:old,...flags},{caseId:old.id,version:2,active:true,sourceBlob:p.get("revision").blob,case:amended,...flags}];
 const active=[...cases.values()].map(c=>{if(!held(c)||c.briefingEligible!==false)throw Error("case authority");return c.id===old.id?amended:c});
 const outcomes=[];const allowed=["revise","investigate","held","reverify_not_duplicate","identity_only"];
 for(const x of findings.values()){
  if(!held(x)||!allowed.includes(x.disposition)||!x.finding||!x.counterEvidence)throw Error("disposition");
  let caseId=null,category=x.disposition;
  if(x.id==="A01-21-F1"){if(x.eventId!==u.id||category!=="revise")throw Error("revision event");caseId=old.id}
  if(x.id==="A01-21-F6"){caseId="finance:grk:2026-9M";if(x.eventId!=="report:grk:2026-10-27")throw Error("GRK report")}
  if(x.id==="A01-21-F7"){caseId="finance:peab:2026-9M";if(x.eventId!=="report:peab:2026-10-28")throw Error("Peab report")}
  if(x.id==="A01-21-F8"){caseId="finance:ht:2026-9M";if(x.eventId!=="report:ht:2026-11-05")throw Error("HT report")}
  if(category==="investigate"&&!capacity.has(x.eventId))throw Error("capacity evidence");
  if(caseId&&!cases.has(caseId))throw Error("missing case");
  outcomes.push({id:x.id,eventId:x.eventId,caseId,category,claim:x.finding,counterEvidence:x.counterEvidence,reviewStatus:"agent_reported_not_independent_outcome_label",marketOutcome:null,...flags});
 }
 const counts={};for(const x of outcomes)counts[x.category]=(counts[x.category]??0)+1;
 if(o.d05Eligibility.length!==12||o.d05Eligibility.some(x=>!held(x)||x.eligible!==false||x.returns!==null))throw Error("market eligibility changed");
 return {schemaVersion:1,version:"D07-review-v1",asOf,editionKey:`D07-review-v1|${p.get("editorial").blob}|${p.get("revision").blob}`,editionType:"research_revision_not_public_briefing",activeCases:active,history,outcomes,counts,performance:{eligibleMarketOutcomes:0,independentOutcomeLabels:0,precision:null,falsePositiveRate:null,expectedReturn:null,reason:"Selected agent follow-ups are not a representative labeled evaluation set."},approvedDaily:[],approvedWeekly:[],...flags};
}
module.exports={applyReview};
