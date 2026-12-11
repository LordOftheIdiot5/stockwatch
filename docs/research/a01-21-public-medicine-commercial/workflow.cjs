'use strict';
function validateCandidate(c){
 if(!c||c.schemaVersion!=="A01-21-public-medicine-candidate-1"||c.publicationAuthorized!==false||c.executionAuthorized!==false||c.sourceActivationAuthorized!==false)throw Error("not held candidate");
 if(!Array.isArray(c.sources)||!Array.isArray(c.currentPriceEligible)||c.currentPriceEligible.length||!Array.isArray(c.projects)||c.projects.length||!Array.isArray(c.clinicalMilestones)||c.clinicalMilestones.length)throw Error("unapproved collection");
 const sources=new Map();for(const s of c.sources){if(!s.id||sources.has(s.id)||s.rights!=="source-qualified_candidate"||s.internalPublicationApproved!==false||s.rawBytesRetained!==false||s.sourceActivationApproved!==false||!s.attribution||!s.policyUrl||!s.licenceUrl||!Array.isArray(s.fields)||new Set(s.fields).size!==s.fields.length)throw Error("bad source");sources.set(s.id,s)}
 const ids=new Set();for(const [key,rows] of [["price",c.historicalPriceReferences],["procurement",c.procurements],["regulatory",c.regulatoryEvents]]){if(!Array.isArray(rows))throw Error("invalid collection");for(const r of rows){const s=sources.get(r.sourceId);if(!r.id||ids.has(r.id)||!s||Object.keys(r).some(k=>!s.fields.includes(k))||!r.observedOn)throw Error("invalid row");ids.add(r.id);if(key==="price"&&(s.policy!=="nhs"||!Number.isFinite(r.amount)||r.amount<0||r.currentPriceEligible!==false||!r.priceType.includes("Tariff")||!r.dateBasis||(!r.effectiveFrom&&!r.effectiveTo)))throw Error("price scope");if(key==="procurement"&&(s.policy!=="fts"||r.deliveryDate!==null||r.commissioningDate!==null||!Number.isFinite(r.amount)||r.amount<0||r.taxBasis!=="excluding VAT"))throw Error("procurement scope");if(key==="regulatory"&&(s.policy!=="fda"||!/^NCT\d{8}$/.test(r.trialId)||!Number.isInteger(r.participants)||r.participants<=0))throw Error("regulatory scope")}}
 return {rows:ids.size,sourceCount:sources.size,publicRows:0,releaseStatus:"held_pending_exact_lead_approval"};
}

function reconcileExact(prior,d04,d05){
 const unique=(rows,key)=>{const m=new Map();for(const r of rows){const id=r[key];if(typeof id!=="string"||!id||m.has(id))throw Error("duplicate/missing ID");m.set(id,r)}return m};
 const obs=unique(prior.observations,"id"),events=unique(prior.events,"id"),graph=unique(d04.events,"id"),market=unique(d05.events,"id");
 return {observationRefs:[...obs.keys()],eventRefs:[...events.keys()].map(id=>({id,d04:graph.has(id)?id:null,d05:market.has(id)?id:null})),inferredEdges:[],publicationAuthorized:false};
}

function classifyOptionMateriality(grossFloor,option,annualSales,qualifier){
 if(qualifier!=="strict_lower_bound_including_option"||![grossFloor,option,annualSales].every(Number.isFinite)||grossFloor<=0||option<0||grossFloor<=option||annualSales<=0)return null;
 return {grossRatioFloor:grossFloor/annualSales,nonOptionArithmeticRatioFloor:(grossFloor-option)/annualSales,firmAllocation:null,attributableRevenue:null,optionExercise:null};
}
module.exports={validateCandidate,reconcileExact,classifyOptionMateriality};
