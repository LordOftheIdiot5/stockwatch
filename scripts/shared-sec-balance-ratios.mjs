// Separate annual balance-sheet vintage selector. Never silently fills earlier facts.
import {annualRatios} from './shared-sec-ratios.mjs';
const tags=new Set(['Assets','Liabilities','StockholdersEquity']);
const forms=new Set(['10-K','10-K/A','20-F','20-F/A','40-F','40-F/A']);
const numerators={reportedLiabilitiesToAssets:'Liabilities',reportedStockholdersEquityToAssets:'StockholdersEquity'};
const empty=reason=>({basisPoints:null,reason,evidence:[]});
function calculate(rows,tag){
 const a=rows.filter(r=>r.tag==='Assets'),n=rows.filter(r=>r.tag===tag);
 if(a.length!==1||n.length!==1)return empty(a.length>1||n.length>1?'ambiguous-concept':'missing-concept');
 if(a[0].form!==n[0].form)return empty('inconsistent-filing-form');
 if(!Number.isSafeInteger(a[0].value)||!Number.isSafeInteger(n[0].value))return empty('unsupported-integer-precision');
 const d=BigInt(a[0].value),v=BigInt(n[0].value);
 if(d<=0n)return empty('nonpositive-assets');
 if(tag==='Liabilities'&&v<0n)return empty('negative-liabilities-review');
 const x=v*10000n,abs=x<0n?-x:x;
 return {basisPoints:((x<0n?-1n:1n)*((abs+d/2n)/d)).toString(),reason:null,evidence:[n[0],a[0]].map(r=>({id:r.id,tag:r.tag,value:String(r.value),sourceUrl:r.sourceUrl}))};
}
function balanceSheetRatios(snapshot,{asOf}={}){
 const baseline=annualRatios(snapshot,{asOf}); // shared validation before filtering; annual period anchors only.
 const byEnd=new Map();
 for(const r of snapshot.observations){
  if(r.filed>asOf||!forms.has(r.form)||!tags.has(r.tag)||r.start!==null)continue;
  const dates=byEnd.get(r.end)??new Map();byEnd.set(r.end,dates);
  const list=dates.get(r.filed)??[];list.push(r);dates.set(r.filed,list);
 }
 const periods=baseline.periods.map(p=>{
  const dates=byEnd.get(p.end)??new Map(),ordered=[...dates.keys()].sort().reverse();
  const vintages=ordered.map(filed=>{
   const rows=dates.get(filed),accessions=[...new Set(rows.map(r=>r.accession))];
   if(accessions.length!==1)return {filed,accession:null,ratios:Object.fromEntries(Object.keys(numerators).map(k=>[k,empty('ambiguous-filing')]))};
   return {filed,accession:accessions[0],ratios:Object.fromEntries(Object.entries(numerators).map(([k,t])=>[k,calculate(rows,t)]))};
  });
  const latest=vintages[0]??{filed:null,accession:null,ratios:Object.fromEntries(Object.keys(numerators).map(k=>[k,empty('no-retained-balance-filing')]))};
  const earlierComplete={};
  for(const k of Object.keys(numerators)){
   const earlier=latest.ratios[k].basisPoints===null?vintages.slice(1).find(v=>v.ratios[k].basisPoints!==null):null;
   earlierComplete[k]=earlier?{filed:earlier.filed,accession:earlier.accession,...earlier.ratios[k]}:null;
  }
  return {end:p.end,annualFlowFiled:p.selectedFiled,annualFlowAccession:p.accession,latest,earlierComplete};
 });
 return {schemaVersion:1,cik:snapshot.cik,asOf,periods,notice:'Annual-period anchors from retained annual flows; latest retained annual balance filing selected independently by filing date, not latest complete filing. Earlier complete pairs are separate historical evidence, never current fallback. Both inputs share issuer, exact period end, accession, filing date and form. Stockholders equity may exclude noncontrolling interests. No canonical solvency rating, accounting scope equivalence or point-in-time acquisition claim.'};
}
export {balanceSheetRatios};
