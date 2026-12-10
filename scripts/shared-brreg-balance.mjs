import {validateBrregAccount} from "./shared-brreg-account-validation.mjs";
// Offline, source-labelled BRREG balance arithmetic. Not a canonical balance sheet or ratio adapter.
const fields={totalAssets:"eiendeler.sumEiendeler",totalEquity:"egenkapitalGjeld.egenkapital.sumEgenkapital",totalLiabilities:"egenkapitalGjeld.gjeldOversikt.sumGjeld"};
const scale=1000000000000n;
function decimal(v){
 if(typeof v!=="string"||! /^-?(?:0|[1-9][0-9]{0,29})(?:\.[0-9]{1,12})?$/.test(v))throw Error("invalid_decimal");
 const [w,f=""]=v.replace(/^-/,"").split(".");
 const n=BigInt(w)*scale+BigInt(f.padEnd(12,"0"));
 return v.startsWith("-")?-n:n;
}
function print(n){
 const a=n<0n?-n:n,frac=String(a%scale).padStart(12,"0").replace(/0+$/,"");
 return (n<0n?"-":"")+String(a/scale)+(frac?"."+frac:"");
}
// Quanta are optional explicit externally documented nearest-rounding units.
// Compatibility is necessary, not proof of rounding or source equivalence.
function balanceDiagnostic(a,{roundingQuanta=null}={}){
 validateBrregAccount(a);
 const values={},raw={};
 for(const [k,field] of Object.entries(fields)){
  const rows=a.observations.filter(o=>o?.metric===k);
  if(rows.length>1)throw Error("duplicate_balance_field");
  const o=rows[0];
  if(o&&(o.sourceField!==field||o.currency!==a.currency))throw Error("balance_field_mismatch");
  const v=o?o.value:null;
  values[k]=v===null?null:decimal(v);
  raw[k==="totalLiabilities"?"brregReportedSumGjeld":k==="totalAssets"?"brregReportedSumEiendeler":"brregReportedSumEgenkapital"]={sourceField:field,value:v,currency:a.currency};
 }
 const {totalAssets:A,totalEquity:E,totalLiabilities:L}=values;
 let roundingBound=null;
 if(roundingQuanta!==null){
  if(!roundingQuanta||typeof roundingQuanta!=="object"||typeof roundingQuanta.evidenceUrl!=="string"||! /^https:\/\/[^/\s]+\/[^\s]+$/.test(roundingQuanta.evidenceUrl))throw Error("invalid_rounding_evidence");
  const q=["assets","equity","sumGjeld"].map(k=>decimal(roundingQuanta[k]));
  if(q.some(v=>v<=0n))throw Error("invalid_rounding_quantum");
  roundingBound=q.reduce((n,v)=>n+v,0n);
 }
 const residual=A===null||E===null||L===null?null:A-E-L;
 const roundingCompatible=residual===null||roundingBound===null?null:2n*(residual<0n?-residual:residual)<=roundingBound;
 return {schemaVersion:1,accountId:a.accountId,journalNumber:a.journalNumber,orgnr:a.orgnr,scope:a.scope,start:a.start,end:a.end,currency:a.currency,accountingStandard:a.accountingStandard,sourceUrl:a.sourceUrl,reported:raw,
 arithmeticStatus:residual===null?"missing":residual===0n?"exact-arithmetic":roundingCompatible===true?"rounding-compatible":"unreconciled",
 residual:residual===null?null:print(residual),roundingCompatible,roundingEvidence:roundingQuanta===null?null:{assets:roundingQuanta.assets,equity:roundingQuanta.equity,sumGjeld:roundingQuanta.sumGjeld,evidenceUrl:roundingQuanta.evidenceUrl},
 semanticStatus:"unverified",sourceAgreementStatus:"unverified",canonicalTotalLiabilities:null,leverageEligible:false,
 notice:"Source-labelled arithmetic only. sumGjeld is not verified complete liabilities or interest-bearing debt. No balancing, inferred provisions, precision or source agreement; even zero residual does not authorize leverage."};
}
export {balanceDiagnostic};
