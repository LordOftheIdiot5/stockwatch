import {digest} from './admission.mjs';
const concepts=new Set(['revenue','revenueFromContracts','operatingIncome','parentNetIncome','operatingCashFlow','ppePurchases','assets','liabilities','parentEquity','cash']);
const day=x=>typeof x==='string'&&/^\d{4}-\d{2}-\d{2}$/.test(x)&&Number.isFinite(Date.parse(x))&&new Date(x).toISOString().slice(0,10)===x;
const money=x=>typeof x==='string'&&/^-?(0|[1-9]\d{0,14})$/.test(x)&&x!=='-0';
function valid(f,policy,asOf){
 if(!f||f.identityMatch!=='sec_issuer_listing'||!/^\d{10}$/.test(f.issuerCik)||f.currency!=='USD'||!day(f.periodStart)||!day(f.periodEnd)||!day(asOf)||!Array.isArray(f.listingIds)||!f.listingIds.length||new Set(f.listingIds).size!==f.listingIds.length)return false;
 const days=(Date.parse(f.periodEnd)-Date.parse(f.periodStart))/86400000+1;if(days<350||days>380||f.periodEnd>asOf)return false;
 if(!f.metrics||Object.getPrototypeOf(f.metrics)!==Object.prototype||!Object.keys(f.metrics).length||!Object.entries(f.metrics).every(([k,v])=>concepts.has(k)&&money(v)))return false;
 if(!Array.isArray(f.filings)||f.filings.length!==1)return false;const a=f.filings[0];if(!a||!/^\d{10}-\d{2}-\d{6}$/.test(a.accession)||!day(a.published)||a.published<f.periodEnd||a.published>asOf||a.url!==`https://www.sec.gov/Archives/edgar/data/${Number(f.issuerCik)}/${a.accession.replaceAll('-','')}/${a.accession}-index.htm`)return false;
 // Policy must be authenticated outside this module. Exact approved row digest binds retained facts, not original filing authenticity.
 return f.listingIds.every(id=>Object.hasOwn(policy,id)&&policy[id].cik===f.issuerCik&&policy[id].rowDigest===digest(f));
}
export function projectSEC(packet,policy,pin,asOf){
 if(digest(policy)!==pin)throw Error('policy pin mismatch');const out=new Map();
 if(packet?.schemaVersion!==1||packet.dataset!=='sec-annual-fundamentals'||!Array.isArray(packet.companies))return out;
 const counts=new Map();for(const f of packet.companies)if(Array.isArray(f?.listingIds))for(const id of f.listingIds)counts.set(id,(counts.get(id)||0)+1);
 for(const f of packet.companies){try{if(valid(f,policy,asOf)&&f.listingIds.every(id=>counts.get(id)===1))for(const id of f.listingIds)out.set(id,structuredClone(f));}catch{/* fail closed */}}
 return out;
}
