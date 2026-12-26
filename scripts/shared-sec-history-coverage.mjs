// Offline onboarding coverage, not financial statement completeness or backtest eligibility.
import {annualRatios} from "./shared-sec-ratios.mjs";
const forms=new Set(["10-K","10-K/A","20-F","20-F/A","40-F","40-F/A"]);
const tags={revenue:["RevenueFromContractWithCustomerExcludingAssessedTax","Revenues","SalesRevenueNet"],netIncome:["NetIncomeLoss"],operatingCash:["NetCashProvidedByUsedInOperatingActivities"],capex:["PaymentsToAcquirePropertyPlantAndEquipment"]};
function consecutive(years){
 let longest=0,run=0,previous=null;
 for(const y of years){run=previous===null||y===previous+1?run+1:1;longest=Math.max(longest,run);previous=y}
 return longest;
}
function annualHistoryCoverage(snapshot,{asOf}={}){
 const result=annualRatios(snapshot,{asOf}); // validate all retained facts before filtering
 const periods=new Map();
 for(const r of snapshot.observations){
  if(r.filed>asOf||!forms.has(r.form)||r.start===null)continue;
  const days=(Date.parse(r.end)-Date.parse(r.start))/86400000+1;
  if(days<350||days>380)continue;
  for(const [metric,names] of Object.entries(tags)){
   if(!names.includes(r.tag))continue;
   const key=JSON.stringify([r.start,r.end]),entry=periods.get(key)??{start:r.start,end:r.end,metrics:new Set()};
   entry.metrics.add(metric);periods.set(key,entry);
  }
 }
 const byYear=new Map();
 for(const p of periods.values()){
  const y=Number(p.end.slice(0,4)),list=byYear.get(y)??[];list.push(p);byYear.set(y,list);
 }
 const metricYears=Object.fromEntries(Object.keys(tags).map(k=>[k,[]]));
 const common=[],calculationReady=[],years=[];
 for(const [year,list] of [...byYear].sort((a,b)=>a[0]-b[0])){
  const present=Object.keys(tags).filter(k=>list.some(p=>p.metrics.has(k)));
  for(const k of present)metricYears[k].push(year);
  // Count one unambiguous exact annual period per calendar end-year.
  // Presence across filing vintages is not same-filing comparability.
  const unique=list.length===1,p=unique?list[0]:null;
  const all=unique&&p.metrics.size===Object.keys(tags).length;
  if(all)common.push(year);
  const selected=unique?result.periods.find(x=>x.start===p.start&&x.end===p.end):null;
  const ready=!!(all&&selected&&selected.ratios.netMargin.basisPoints!==null&&selected.ratios.freeCashFlowMargin.basisPoints!==null);
  if(ready)calculationReady.push(year);
  years.push({year,exactPeriods:list.length,present,allFourPresence:all,selectedFilingCalculationsReady:ready});
 }
 return {schemaVersion:1,cik:snapshot.cik,asOf,metricYears,years,commonPresenceYears:common,selectedFilingCalculationYears:calculationReady,longestCommonPresenceRun:consecutive(common),longestSelectedCalculationRun:consecutive(calculationReady),notice:"Period-end calendar years, not fiscal-year labels. Presence is not concept equivalence, complete statements or proof of historic acquisition. Multiple exact annual periods in a year withheld from joint coverage. Calculations require selected same-filing net and free-cash-flow margins to be available. No cross-filing fills, imputation or source requests."};
}
export {annualHistoryCoverage};
