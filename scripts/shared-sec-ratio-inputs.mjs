// Offline input coverage diagnosis; no fills, aliases, rankings or changes to facts.
import {annualRatios} from './shared-sec-ratios.mjs';
const defs={revenue:['RevenueFromContractWithCustomerExcludingAssessedTax','Revenues','SalesRevenueNet'],operatingIncome:['OperatingIncomeLoss'],netIncome:['NetIncomeLoss'],operatingCash:['NetCashProvidedByUsedInOperatingActivities'],capex:['PaymentsToAcquirePropertyPlantAndEquipment'],assets:['Assets'],liabilities:['Liabilities'],equity:['StockholdersEquity']};
const stock=new Set(['assets','liabilities','equity']);
const forms=new Set(['10-K','10-K/A','20-F','20-F/A','40-F','40-F/A']);
function diagnoseRatioInputs(snapshot,{asOf}={}){
 const result=annualRatios(snapshot,{asOf}),eligible=snapshot.observations.filter(r=>r.filed<=asOf&&forms.has(r.form));
 const counts={},latest={},unavailableRatioReasons={};
 let periodBlocked=0;
 const increment=(o,key,status)=>{o[key]??={};o[key][status]=(o[key][status]??0)+1};
 for(const [i,p] of result.periods.entries()){
  const last=i===result.periods.length-1;
  for(const [k,v] of Object.entries(p.ratios))if(v.basisPoints===null)increment(unavailableRatioReasons,k,v.reason);
  if(!p.accession){periodBlocked++;continue}
  for(const [key,tags] of Object.entries(defs)){
   const start=stock.has(key)?null:p.start;
   const samePeriod=eligible.filter(r=>tags.includes(r.tag)&&r.end===p.end&&r.start===start);
   const selected=samePeriod.filter(r=>r.accession===p.accession&&r.filed===p.selectedFiled);
   let status;
   if(selected.length>1)status=new Set(selected.map(r=>r.value)).size===1?'multiple-concepts-equal-value':'multiple-concepts-different-value';
   else if(selected.length===1)status=Number.isSafeInteger(selected[0].value)?'selected-single':'selected-unsupported-precision';
   else if(samePeriod.length)status='other-retained-annual-filing';
   else if(eligible.some(r=>tags.includes(r.tag)&&r.end===p.end))status='incompatible-period';
   else status='not-retained-for-exact-period';
   increment(counts,key,status);if(last)increment(latest,key,status);
  }
 }
 return {schemaVersion:1,cik:snapshot.cik,asOf,periods:result.periods.length,periodBlocked,counts,latest,unavailableRatioReasons,notice:'Input slots, not distinct accounting errors. Other retained annual filing means an exact concept-family/unit/period candidate within cutoff, not an approved cross-filing fill. Equal numeric values do not establish semantic equivalence. Not retained for exact period does not establish absent from original filing or entire issuer archive.'};
}
export {diagnoseRatioInputs};
