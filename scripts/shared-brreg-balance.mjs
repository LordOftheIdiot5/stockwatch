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
function day(v){return typeof v==="string"&&/^[0-9]{4}-[0-9]{2}-[0-9]{2}$/.test(v)&&Number.isFinite(Date.parse(v+"T00:00:00Z"))&&new Date(v+"T00:00:00Z").toISOString().slice(0,10)===v;}
function validAccount(a){
 if(!a||typeof a.orgnr!=="string"||! /^[0-9]{9}$/.test(a.orgnr)||a.orgnr==="000000000")throw Error("invalid_account_identity");
 const check=(11-[3,2,7,6,5,4,3,2].reduce((n,w,i)=>n+w*Number(a.orgnr[i]),0)%11)%11;
 if(check!==Number(a.orgnr[8])||typeof a.accountId!=="string"||! /^[1-9][0-9]{0,19}$/.test(a.accountId)||typeof a.journalNumber!=="string"||! /^[0-9]{6,20}$/.test(a.journalNumber)||!["AS","ASA"].includes(a.legalForm)||!["SELSKAP","KONSERN"].includes(a.scope)||!day(a.start)||!day(a.end)||a.start>a.end||typeof a.currency!=="string"||! /^[A-Z]{3}$/.test(a.currency)||typeof a.accountingStandard!=="string"||! /^[A-Z0-9_]{1,80}$/.test(a.accountingStandard)||a.sourceUrl!=="https://data.brreg.no/regnskapsregisteret/regnskap/"+a.orgnr+"/"+a.accountId||!Array.isArray(a.observations))throw Error("invalid_account_identity");
}
// Quanta are optional explicit externally documented nearest-rounding units.
// Compatibility is necessary, not proof of rounding or source equivalence.
function balanceDiagnostic(a,{roundingQuanta=null}={}){
 validAccount(a);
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
