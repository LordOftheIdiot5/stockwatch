'use strict';
const crypto=require('node:crypto');
const day=x=>typeof x==='string'&&/^\d{4}-\d{2}-\d{2}$/.test(x)&&Number.isFinite(Date.parse(x))&&new Date(x).toISOString().slice(0,10)===x;
const canon=x=>x===null||typeof x==='boolean'||typeof x==='string'||Number.isFinite(x)?x:Array.isArray(x)?x.map(canon):x&&typeof x==='object'?Object.fromEntries(Object.keys(x).sort().map(k=>[k,canon(x[k])])):(()=>{throw Error('canonical input')})();
const bytes=x=>Buffer.from(JSON.stringify(canon(x))),digest=x=>crypto.createHash('sha256').update(bytes(x)).digest('hex');
function join(rows,sec,policy,signature,key,asOf){
 const out=rows.map(r=>{const x={...r,fundamentalsAvailable:false};delete x.fund;return x}),idx=new Map(out.map(r=>[r.id,r]));if(idx.size!==out.length)throw Error('duplicate listing');
 if(!day(asOf)||!policy||policy.scope!=='annual_review_only'||policy.publicationAuthorized!==false||policy.executionAuthorized!==false||!day(policy.asOf)||policy.asOf>asOf||!Array.isArray(policy.rows)||!crypto.verify(null,bytes(policy),key,signature)||sec?.schemaVersion!==1||sec.dataset!=='sec-annual-fundamentals'||!Array.isArray(sec.companies))return out;
 const allowed=new Map();for(const p of policy.rows){if(allowed.has(p.id))throw Error('duplicate policy');allowed.set(p.id,p)}const seen=new Map(),bad=new Set();for(const f of sec.companies){if(!Array.isArray(f?.listingIds))continue;for(const id of f.listingIds){if(seen.has(id))bad.add(id);seen.set(id,f)}}
 for(const [id,f] of seen){const p=allowed.get(id),r=idx.get(id);if(bad.has(id)||!p||!r||f.listingIds.length!==1||f.issuerCik!==p.cik||!/^\d{10}$/.test(f.issuerCik)||!day(f.periodStart)||!day(f.periodEnd)||f.periodStart>=f.periodEnd||f.periodEnd!==p.periodEnd||f.periodEnd>asOf||f.identityMatch!=='sec_issuer_listing'||f.consolidationVerified!==true||!Array.isArray(f.filings)||!f.filings.length||!f.filings.every(x=>day(x.published)&&x.published>=f.periodEnd&&x.published<=asOf&&typeof x.accession==='string'&&/^\d{10}-\d{2}-\d{6}$/.test(x.accession)&&x.url===`https://www.sec.gov/Archives/edgar/data/${Number(f.issuerCik)}/${x.accession.replaceAll('-','')}/${x.accession}-index.htm`)||digest(f)!==p.digest)continue;r.fund={...f,kind:'sec',reviewOnly:true};r.fundamentalsAvailable=true;}
 return out;
}
module.exports={join,bytes,digest};
