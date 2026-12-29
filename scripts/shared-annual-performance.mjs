import {validateBrregAccount} from "./shared-brreg-account-validation.mjs";
// Neutral operating performance comparison of already normalized BRREG annual records. No source acquisition or scoring.
function compareAnnualOperatingPerformance(prior,current){
 const result={schemaVersion:1,status:"not-comparable",reason:null,revenueDirection:null,marginDirection:null,revenueGrowthBasisPoints:null,marginChangeBasisPoints:null,priorOperatingMarginBasisPoints:null,currentOperatingMarginBasisPoints:null,notice:"Reported operating performance only; not adjusted for acquisitions, disposals, inflation or accounting policy changes, and not an investment recommendation or finding of misconduct."};
 const stop=reason=>({...result,reason});
 const validDate=v=>typeof v==="string"&&/^\d{4}-\d{2}-\d{2}$/.test(v)&&Number.isFinite(Date.parse(v+"T00:00:00Z"))&&new Date(v+"T00:00:00Z").toISOString().slice(0,10)===v;
 const annual=a=>validDate(a.start)&&validDate(a.end)&&a.start.slice(0,4)===a.end.slice(0,4)&&a.start.endsWith("-01-01")&&a.end.endsWith("-12-31");
 if(!prior||!current||typeof prior!=="object"||typeof current!=="object")return stop("missing-account");
 if(typeof prior.orgnr!=="string"||!/^\d{9}$/.test(prior.orgnr)||prior.orgnr!==current.orgnr)return stop("identity-mismatch");
 if(prior.scope!=="KONSERN"||current.scope!=="KONSERN")return stop("scope-not-consolidated");
 if(!annual(prior)||!annual(current)||Number(current.start.slice(0,4))-Number(prior.start.slice(0,4))!==1)return stop("nonconsecutive-calendar-years");
 if(!/^[A-Z]{3}$/.test(prior.currency||"")||prior.currency!==current.currency)return stop("currency-mismatch");
 if(typeof prior.accountingStandard!=="string"||!prior.accountingStandard||prior.accountingStandard!==current.accountingStandard)return stop("accounting-standard-mismatch");
 if(!prior.accountId||!current.accountId||prior.accountId===current.accountId||!prior.sourceUrl||!current.sourceUrl||prior.sourceUrl===current.sourceUrl)return stop("missing-distinct-source-records");
 try{validateBrregAccount(prior);validateBrregAccount(current)}catch{return stop("invalid-account-provenance")}
 if(prior.legalForm!==current.legalForm)return stop("legal-form-mismatch");
 const fields={operatingRevenue:"resultatregnskapsResultat.driftsresultat.driftsinntekter.sumDriftsinntekter",operatingResult:"resultatregnskapsResultat.driftsresultat.driftsresultat"};
 function value(a,key){
  if(!Array.isArray(a.observations))return null;
  const rows=a.observations.filter(o=>o&&o.metric===key);
  if(rows.length!==1)return null;
  const o=rows[0];if(o.currency!==a.currency||o.sourceField!==fields[key]||typeof o.value!=="string"||! /^-?(?:0|[1-9][0-9]{0,29})(?:\.[0-9]{1,12})?$/.test(o.value))return null;
  const neg=o.value.startsWith("-");const [whole,frac=""]=o.value.replace(/^-/,"").split(".");const n=BigInt(whole)*1000000000000n+BigInt(frac.padEnd(12,"0"));return neg?-n:n;
 }
 const r0=value(prior,"operatingRevenue"),r1=value(current,"operatingRevenue");
 if(r0===null||r1===null||r0<=0n||r1<=0n)return stop("missing-or-nonpositive-revenue");
 const p0=value(prior,"operatingResult"),p1=value(current,"operatingResult");
 const sign=n=>n>0n?"increased":n<0n?"decreased":"unchanged";
 const rounded=(n,d)=>{const sign=n<0n?-1n:1n;const abs=n<0n?-n:n;return (sign*((abs*10000n+d/2n)/d)).toString()};
 const out={...result,status:p0===null||p1===null?"revenue-only":"comparable-reported",sourceRecords:[prior,current].map(a=>({accountId:a.accountId,journalNumber:a.journalNumber,orgnr:a.orgnr,legalForm:a.legalForm,scope:a.scope,sourceUrl:a.sourceUrl,periodStart:a.start,periodEnd:a.end,currency:a.currency,accountingStandard:a.accountingStandard})),revenueDirection:sign(r1-r0),revenueGrowthBasisPoints:rounded(r1-r0,r0)};
 if(p0===null||p1===null)return {...out,reason:"missing-operating-result"};
 const delta=p1*r0-p0*r1;
 return {...out,marginDirection:sign(delta),marginChangeBasisPoints:rounded(delta,r0*r1),priorOperatingMarginBasisPoints:rounded(p0,r0),currentOperatingMarginBasisPoints:rounded(p1,r1)};
}

export {compareAnnualOperatingPerformance};
