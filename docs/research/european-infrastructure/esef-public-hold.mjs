function holdEsef(doc){
 const check=(v,m)=>{if(!v)throw Error(m)},day=s=>typeof s==="string"&&/^\d{4}-\d{2}-\d{2}$/.test(s)&&Number.isFinite(Date.parse(s))&&new Date(s).toISOString().slice(0,10)===s;
 check(doc&&doc.schemaVersion===1&&doc.dataset==="esef-annual-fundamentals"&&day(doc.asOf)&&Array.isArray(doc.companies),"unsupported input");
 const leis=new Set(),ids=new Set();
 for(const row of doc.companies){
  check(row&&typeof row.issuerLei==="string"&&/^[A-Z0-9]{20}$/.test(row.issuerLei)&&!leis.has(row.issuerLei),"issuer identity");leis.add(row.issuerLei);
  check(Array.isArray(row.listingIds)&&row.listingIds.length>0,"listing identity");
  for(const id of row.listingIds){check(typeof id==="string"&&id.length>0&&!ids.has(id),"duplicate listing");ids.add(id)}
 }
 const c=doc.coverage;check(c&&c.companies===leis.size&&c.listings===ids.size&&Number.isSafeInteger(c.storedIssuers)&&c.storedIssuers>=leis.size,"coverage mismatch");
 // Emergency global deny. No caller-provided approval, source value, issuer identity, or unknown field can bypass.
 return {schemaVersion:1,dataset:"esef-annual-fundamentals",asOf:doc.asOf,source:"https://filings.xbrl.org/",sourceTerms:"Source reuse rights must be verified before redistribution.",notice:"European annual financial amounts are temporarily withheld pending independent source-unit and scope verification. Missing observations are not zero.",companies:[],coverage:{companies:0,listings:0,storedIssuers:c.storedIssuers,periodEndYears:{},withheldIssuers:leis.size,withheldListings:ids.size},integrityStatus:"withheld_pending_primary_verification"};
}
export {holdEsef};
