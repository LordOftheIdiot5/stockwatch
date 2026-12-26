function day(v){return typeof v==="string"&&/^[0-9]{4}-[0-9]{2}-[0-9]{2}$/.test(v)&&Number.isFinite(Date.parse(v+"T00:00:00Z"))&&new Date(v+"T00:00:00Z").toISOString().slice(0,10)===v;}
function validateBrregAccount(a){
 if(!a||typeof a.orgnr!=="string"||! /^[0-9]{9}$/.test(a.orgnr)||a.orgnr==="000000000")throw Error("invalid_account_identity");
 const check=(11-[3,2,7,6,5,4,3,2].reduce((n,w,i)=>n+w*Number(a.orgnr[i]),0)%11)%11;
 if(check!==Number(a.orgnr[8])||typeof a.accountId!=="string"||! /^[1-9][0-9]{0,19}$/.test(a.accountId)||typeof a.journalNumber!=="string"||! /^[0-9]{6,20}$/.test(a.journalNumber)||!["AS","ASA"].includes(a.legalForm)||!["SELSKAP","KONSERN"].includes(a.scope)||!day(a.start)||!day(a.end)||a.start>a.end||typeof a.currency!=="string"||! /^[A-Z]{3}$/.test(a.currency)||typeof a.accountingStandard!=="string"||! /^[A-Z0-9_]{1,80}$/.test(a.accountingStandard)||a.sourceUrl!=="https://data.brreg.no/regnskapsregisteret/regnskap/"+a.orgnr+"/"+a.accountId||!Array.isArray(a.observations))throw Error("invalid_account_identity");
}

export {validateBrregAccount};
