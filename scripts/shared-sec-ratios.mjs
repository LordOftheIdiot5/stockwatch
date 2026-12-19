// Offline reported-input ratios; no network, prices, cross-filing fills or recommendations.
import {validateSnapshot} from './shared-edgar.mjs';
const revenueTags=new Set(['RevenueFromContractWithCustomerExcludingAssessedTax','Revenues','SalesRevenueNet']);
const flowTags=new Set([...revenueTags,'OperatingIncomeLoss','NetIncomeLoss','NetCashProvidedByUsedInOperatingActivities','PaymentsToAcquirePropertyPlantAndEquipment']);
const annualForms=new Set(['10-K','10-K/A','20-F','20-F/A','40-F','40-F/A']);
const names=['operatingMargin','netMargin','operatingCashMargin','freeCashFlowMargin','reportedLiabilitiesToAssets','reportedStockholdersEquityToAssets'];
const unavailable=reason=>({basisPoints:null,reason,evidence:[]});
function ratio(n,d){
 const x=n*10000n,abs=x<0n?-x:x;
 return ((x<0n?-1n:1n)*((abs+d/2n)/d)).toString();
}
function annualRatios(snapshot,{asOf}={}){
 validateSnapshot(snapshot);
 if(typeof asOf!=='string'||!/^\d{4}-\d{2}-\d{2}$/.test(asOf)||!Number.isFinite(Date.parse(asOf+'T00:00:00Z'))||new Date(asOf+'T00:00:00Z').toISOString().slice(0,10)!==asOf||asOf>snapshot.lastSuccess.slice(0,10))throw Error('invalid_cutoff');
 const eligible=snapshot.observations.filter(r=>r.filed<=asOf&&annualForms.has(r.form));
 const flows=eligible.filter(r=>flowTags.has(r.tag)&&r.start!==null&&((Date.parse(r.end)-Date.parse(r.start))/86400000+1)>=350&&((Date.parse(r.end)-Date.parse(r.start))/86400000+1)<=380);
 const byEnd=new Map();
 for(const r of flows){const a=byEnd.get(r.end)??[];a.push(r);byEnd.set(r.end,a)}
 const periods=[];
 const blank=(end,reason)=>({end,start:null,selectedFiled:null,accession:null,ratios:Object.fromEntries(names.map(n=>[n,unavailable(reason)]))});
 for(const [end,rows] of [...byEnd.entries()].sort((a,b)=>a[0].localeCompare(b[0]))){
  const starts=[...new Set(rows.map(r=>r.start))];
  if(starts.length!==1){periods.push(blank(end,'ambiguous-period-start'));continue}
  const start=starts[0],date=rows.map(r=>r.filed).sort().at(-1),latest=rows.filter(r=>r.filed===date);
  const acc=[...new Set(latest.map(r=>r.accession))];
  if(acc.length!==1){periods.push(blank(end,'ambiguous-filing'));continue}
  const accession=acc[0],selected=eligible.filter(r=>r.end===end&&r.filed===date&&r.accession===accession);
  const get=(tags,expectedStart)=>{
   const candidates=selected.filter(r=>tags.has(r.tag));
   const hits=candidates.filter(r=>r.start===expectedStart);
   if(!hits.length)return {reason:candidates.length?'incompatible-period':'missing-concept',rows:[]};
   if(hits.length!==1)return {reason:'ambiguous-concept',rows:hits};
   if(!Number.isSafeInteger(hits[0].value))return {reason:'unsupported-integer-precision',rows:hits};
   return {value:BigInt(hits[0].value),rows:hits};
  };
  const revenue=get(revenueTags,start),op=get(new Set(['OperatingIncomeLoss']),start),net=get(new Set(['NetIncomeLoss']),start),oc=get(new Set(['NetCashProvidedByUsedInOperatingActivities']),start),capex=get(new Set(['PaymentsToAcquirePropertyPlantAndEquipment']),start);
  const assets=get(new Set(['Assets']),null),liabilities=get(new Set(['Liabilities']),null),equity=get(new Set(['StockholdersEquity']),null);
  const make=(numerators,denominator,check=null)=>{
   const inputs=[...numerators,denominator];
   const evidence=inputs.flatMap(x=>x.rows).map(r=>({id:r.id,tag:r.tag,value:String(r.value),sourceUrl:r.sourceUrl}));
   const reason=inputs.find(x=>x.reason)?.reason??(denominator.value<=0n?'nonpositive-denominator':check?.()??null);
   return {basisPoints:reason?null:ratio(numerators.reduce((v,x,i)=>v+(i===0?x.value:-x.value),0n),denominator.value),reason,evidence};
  };
  const ratios={operatingMargin:make([op],revenue),netMargin:make([net],revenue),operatingCashMargin:make([oc],revenue),freeCashFlowMargin:make([oc,capex],revenue,()=>capex.value<0n?'negative-capex-review':null),reportedLiabilitiesToAssets:make([liabilities],assets,()=>liabilities.value<0n?'negative-liabilities-review':null),reportedStockholdersEquityToAssets:make([equity],assets)};
  periods.push({end,start,selectedFiled:date,accession,ratios});
 }
 return {schemaVersion:1,cik:snapshot.cik,asOf,periods,notice:'Reported US GAAP input ratios, annual-form 350–380 day heuristic, exact integer basis points rounded half away from zero. No cross-filing fills; multiple revenue concepts are withheld rather than assumed equivalent. Balance ratios use reported period-end values; stockholders equity may exclude noncontrolling interests. FCF is operating cash less reported PP&E payments, not issuer-defined FCF. Sector comparability, full accounting perimeter and point-in-time availability are unverified.'};
}
export {annualRatios};
